"""Realtime integration coverage against real Redis and PostgreSQL services."""

import asyncio
import json
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from app.core.rate_limit import get_redis
from app.db.models import TranscriptSegment
from app.db.session import SessionFactory
from app.main import app
from app.modules.realtime.mock_source import mock_source
from tests.realtime_helpers import WEB_ORIGIN, start_api_servers


@asynccontextmanager
async def _servers(count: int):
    """Adapt the async generator helper into an async context manager."""
    generator = start_api_servers(count)
    ports = await anext(generator)
    try:
        yield ports
    finally:
        await generator.aclose()


async def _make_classroom(client: httpx.AsyncClient) -> tuple[str, str]:
    """Register a lecturer and create one test classroom."""
    email = f"realtime-{uuid4()}@example.com"
    registered = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "ClassBridge Test Password!"},
    )
    assert registered.status_code == 201
    created = await client.post(
        "/api/v1/classrooms",
        json={"course": "Ecology", "topic": "Feedback systems", "duration_minutes": 45},
    )
    assert created.status_code == 201
    return created.json()["id"], created.json()["join_code"]


async def _join_student(classroom_code: str, display_name: str) -> tuple[str, str]:
    """Join using an isolated anonymous test browser session."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as student:
        joined = await student.post(
            "/api/v1/participants/join",
            json={"join_code": classroom_code, "display_name": display_name},
        )
        assert joined.status_code == 201
        body = joined.json()
        return body["participant_token"], body["classroom"]["classroom_id"]


async def _student_ticket(classroom_id: str, participant_token: str) -> str:
    """Issue a ticket in a cookie-free student client."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as student:
        response = await student.post(
            "/api/v1/realtime/ticket",
            json={"classroom_id": classroom_id},
            headers={
                "Origin": WEB_ORIGIN,
                "X-Participant-Token": participant_token,
            },
        )
        assert response.status_code == 200, response.text
        return response.json()["ticket"]


async def _connect_student(
    port: int, classroom_id: str, participant_token: str, last_seq: int | None = None
) -> ClientConnection:
    """Connect a student WebSocket and send the cursor handshake."""
    ticket = await _student_ticket(classroom_id, participant_token)
    return await _connect_with_ticket(port, ticket, last_seq)


async def _connect_with_ticket(
    port: int,
    ticket: str,
    last_seq: int | None = None,
    origin: str = WEB_ORIGIN,
) -> ClientConnection:
    """Connect using an already-issued ticket and send the resume handshake."""
    websocket = await connect(
        f"ws://127.0.0.1:{port}/api/v1/realtime/ws?ticket={ticket}",
        origin=origin,
        max_size=4096,
        open_timeout=5,
    )
    await websocket.send(json.dumps({"type": "resume", "last_seen_seq": last_seq}))
    return websocket


async def _wait_for_finals(
    websocket: ClientConnection, wanted: int, timeout: float = 25
) -> list[dict]:
    """Read final caption events while ignoring lifecycle and partial events."""
    finals: list[dict] = []
    async with asyncio.timeout(timeout):
        while len(finals) < wanted:
            message = json.loads(await websocket.recv())
            if message.get("type") == "caption.final":
                finals.append(message)
    return finals


@pytest.mark.asyncio
async def test_ten_clients_receive_identical_final_captions(
    client, authenticated_lecturer, monkeypatch
):
    """Ten distinct student sockets receive the same ordered final sequence."""
    del authenticated_lecturer
    monkeypatch.setattr(mock_source, "speed", 50.0)
    classroom_id, code = await _make_classroom(client)
    students = [await _join_student(code, f"Student {index}") for index in range(10)]

    async with _servers(1) as ports:
        sockets = await asyncio.gather(
            *[_connect_student(ports[0], classroom_id, token) for token, _ in students]
        )
        started = await client.post(
            f"/api/v1/realtime/classrooms/{classroom_id}/start",
            headers={"Origin": WEB_ORIGIN},
        )
        assert started.status_code == 200, started.text
        try:
            results = await asyncio.gather(
                *[_wait_for_finals(websocket, 3) for websocket in sockets]
            )
            sequences = [[event["seq"] for event in events] for events in results]
            assert all(events == results[0] for events in results)
            assert all(sequence == sequences[0] for sequence in sequences)
            assert sequences[0] == [1, 2, 3]
        finally:
            await asyncio.gather(
                *(websocket.close() for websocket in sockets),
                return_exceptions=True,
            )
            await client.post(
                f"/api/v1/realtime/classrooms/{classroom_id}/end",
                headers={"Origin": WEB_ORIGIN},
            )


@pytest.mark.asyncio
async def test_caption_finals_are_persisted_before_delivery(
    client, authenticated_lecturer, monkeypatch
):
    """A delivered final is present in transcript_segments with matching data."""
    del authenticated_lecturer
    monkeypatch.setattr(mock_source, "speed", 60.0)
    classroom_id, code = await _make_classroom(client)
    token, _ = await _join_student(code, "Persistence Student")

    async with _servers(1) as ports:
        websocket = await _connect_student(ports[0], classroom_id, token)
        started = await client.post(
            f"/api/v1/realtime/classrooms/{classroom_id}/start",
            headers={"Origin": WEB_ORIGIN},
        )
        assert started.status_code == 200
        try:
            final = (await _wait_for_finals(websocket, 1))[0]
            async with SessionFactory() as db:
                segment = await db.scalar(
                    select(TranscriptSegment).where(
                        TranscriptSegment.session_id == final["session_id"],
                        TranscriptSegment.seq == final["seq"],
                    )
                )
            assert segment is not None
            assert segment.text == final["text"]
            assert segment.t_start_ms == final["t_start_ms"]
            assert segment.t_end_ms == final["t_end_ms"]
        finally:
            await websocket.close()
            await client.post(
                f"/api/v1/realtime/classrooms/{classroom_id}/end",
                headers={"Origin": WEB_ORIGIN},
            )


@pytest.mark.asyncio
async def test_fifty_same_ip_student_joins_fit_within_ten_seconds(client):
    """Fifty successful joins from one IP stay below the per-IP success cap."""
    classroom_id, code = await _make_classroom(client)
    del classroom_id
    started_at = asyncio.get_running_loop().time()

    responses = await asyncio.gather(
        *(
            client.post(
                "/api/v1/participants/join",
                json={"join_code": code, "display_name": f"Student {index}"},
            )
            for index in range(50)
        )
    )
    elapsed = asyncio.get_running_loop().time() - started_at

    assert all(response.status_code == 201 for response in responses), [
        response.text for response in responses if response.status_code != 201
    ]
    assert elapsed < 10


@pytest.mark.asyncio
async def test_ticket_reuse_and_wrong_origin_are_rejected(
    client, authenticated_lecturer
):
    """A ticket is single-use, and ticket/upgrade origins must be allowed."""
    del authenticated_lecturer
    classroom_id, code = await _make_classroom(client)
    token, _ = await _join_student(code, "Ticket Student")
    denied_ticket = await client.post(
        "/api/v1/realtime/ticket",
        json={"classroom_id": classroom_id},
        headers={"Origin": "https://not-the-web-app.example"},
    )
    assert denied_ticket.status_code == 403

    ticket = await _student_ticket(classroom_id, token)
    async with _servers(1) as ports:
        with pytest.raises(InvalidStatus) as wrong_origin:
            await _connect_with_ticket(
                ports[0], ticket, origin="https://not-the-web-app.example"
            )
        assert wrong_origin.value.response.status_code == 403

        websocket = await _connect_with_ticket(ports[0], ticket)
        try:
            with pytest.raises(InvalidStatus) as reused:
                await _connect_with_ticket(ports[0], ticket)
            assert reused.value.response.status_code == 403
        finally:
            await websocket.close()


@pytest.mark.asyncio
async def test_expired_ticket_is_rejected(client, authenticated_lecturer, monkeypatch):
    """A ticket past its configured Redis TTL cannot establish a socket."""
    del authenticated_lecturer
    monkeypatch.setenv("WEBSOCKET_TICKET_TTL_SECONDS", "1")
    classroom_id, code = await _make_classroom(client)
    token, _ = await _join_student(code, "Expired Ticket Student")
    ticket = await _student_ticket(classroom_id, token)
    redis = await get_redis()

    async with _servers(1) as ports:
        await asyncio.sleep(1.1)
        assert await redis.get(f"realtime:ticket:{ticket}") is None
        with pytest.raises(InvalidStatus) as expired:
            await _connect_with_ticket(ports[0], ticket)
        assert expired.value.response.status_code == 403


@pytest.mark.asyncio
async def test_ten_second_disconnect_recovers_without_duplicates(
    client, authenticated_lecturer, monkeypatch
):
    """A reconnect after ten seconds receives every missed persisted final once."""
    del authenticated_lecturer
    monkeypatch.setattr(mock_source, "speed", 10.0)
    classroom_id, code = await _make_classroom(client)
    token, _ = await _join_student(code, "Reconnect Student")
    async with _servers(1) as ports:
        first = await _connect_student(ports[0], classroom_id, token)
        started = await client.post(
            f"/api/v1/realtime/classrooms/{classroom_id}/start",
            headers={"Origin": WEB_ORIGIN},
        )
        assert started.status_code == 200
        received = await _wait_for_finals(first, 1)
        last_seq = received[-1]["seq"]
        await first.close()
        await asyncio.sleep(10)
        resumed = await _connect_student(
            ports[0], classroom_id, token, last_seq=last_seq
        )
        try:
            ended = await client.post(
                f"/api/v1/realtime/classrooms/{classroom_id}/end",
                headers={"Origin": WEB_ORIGIN},
            )
            assert ended.status_code == 200
            async with SessionFactory() as db:
                persisted = list(
                    await db.scalars(
                        select(TranscriptSegment)
                        .where(
                            TranscriptSegment.session_id
                            == started.json()["session_id"],
                            TranscriptSegment.seq > last_seq,
                        )
                        .order_by(TranscriptSegment.seq)
                    )
                )
            replayed: list[dict] = []
            async with asyncio.timeout(20):
                while True:
                    try:
                        item = json.loads(await resumed.recv())
                    except ConnectionClosed:
                        break
                    if item.get("type") == "caption.final":
                        replayed.append(item)
                    if item.get("type") == "session.ended":
                        break
            assert [event["seq"] for event in replayed] == [
                segment.seq for segment in persisted
            ]
            assert [event["text"] for event in replayed] == [
                segment.text for segment in persisted
            ]
            assert len({event["seq"] for event in replayed}) == len(replayed)
            assert replayed
        finally:
            await resumed.close()


@pytest.mark.asyncio
async def test_two_api_instances_fan_out_over_shared_redis(
    client, authenticated_lecturer, monkeypatch
):
    """A caption published through one instance reaches both API instances."""
    del authenticated_lecturer
    monkeypatch.setattr(mock_source, "speed", 60.0)
    classroom_id, code = await _make_classroom(client)
    student_a = await _join_student(code, "Instance A Student")
    student_b = await _join_student(code, "Instance B Student")
    async with _servers(2) as ports:
        sockets = await asyncio.gather(
            _connect_student(ports[0], classroom_id, student_a[0]),
            _connect_student(ports[1], classroom_id, student_b[0]),
        )
        started = await client.post(
            f"/api/v1/realtime/classrooms/{classroom_id}/start",
            headers={"Origin": WEB_ORIGIN},
        )
        assert started.status_code == 200
        try:
            events = await asyncio.gather(
                *[_wait_for_finals(websocket, 2) for websocket in sockets]
            )
            assert [item["seq"] for item in events[0]] == [
                item["seq"] for item in events[1]
            ]
        finally:
            await asyncio.gather(
                *(websocket.close() for websocket in sockets),
                return_exceptions=True,
            )
            await client.post(
                f"/api/v1/realtime/classrooms/{classroom_id}/end",
                headers={"Origin": WEB_ORIGIN},
            )
