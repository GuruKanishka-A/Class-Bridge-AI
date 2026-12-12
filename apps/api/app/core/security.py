"""Password hashing and signed lecturer/participant tokens."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

password_hash = PasswordHash.recommended()
PARTICIPANT_TOKEN_BYTES = 32


def hash_password(password: str) -> str:
    """Hash a password using the configured Argon2 password hasher."""
    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    """Check a password against its encoded hash."""
    return password_hash.verify(password, encoded)


def create_lecturer_token(user_id: UUID) -> str:
    """Create an expiring signed JWT for a lecturer."""
    settings = get_settings()
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "role": "lecturer",
            "iat": now,
            "exp": now + timedelta(hours=settings.jwt_expire_hours),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_lecturer_token(token: str) -> dict[str, Any]:
    """Decode and validate a lecturer JWT."""
    settings = get_settings()
    payload = jwt.decode(
        token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
    )
    if payload.get("role") != "lecturer" or not payload.get("sub"):
        raise jwt.InvalidTokenError("Invalid lecturer token")
    return payload


def create_participant_token() -> tuple[str, str]:
    """Return the one-time raw token and its SHA-256 storage hash."""
    token = secrets.token_urlsafe(PARTICIPANT_TOKEN_BYTES)
    return token, hash_participant_token(token)


def hash_participant_token(token: str) -> str:
    """Hash a participant token for indexed lookup without storing the secret."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
