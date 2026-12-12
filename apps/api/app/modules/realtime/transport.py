"""Redis event distribution and durable transcript persistence."""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Classroom, Session, TranscriptSegment
from app.modules.realtime.schemas import (
    CaptionFinalEvent,
    CaptionPartialEvent,
    ParticipantsCountEvent,
    RealtimeServerEvent,
    SessionEndedEvent,
    SessionStartedEvent,
)

logger = logging.getLogger(__name__)


def channel_for(classroom_id: UUID) -> str:
    """Return the shared Redis channel for classroom events."""
    return f"realtime:classroom:{classroom_id}"


async def publish_event(
    redis: Redis, classroom_id: UUID, event: RealtimeServerEvent
) -> None:
    """Publish a typed event to all API instances serving this classroom."""
    await redis.publish(channel_for(classroom_id), event.model_dump_json())


async def publish_started(redis: Redis, classroom_id: UUID, session_id: UUID) -> None:
    """Broadcast the started lifecycle event."""
    await publish_event(
        redis,
        classroom_id,
        SessionStartedEvent(
            session_id=session_id,
            occurred_at=datetime.now(UTC),
        ),
    )


async def publish_ended(redis: Redis, classroom_id: UUID, session_id: UUID) -> None:
    """Broadcast the ended lifecycle event."""
    await publish_event(
        redis,
        classroom_id,
        SessionEndedEvent(
            session_id=session_id,
            occurred_at=datetime.now(UTC),
        ),
    )


async def publish_participant_count(
    redis: Redis, classroom_id: UUID, session_id: UUID, count: int
) -> None:
    """Broadcast the current distinct participant count."""
    await publish_event(
        redis,
        classroom_id,
        ParticipantsCountEvent(
            session_id=session_id,
            count=count,
            occurred_at=datetime.now(UTC),
        ),
    )


async def publish_partial(
    redis: Redis,
    classroom_id: UUID,
    session_id: UUID,
    text: str,
    t_start_ms: int,
) -> bool:
    """Publish a transient partial at no more than the configured per-session rate."""
    key = f"realtime:partial-throttle:{session_id}"
    accepted = await redis.set(
        key, "1", nx=True, px=max(1, 1000 // get_settings().caption_partial_hz)
    )
    if not accepted:
        return False
    await publish_event(
        redis,
        classroom_id,
        CaptionPartialEvent(
            session_id=session_id,
            text=text,
            t_start_ms=t_start_ms,
            occurred_at=datetime.now(UTC),
        ),
    )
    return True


async def publish_caption_final(
    redis: Redis,
    db: AsyncSession,
    session_id: UUID,
    t_start_ms: int,
    t_end_ms: int,
    text: str,
) -> CaptionFinalEvent:
    """Persist a final with a locked, monotonic sequence before publishing it."""
    session = await db.scalar(select(Session).where(Session.id == session_id))
    if session is None:
        raise ValueError("Cannot publish a caption for an unknown session")
    classroom = await db.scalar(
        select(Classroom).where(Classroom.id == session.classroom_id).with_for_update()
    )
    if classroom is None or classroom.status != "in_progress":
        raise ValueError("Cannot publish a caption outside an active session")
    await db.scalar(select(Session).where(Session.id == session_id).with_for_update())
    last_seq = await db.scalar(
        select(func.max(TranscriptSegment.seq)).where(
            TranscriptSegment.session_id == session_id
        )
    )
    row = TranscriptSegment(
        session_id=session_id,
        seq=(last_seq or 0) + 1,
        t_start_ms=t_start_ms,
        t_end_ms=max(t_start_ms, t_end_ms),
        text=text,
    )
    db.add(row)
    await db.commit()
    event = CaptionFinalEvent(
        session_id=session_id,
        seq=row.seq,
        t_start_ms=row.t_start_ms,
        t_end_ms=row.t_end_ms,
        text=row.text,
        occurred_at=row.created_at or datetime.now(UTC),
    )
    try:
        await publish_event(redis, classroom.id, event)
    except Exception:
        logger.exception(
            "Final caption persisted but Redis publish failed",
            extra={"session_id": str(session_id), "seq": event.seq},
        )
        raise
    return event


async def list_transcript_after(
    db: AsyncSession,
    session_id: UUID,
    last_seen_seq: int,
    through_seq: int | None = None,
) -> list[CaptionFinalEvent]:
    """Load ordered persisted finals after a client cursor."""
    query = select(TranscriptSegment).where(
        TranscriptSegment.session_id == session_id,
        TranscriptSegment.seq > last_seen_seq,
    )
    if through_seq is not None:
        query = query.where(TranscriptSegment.seq <= through_seq)
    rows = (await db.scalars(query.order_by(TranscriptSegment.seq))).all()
    return [
        CaptionFinalEvent(
            session_id=session_id,
            seq=row.seq,
            t_start_ms=row.t_start_ms,
            t_end_ms=row.t_end_ms,
            text=row.text,
            occurred_at=row.created_at,
        )
        for row in rows
    ]


async def list_recent_transcript(
    db: AsyncSession, session_id: UUID, limit: int | None = None
) -> list[CaptionFinalEvent]:
    """Load the most recent bounded transcript in ascending sequence order."""
    history_limit = limit or get_settings().transcript_history_limit
    rows = (
        await db.scalars(
            select(TranscriptSegment)
            .where(TranscriptSegment.session_id == session_id)
            .order_by(TranscriptSegment.seq.desc())
            .limit(history_limit)
        )
    ).all()
    return [
        CaptionFinalEvent(
            session_id=session_id,
            seq=row.seq,
            t_start_ms=row.t_start_ms,
            t_end_ms=row.t_end_ms,
            text=row.text,
            occurred_at=row.created_at,
        )
        for row in reversed(rows)
    ]


def parse_server_event(payload: str) -> RealtimeServerEvent:
    """Validate a Redis message as one of the supported versioned events."""
    from pydantic import TypeAdapter

    adapter = TypeAdapter(RealtimeServerEvent)
    return adapter.validate_json(payload)


def encode_server_event(event: RealtimeServerEvent) -> dict[str, Any]:
    """Serialize an event to a JSON-compatible mapping."""
    return event.model_dump(mode="json")
