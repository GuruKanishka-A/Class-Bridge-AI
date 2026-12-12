"""Database models for lecturers, classrooms, and anonymous participants."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class User(Base):
    """Lecturer login account."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    classrooms: Mapped[list["Classroom"]] = relationship(back_populates="lecturer")


class Classroom(Base):
    """A lecturer-created classroom with a public join code."""

    __tablename__ = "classrooms"
    __table_args__ = (
        CheckConstraint("duration_minutes > 0", name="ck_classrooms_duration_positive"),
        CheckConstraint(
            "status IN ('waiting', 'in_progress', 'ended')",
            name="ck_classrooms_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    lecturer_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    course: Mapped[str] = mapped_column(String(160))
    topic: Mapped[str] = mapped_column(String(240))
    duration_minutes: Mapped[int]
    join_code: Mapped[str] = mapped_column(String(6), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="waiting")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    lecturer: Mapped[User] = relationship(back_populates="classrooms")
    participants: Mapped[list["Participant"]] = relationship(back_populates="classroom")
    session: Mapped["Session | None"] = relationship(back_populates="classroom")


class Session(Base):
    """One live session for a classroom."""

    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    classroom_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("classrooms.id", ondelete="CASCADE"),
        unique=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    classroom: Mapped[Classroom] = relationship(back_populates="session")
    transcript_segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="session", order_by="TranscriptSegment.seq"
    )


class TranscriptSegment(Base):
    """Immutable final caption segment persisted for replay."""

    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_transcript_session_seq"),
        CheckConstraint("seq > 0", name="ck_transcript_seq_positive"),
        CheckConstraint("t_end_ms >= t_start_ms", name="ck_transcript_timing"),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    session_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("sessions.id", ondelete="CASCADE"),
        index=True,
    )
    seq: Mapped[int] = mapped_column(Integer)
    t_start_ms: Mapped[int] = mapped_column(Integer)
    t_end_ms: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    session: Mapped[Session] = relationship(back_populates="transcript_segments")


class Participant(Base):
    """Anonymous student participation; only a token hash is persisted."""

    __tablename__ = "participants"
    __table_args__ = (Index("ix_participants_token_hash", "token_hash"),)

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    classroom_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("classrooms.id", ondelete="CASCADE"),
        index=True,
    )
    display_name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64))
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    classroom: Mapped[Classroom] = relationship(back_populates="participants")
