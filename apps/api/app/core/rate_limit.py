"""Redis-backed fixed-window request limits."""

from fastapi import HTTPException, Request, status
from redis.asyncio import Redis

from app.core.config import get_settings

_redis: Redis | None = None


async def get_redis() -> Redis:
    """Return a lazily connected Redis client."""
    global _redis
    if _redis is None:
        _redis = Redis.from_url(get_settings().redis_url, decode_responses=True)
    return _redis


async def close_redis() -> None:
    """Close the shared Redis client."""
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


def client_ip(request: Request) -> str:
    """Use the direct peer address; do not trust spoofable forwarded headers."""
    if request.client is None:
        return "unknown"
    return request.client.host


async def enforce_limit(key: str, limit: int, window_seconds: int) -> None:
    """Increment a fixed-window counter and reject requests over its limit."""
    redis = await get_redis()
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, window_seconds)
    if count > limit:
        ttl = await redis.ttl(key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "rate_limited",
                "message": "Too many attempts. Try again shortly.",
            },
            headers={"Retry-After": str(max(ttl, 1))},
        )
