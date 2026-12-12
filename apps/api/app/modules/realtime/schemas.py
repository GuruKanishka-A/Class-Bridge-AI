"""Versioned realtime client and server event contracts."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EventBase(BaseModel):
    """Fields shared by every versioned event."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    occurred_at: datetime


class SessionStartedEvent(EventBase):
    """Session lifecycle start notification."""

    type: Literal["session.started"] = "session.started"
    session_id: UUID
    status: Literal["in_progress"] = "in_progress"


class CaptionPartialEvent(EventBase):
    """Transient caption hypothesis; never stored."""

    type: Literal["caption.partial"] = "caption.partial"
    session_id: UUID
    text: str
    t_start_ms: int


class CaptionFinalEvent(EventBase):
    """Immutable, persisted caption with its per-session sequence."""

    type: Literal["caption.final"] = "caption.final"
    session_id: UUID
    seq: int = Field(gt=0)
    t_start_ms: int = Field(ge=0)
    t_end_ms: int = Field(ge=0)
    text: str


class SessionEndedEvent(EventBase):
    """Session lifecycle end notification."""

    type: Literal["session.ended"] = "session.ended"
    session_id: UUID
    status: Literal["ended"] = "ended"


class ParticipantsCountEvent(EventBase):
    """Number of distinct student participants with live connections."""

    type: Literal["participants.count"] = "participants.count"
    session_id: UUID
    count: int = Field(ge=0)


RealtimeServerEvent = Annotated[
    SessionStartedEvent
    | CaptionPartialEvent
    | CaptionFinalEvent
    | SessionEndedEvent
    | ParticipantsCountEvent,
    Field(discriminator="type"),
]


class TicketRequest(BaseModel):
    """Classroom for which to issue a one-time WebSocket ticket."""

    classroom_id: UUID


class TicketResponse(BaseModel):
    """Opaque, short-lived one-time WebSocket credential."""

    ticket: str
    expires_in: int


class StartSessionResponse(BaseModel):
    """Started session identifier and classroom lifecycle status."""

    session_id: UUID
    status: Literal["in_progress"]


class EndSessionResponse(BaseModel):
    """Ended session identifier and classroom lifecycle status."""

    session_id: UUID
    status: Literal["ended"]


class ResumeMessage(BaseModel):
    """Client cursor; null requests bounded recent history for first join."""

    type: Literal["resume"] = "resume"
    last_seen_seq: int | None = Field(default=None, ge=0)


class HeartbeatMessage(BaseModel):
    """Application heartbeat that refreshes Redis presence."""

    type: Literal["heartbeat"] = "heartbeat"


ClientMessage = Annotated[ResumeMessage | HeartbeatMessage, Field(discriminator="type")]
