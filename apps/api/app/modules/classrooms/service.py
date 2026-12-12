"""Classroom and anonymous participation business logic."""

import secrets
import string
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_participant_token
from app.db.models import Classroom, Participant

JOIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
JOIN_CODE_LENGTH = 6
JOIN_CODE_MAX_ATTEMPTS = 5


class JoinCodeCollisionError(Exception):
    """Raised when the database rejects each bounded generated code."""


async def create_classroom(
    session: AsyncSession,
    lecturer_id: UUID,
    course: str,
    topic: str,
    duration_minutes: int,
) -> Classroom:
    """Create a classroom and retry a bounded number of unique-code collisions."""
    for _ in range(JOIN_CODE_MAX_ATTEMPTS):
        code = "".join(
            secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH)
        )
        classroom = Classroom(
            lecturer_id=lecturer_id,
            course=course.strip(),
            topic=topic.strip(),
            duration_minutes=duration_minutes,
            join_code=code,
            status="waiting",
        )
        session.add(classroom)
        try:
            await session.commit()
            await session.refresh(classroom)
            return classroom
        except IntegrityError:
            await session.rollback()
            exists = await session.scalar(
                select(Classroom.id).where(Classroom.join_code == code)
            )
            if exists is None:
                raise
    raise JoinCodeCollisionError


async def get_owned_classroom(
    session: AsyncSession, classroom_id: UUID, lecturer_id: UUID
) -> Classroom | None:
    """Return a classroom only when it belongs to the requesting lecturer."""
    return await session.scalar(
        select(Classroom).where(
            Classroom.id == classroom_id, Classroom.lecturer_id == lecturer_id
        )
    )


async def get_classroom_by_code(session: AsyncSession, code: str) -> Classroom | None:
    """Find a classroom by its normalized public join code."""
    return await session.scalar(
        select(Classroom).where(Classroom.join_code == code.upper())
    )


async def join_classroom(
    session: AsyncSession, classroom: Classroom, display_name: str
) -> tuple[Participant, str]:
    """Create a participant row and return its one-time random token."""
    token, token_hash = create_participant_token()
    participant = Participant(
        classroom_id=classroom.id,
        display_name=display_name.strip(),
        token_hash=token_hash,
    )
    session.add(participant)
    await session.commit()
    await session.refresh(participant)
    return participant, token


def is_join_code_valid_shape(code: str) -> bool:
    """Check that a join code uses only the unambiguous alphabet."""
    return len(code) == JOIN_CODE_LENGTH and all(
        character in string.ascii_uppercase + "23456789" and character not in "IO01"
        for character in code
    )
