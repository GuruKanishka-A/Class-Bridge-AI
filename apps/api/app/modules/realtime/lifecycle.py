"""Classroom session lifecycle transitions."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_participant_token
from app.db.models import Classroom, Participant, Session


class SessionTransitionError(Exception):
    """Raised when a lifecycle transition is not allowed."""


class ClassroomNotFoundError(Exception):
    """Raised when the classroom is missing or not owned by the lecturer."""


async def start_session(
    db: AsyncSession, classroom_id: UUID, lecturer_id: UUID
) -> Session:
    """Atomically transition a waiting classroom into its only live session."""
    classroom = await db.scalar(
        select(Classroom)
        .where(
            Classroom.id == classroom_id,
            Classroom.lecturer_id == lecturer_id,
        )
        .with_for_update()
    )
    if classroom is None:
        raise ClassroomNotFoundError
    if classroom.status != "waiting":
        raise SessionTransitionError
    classroom.status = "in_progress"
    session = Session(classroom_id=classroom.id)
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def get_classroom_session(
    db: AsyncSession, classroom_id: UUID
) -> tuple[Classroom, Session | None] | None:
    """Return a classroom and its session when present."""
    classroom = await db.get(Classroom, classroom_id)
    if classroom is None:
        return None
    session = await db.scalar(
        select(Session).where(Session.classroom_id == classroom_id)
    )
    return classroom, session


async def validate_lecturer_ownership(
    db: AsyncSession, classroom_id: UUID, lecturer_id: UUID
) -> Classroom:
    """Return the owned classroom or raise a non-disclosing not-found error."""
    classroom = await db.scalar(
        select(Classroom).where(
            Classroom.id == classroom_id,
            Classroom.lecturer_id == lecturer_id,
        )
    )
    if classroom is None:
        raise ClassroomNotFoundError
    return classroom


async def resolve_participant_classroom(
    db: AsyncSession, classroom_id: UUID, participant_token: str
) -> tuple[Classroom, Participant] | None:
    """Validate a raw participant token against its indexed hash."""
    participant = await db.scalar(
        select(Participant).where(
            Participant.classroom_id == classroom_id,
            Participant.token_hash == hash_participant_token(participant_token),
        )
    )
    if participant is None:
        return None
    classroom = await db.get(Classroom, classroom_id)
    if classroom is None:
        return None
    return classroom, participant


async def end_session(
    db: AsyncSession, classroom_id: UUID, lecturer_id: UUID
) -> Session:
    """Atomically transition an in-progress classroom to ended."""
    classroom = await db.scalar(
        select(Classroom)
        .where(
            Classroom.id == classroom_id,
            Classroom.lecturer_id == lecturer_id,
        )
        .with_for_update()
    )
    if classroom is None:
        raise ClassroomNotFoundError
    if classroom.status != "in_progress":
        raise SessionTransitionError
    session = await db.scalar(
        select(Session).where(Session.classroom_id == classroom_id).with_for_update()
    )
    if session is None:
        raise SessionTransitionError
    classroom.status = "ended"
    session.ended_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(session)
    return session
