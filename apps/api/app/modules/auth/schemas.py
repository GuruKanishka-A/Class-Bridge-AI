"""Authentication request and response schemas."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AuthRequest(BaseModel):
    """Credentials for registration and login."""

    email: EmailStr = Field(max_length=320)
    password: str = Field(min_length=12, max_length=128)


class UserResponse(BaseModel):
    """Public lecturer profile."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr


class AuthResponse(BaseModel):
    """Successful lecturer authentication response."""

    user: UserResponse
