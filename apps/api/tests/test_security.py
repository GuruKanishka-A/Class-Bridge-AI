"""Focused unit tests for credential and join-code security properties."""

import pytest

from app.core.security import hash_participant_token
from app.modules.classrooms.service import (
    JOIN_CODE_ALPHABET,
    is_join_code_valid_shape,
)


def test_join_code_shape_and_alphabet():
    assert is_join_code_valid_shape("ABC234")
    assert not is_join_code_valid_shape("ABC01I")
    assert not is_join_code_valid_shape("abc234")
    assert not set("0O1I") & set(JOIN_CODE_ALPHABET)


def test_participant_tokens_are_hashed_for_storage():
    assert hash_participant_token("secret-token") != "secret-token"
    assert len(hash_participant_token("secret-token")) == 64


@pytest.mark.asyncio
async def test_join_code_collision_retries(client, authenticated_lecturer, monkeypatch):
    from app.modules.classrooms import service

    choices = iter(
        [
            "A",
            "B",
            "C",
            "D",
            "E",
            "F",
            "A",
            "B",
            "C",
            "D",
            "E",
            "F",
            "G",
            "H",
            "J",
            "K",
            "L",
            "M",
        ]
    )
    monkeypatch.setattr(service.secrets, "choice", lambda alphabet: next(choices))
    first = await client.post(
        "/api/v1/classrooms",
        json={"course": "Course 1", "topic": "Topic", "duration_minutes": 30},
    )
    second = await client.post(
        "/api/v1/classrooms",
        json={"course": "Course 2", "topic": "Topic", "duration_minutes": 30},
    )
    assert first.status_code == second.status_code == 201
    assert first.json()["join_code"] == "ABCDEF"
    assert second.json()["join_code"] == "GHJKLM"
