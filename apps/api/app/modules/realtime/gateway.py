"""Authenticated WebSocket gateway with Redis fan-out and durable replay."""

import asyncio
import json
import logging
import time
from typing import Any
from uuid import UUID

from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pydantic import TypeAdapter, ValidationError
from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.rate_limit import client_ip, enforce_limit, get_redis
from app.db.session import SessionFactory
from app.modules.realtime.lifecycle import get_classroom_session
from app.modules.realtime.presence import (
    refresh_participant,
    register_participant,
    remove_participant,
)
from app.modules.realtime.schemas import (
    CaptionFinalEvent,
    ClientMessage,
    RealtimeServerEvent,
    ResumeMessage,
)
from app.modules.realtime.transport import (
    channel_for,
    list_recent_transcript,
    list_transcript_after,
    parse_server_event,
    publish_participant_count,
)

logger = logging.getLogger(__name__)
CLIENT_MESSAGE_ADAPTER = TypeAdapter(ClientMessage)
MAX_CLIENT_MESSAGES_PER_SECOND = 20


async def _get_session_state(
    classroom_id: UUID,
) -> tuple[Any, Any] | None:
    """Read current classroom and session state in a fresh DB session."""
    async with SessionFactory() as db:
        return await get_classroom_session(db, classroom_id)


async def _send_json(websocket: WebSocket, payload: dict[str, Any]) -> None:
    """Send a bounded JSON event to a connected client."""
    await websocket.send_text(json.dumps(payload, separators=(",", ":")))


async def realtime_websocket(websocket: WebSocket) -> None:
    """Authenticate a one-time ticket and serve replay plus live Redis events."""
    if websocket.headers.get("origin") != get_settings().web_origin:
        await websocket.close(code=4403, reason="Origin not allowed")
        return
    try:
        await enforce_limit(
            f"ws:connect:{client_ip(websocket)}",
            get_settings().websocket_connection_limit_per_ip,
            60,
        )
    except HTTPException:
        await websocket.close(code=4429, reason="Connection rate limit exceeded")
        return
    ticket = websocket.query_params.get("ticket", "")
    if not ticket or len(ticket) > 128:
        await websocket.close(code=4401, reason="Invalid ticket")
        return
    redis = await get_redis()
    ticket_value = await redis.getdel(f"realtime:ticket:{ticket}")
    if ticket_value is None:
        await websocket.close(code=4401, reason="Ticket expired or already used")
        return
    try:
        claims = json.loads(ticket_value)
        classroom_id = UUID(claims["classroom_id"])
        role = claims["role"]
        participant_id = (
            UUID(claims["participant_id"]) if claims.get("participant_id") else None
        )
        if role not in {"lecturer", "participant"}:
            raise ValueError("Invalid ticket role")
        if (role == "participant") != (participant_id is not None):
            raise ValueError("Invalid participant ticket")
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        await websocket.close(code=4401, reason="Invalid ticket")
        return

    async with redis.pubsub() as pubsub:
        await pubsub.subscribe(channel_for(classroom_id))
        await websocket.accept()
        lease_id: str | None = None
        session_id: UUID | None = None
        if participant_id is not None:
            lease_id, count = await register_participant(
                redis, classroom_id, participant_id
            )
            state = await _get_session_state(classroom_id)
            if state is not None and state[1] is not None:
                session_id = state[1].id
                await publish_participant_count(redis, classroom_id, session_id, count)

        listener_task: asyncio.Task[None] | None = None
        reader_task: asyncio.Task[None] | None = None
        sender_task: asyncio.Task[None] | None = None
        try:
            first_message = await asyncio.wait_for(websocket.receive_text(), timeout=10)
            resume = _parse_client_message(first_message)
            if not isinstance(resume, ResumeMessage):
                await websocket.close(code=4400, reason="Resume message required")
                return
            state = await _get_session_state(classroom_id)
            if state is None:
                await websocket.close(code=4404, reason="Classroom not found")
                return
            classroom, live_session = state
            if live_session is not None:
                session_id = live_session.id
            cursor, started_sent = await _initial_replay(
                websocket, classroom_id, live_session, classroom.status, resume
            )
            if classroom.status == "ended" and live_session is not None:
                await websocket.close(code=1000, reason="Session ended")
                return

            outgoing: asyncio.Queue[RealtimeServerEvent | ResumeMessage] = (
                asyncio.Queue()
            )
            listener_task = asyncio.create_task(
                _listen_for_events(pubsub, outgoing, classroom_id)
            )
            reader_task = asyncio.create_task(
                _read_client_messages(
                    websocket,
                    outgoing,
                    redis,
                    classroom_id,
                    participant_id,
                    lease_id,
                )
            )
            sender_task = asyncio.create_task(
                _send_events(
                    websocket,
                    outgoing,
                    redis,
                    classroom_id,
                    session_id,
                    cursor,
                    role,
                    participant_id,
                    started_sent,
                )
            )
            done, pending = await asyncio.wait(
                {listener_task, reader_task, sender_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                error = task.exception()
                if error is not None and not isinstance(
                    error, (WebSocketDisconnect, asyncio.CancelledError)
                ):
                    raise error
        except (TimeoutError, WebSocketDisconnect):
            pass
        except ValueError:
            await websocket.close(code=4400, reason="Invalid client message")
        except ValidationError:
            await websocket.close(code=4400, reason="Invalid client message")
        except Exception:
            logger.exception(
                "Realtime connection failed",
                extra={"classroom_id": str(classroom_id), "role": role},
            )
            try:
                await websocket.close(code=1011, reason="Realtime service error")
            except RuntimeError:
                pass
        finally:
            tasks = [
                task
                for task in (listener_task, reader_task, sender_task)
                if task is not None
            ]
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            if participant_id is not None and lease_id is not None:
                count = await remove_participant(
                    redis, classroom_id, participant_id, lease_id
                )
                state = await _get_session_state(classroom_id)
                if state is not None and state[1] is not None:
                    await publish_participant_count(
                        redis, classroom_id, state[1].id, count
                    )


def _parse_client_message(raw: str) -> ClientMessage:
    """Validate a small versioned client message."""
    if len(raw.encode("utf-8")) > get_settings().websocket_max_message_bytes:
        raise ValueError("WebSocket message exceeds configured size limit")
    return CLIENT_MESSAGE_ADAPTER.validate_json(raw)


async def _initial_replay(
    websocket: WebSocket,
    classroom_id: UUID,
    live_session: Any,
    status: str,
    resume: ResumeMessage,
) -> tuple[int, bool]:
    """Send session metadata and either recent history or all missed finals."""
    if live_session is None:
        return 0, False
    session_id = live_session.id
    cursor = resume.last_seen_seq or 0
    started_sent = status in {"in_progress", "ended"}
    if started_sent:
        await _send_json(
            websocket,
            {
                "version": 1,
                "type": "session.started",
                "session_id": str(session_id),
                "status": "in_progress",
                "occurred_at": live_session.started_at.isoformat(),
            },
        )
    async with SessionFactory() as db:
        if resume.last_seen_seq is None:
            history = await list_recent_transcript(db, session_id)
            if history:
                cursor = history[0].seq - 1
        else:
            history = await list_transcript_after(db, session_id, resume.last_seen_seq)
    for event in history:
        await _send_json(websocket, event.model_dump(mode="json"))
        cursor = event.seq
    if status == "ended":
        await _send_json(
            websocket,
            {
                "version": 1,
                "type": "session.ended",
                "session_id": str(session_id),
                "status": "ended",
                "occurred_at": (
                    live_session.ended_at.isoformat()
                    if live_session.ended_at
                    else live_session.started_at.isoformat()
                ),
            },
        )
    return cursor, started_sent


async def _listen_for_events(
    pubsub, outgoing: asyncio.Queue, classroom_id: UUID
) -> None:
    """Read and validate events published by any API instance."""
    async for message in pubsub.listen():
        if message["type"] != "message":
            continue
        try:
            event = parse_server_event(message["data"])
        except (ValidationError, ValueError):
            logger.exception(
                "Discarded invalid Redis realtime event",
                extra={"classroom_id": str(classroom_id)},
            )
            continue
        await outgoing.put(event)


async def _read_client_messages(
    websocket: WebSocket,
    outgoing: asyncio.Queue,
    redis: Redis,
    classroom_id: UUID,
    participant_id: UUID | None,
    lease_id: str | None,
) -> None:
    """Refresh participant presence and handle cursor recovery requests."""
    message_window = time.monotonic()
    message_count = 0
    while True:
        raw = await asyncio.wait_for(
            websocket.receive_text(),
            timeout=max(
                get_settings().websocket_presence_ttl_seconds,
                get_settings().websocket_heartbeat_seconds * 3,
            ),
        )
        if len(raw.encode("utf-8")) > get_settings().websocket_max_message_bytes:
            await websocket.close(code=4400, reason="Message too large")
            return
        now = time.monotonic()
        if now - message_window >= 1:
            message_window = now
            message_count = 0
        message_count += 1
        if message_count > MAX_CLIENT_MESSAGES_PER_SECOND:
            await websocket.close(code=4429, reason="Message rate exceeded")
            return
        message = _parse_client_message(raw)
        if isinstance(message, ResumeMessage):
            await outgoing.put(message)
        elif participant_id is not None and lease_id is not None:
            refreshed = await refresh_participant(
                redis, classroom_id, participant_id, lease_id
            )
            if not refreshed:
                await websocket.close(code=4409, reason="Participant reconnected")
                return


async def _send_events(
    websocket: WebSocket,
    outgoing: asyncio.Queue,
    redis: Redis,
    classroom_id: UUID,
    session_id: UUID | None,
    cursor: int,
    role: str,
    participant_id: UUID | None,
    started_sent: bool,
) -> None:
    """Serialize events, repairing any final sequence gap from PostgreSQL."""
    del role, participant_id
    while True:
        item = await outgoing.get()
        if isinstance(item, ResumeMessage):
            if session_id is not None and item.last_seen_seq is not None:
                cursor = item.last_seen_seq
                async with SessionFactory() as db:
                    missed = await list_transcript_after(db, session_id, cursor)
                for final in missed:
                    if final.seq == cursor + 1:
                        await _send_json(websocket, final.model_dump(mode="json"))
                        cursor = final.seq
            continue
        event = item
        if isinstance(event, CaptionFinalEvent):
            if session_id is None:
                session_id = event.session_id
            if event.session_id != session_id or event.seq <= cursor:
                continue
            async with SessionFactory() as db:
                missed = await list_transcript_after(
                    db, session_id, cursor, through_seq=event.seq
                )
            for final in missed:
                if final.seq <= cursor:
                    continue
                if final.seq != cursor + 1:
                    logger.error(
                        "Transcript sequence gap persisted",
                        extra={
                            "session_id": str(session_id),
                            "expected_seq": cursor + 1,
                            "actual_seq": final.seq,
                        },
                    )
                    break
                await _send_json(websocket, final.model_dump(mode="json"))
                cursor = final.seq
            continue
        if session_id is None and hasattr(event, "session_id"):
            session_id = event.session_id
        elif (
            session_id is not None
            and hasattr(event, "session_id")
            and event.session_id != session_id
        ):
            continue
        if event.type == "session.started":
            if started_sent:
                continue
            started_sent = True
        await _send_json(websocket, event.model_dump(mode="json"))
