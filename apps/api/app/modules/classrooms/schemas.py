"""Classroom and student join API schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ClassroomStatus = Literal["waiting", "in_progress", "ended"]


class ClassroomCreate(BaseModel):
    """Input required to create a classroom."""

    course: str = Field(min_length=1, max_length=160)
    topic: str = Field(min_length=1, max_length=240)
    duration_minutes: int = Field(gt=0, le=600)

    @field_validator("course", "topic")
    @classmethod
    def require_non_whitespace(cls, value: str) -> str:
        """Reject values that are technically nonempty but only whitespace."""
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank.")
        return normalized


class ClassroomResponse(BaseModel):
    """Classroom details visible to its lecturer."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    course: str
    topic: str
    duration_minutes: int
    join_code: str
    status: ClassroomStatus
    created_at: datetime


class ClassroomStatusResponse(BaseModel):
    """Public classroom status used by the student waiting room."""

    classroom_id: UUID
    join_code: str
    course: str
    topic: str
    status: ClassroomStatus


class StudentJoinRequest(BaseModel):
    """Anonymous student join input."""

    join_code: str
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        """Trim a participant name and reject whitespace-only input."""
        normalized = value.strip()
        if not normalized:
            raise ValueError("Display name must not be blank.")
        return normalized


class ParticipantResponse(BaseModel):
    """Public participant information."""

    id: UUID
    display_name: str


class StudentJoinResponse(BaseModel):
    """Successful anonymous join response; token is returned once."""

    participant: ParticipantResponse
    classroom: ClassroomStatusResponse
    participant_token: str
