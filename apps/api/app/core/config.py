"""Application settings loaded from environment variables."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    jwt_secret: str
    jwt_algorithm: str
    jwt_expire_hours: int
    web_origin: str
    websocket_ticket_ttl_seconds: int
    transcript_history_limit: int
    mock_transcript_speed: float
    caption_partial_hz: int
    websocket_heartbeat_seconds: int
    websocket_presence_ttl_seconds: int
    websocket_max_message_bytes: int
    websocket_connection_limit_per_ip: int


def get_settings() -> Settings:
    """Return validated runtime settings."""
    secret = os.getenv("JWT_SECRET")
    if secret is None:
        raise ValueError("JWT_SECRET must be set")
    if len(secret) < 32:
        raise ValueError("JWT_SECRET must contain at least 32 characters")
    return Settings(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://classbridge:classbridge@localhost/classbridge",
        ),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        jwt_secret=secret,
        jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256"),
        jwt_expire_hours=int(os.getenv("JWT_EXPIRE_HOURS", "8")),
        web_origin=os.getenv("WEB_ORIGIN", "http://localhost:3000"),
        websocket_ticket_ttl_seconds=int(
            os.getenv("WEBSOCKET_TICKET_TTL_SECONDS", "30")
        ),
        transcript_history_limit=int(os.getenv("TRANSCRIPT_HISTORY_LIMIT", "50")),
        mock_transcript_speed=float(os.getenv("MOCK_TRANSCRIPT_SPEED", "1.0")),
        caption_partial_hz=int(os.getenv("CAPTION_PARTIAL_HZ", "5")),
        websocket_heartbeat_seconds=int(os.getenv("WEBSOCKET_HEARTBEAT_SECONDS", "15")),
        websocket_presence_ttl_seconds=int(
            os.getenv("WEBSOCKET_PRESENCE_TTL_SECONDS", "45")
        ),
        websocket_max_message_bytes=int(
            os.getenv("WEBSOCKET_MAX_MESSAGE_BYTES", "4096")
        ),
        websocket_connection_limit_per_ip=int(
            os.getenv("WEBSOCKET_CONNECTION_LIMIT_PER_IP", "150")
        ),
    )
