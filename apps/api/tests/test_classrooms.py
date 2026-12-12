"""Classroom creation, retrieval, and anonymous student join tests."""

import re
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.security import hash_participant_token
from app.db.models import Participant
from app.db.session import SessionFactory


@pytest.mark.asyncio
async def test_create_classroom_and_join_with_valid_code(
    client, authenticated_lecturer
):
    created = await client.post(
        "/api/v1/classrooms",
        json={"course": "Physics", "topic": "Waves", "duration_minutes": 50},
    )

    assert created.status_code == 201
    classroom = created.json()
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{6}", classroom["join_code"])
    assert classroom["status"] == "waiting"
    fetched = await client.get(f"/api/v1/classrooms/{classroom['id']}")
    assert fetched.status_code == 200

    joined = await client.post(
        "/api/v1/participants/join",
        json={"join_code": classroom["join_code"].lower(), "display_name": "Student"},
    )
    assert joined.status_code == 201
    body = joined.json()
    assert body["participant"]["display_name"] == "Student"
    assert body["classroom"]["join_code"] == classroom["join_code"]
    assert len(body["participant_token"]) >= 32
    assert body["participant_token"] not in str(body["participant"])
    async with SessionFactory() as session:
        participant = await session.scalar(
            select(Participant).where(Participant.id == UUID(body["participant"]["id"]))
        )
    assert participant is not None
    assert participant.token_hash == hash_participant_token(body["participant_token"])


@pytest.mark.asyncio
async def test_invalid_join_code_returns_clear_error(client):
    response = await client.post(
        "/api/v1/participants/join",
        json={"join_code": "ZZZZZZ", "display_name": "Student"},
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "invalid_join_code"


@pytest.mark.asyncio
async def test_malformed_join_code_is_a_counted_invalid_code(client):
    response = await client.post(
        "/api/v1/participants/join",
        json={"join_code": "ABC01I", "display_name": "Student"},
    )

    assert response.status_code == 404
    assert response.json()["detail"]["message"] == (
        "That join code is invalid. Check it and try again."
    )


@pytest.mark.asyncio
async def test_join_codes_are_unique(client, authenticated_lecturer):
    codes = set()
    for index in range(8):
        response = await client.post(
            "/api/v1/classrooms",
            json={
                "course": f"Course {index}",
                "topic": "Topic",
                "duration_minutes": 30,
            },
        )
        assert response.status_code == 201
        codes.add(response.json()["join_code"])

    assert len(codes) == 8


@pytest.mark.asyncio
async def test_failed_join_limit_does_not_count_successful_joins(
    client, authenticated_lecturer
):
    created = await client.post(
        "/api/v1/classrooms",
        json={"course": "Chemistry", "topic": "Atoms", "duration_minutes": 40},
    )
    code = created.json()["join_code"]
    for index in range(12):
        success = await client.post(
            "/api/v1/participants/join",
            json={"join_code": code, "display_name": f"Student {index}"},
        )
        assert success.status_code == 201

    for _ in range(10):
        failed = await client.post(
            "/api/v1/participants/join",
            json={"join_code": "ZZZZZZ", "display_name": "Student"},
        )
        assert failed.status_code == 404
    limited = await client.post(
        "/api/v1/participants/join",
        json={"join_code": "ZZZZZZ", "display_name": "Student"},
    )
    assert limited.status_code == 429


@pytest.mark.asyncio
async def test_successful_joins_have_a_separate_generous_limit(
    client, authenticated_lecturer
):
    created = await client.post(
        "/api/v1/classrooms",
        json={"course": "Biology", "topic": "Cells", "duration_minutes": 50},
    )
    code = created.json()["join_code"]
    for index in range(100):
        success = await client.post(
            "/api/v1/participants/join",
            json={"join_code": code, "display_name": f"Student {index}"},
        )
        assert success.status_code == 201
    limited = await client.post(
        "/api/v1/participants/join",
        json={"join_code": code, "display_name": "Student 100"},
    )
    assert limited.status_code == 429


@pytest.mark.asyncio
async def test_status_polling_and_404_have_separate_limits(
    client, authenticated_lecturer
):
    created = await client.post(
        "/api/v1/classrooms",
        json={"course": "Maths", "topic": "Algebra", "duration_minutes": 45},
    )
    code = created.json()["join_code"]
    for _ in range(20):
        success = await client.get(f"/api/v1/classrooms/join/{code}/status")
        assert success.status_code == 200

    for _ in range(5):
        missing = await client.get("/api/v1/classrooms/join/ZZZZZZ/status")
        assert missing.status_code == 404
    limited = await client.get("/api/v1/classrooms/join/ZZZZZZ/status")
    assert limited.status_code == 429
