"""Redis-backed participant leases with crash expiry and reconnect replacement."""

import time
from uuid import UUID, uuid4

from redis.asyncio import Redis

from app.core.config import get_settings

_REGISTER_SCRIPT = """
local expired = redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', ARGV[4])
for _, participant_id in ipairs(expired) do
  redis.call('ZREM', KEYS[2], participant_id)
  redis.call('HDEL', KEYS[1], participant_id)
end
redis.call('HSET', KEYS[1], ARGV[1], ARGV[2])
redis.call('ZADD', KEYS[2], ARGV[3], ARGV[1])
redis.call('EXPIRE', KEYS[1], 86400)
redis.call('EXPIRE', KEYS[2], 86400)
return redis.call('ZCARD', KEYS[2])
"""

_REFRESH_SCRIPT = """
if redis.call('HGET', KEYS[1], ARGV[1]) == ARGV[2] then
  redis.call('ZADD', KEYS[2], ARGV[3], ARGV[1])
  redis.call('EXPIRE', KEYS[1], 86400)
  redis.call('EXPIRE', KEYS[2], 86400)
  return 1
end
return 0
"""

_REMOVE_SCRIPT = """
if redis.call('HGET', KEYS[1], ARGV[1]) == ARGV[2] then
  redis.call('HDEL', KEYS[1], ARGV[1])
  redis.call('ZREM', KEYS[2], ARGV[1])
end
local expired = redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', ARGV[3])
for _, participant_id in ipairs(expired) do
  redis.call('ZREM', KEYS[2], participant_id)
  redis.call('HDEL', KEYS[1], participant_id)
end
return redis.call('ZCARD', KEYS[2])
"""

_COUNT_SCRIPT = """
local expired = redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', ARGV[1])
for _, participant_id in ipairs(expired) do
  redis.call('ZREM', KEYS[2], participant_id)
  redis.call('HDEL', KEYS[1], participant_id)
end
return redis.call('ZCARD', KEYS[2])
"""


def _keys(classroom_id: UUID) -> tuple[str, str]:
    """Return Redis hash and expiry sorted-set keys for a classroom."""
    prefix = f"realtime:presence:{classroom_id}"
    return f"{prefix}:leases", f"{prefix}:expiry"


async def register_participant(
    redis: Redis, classroom_id: UUID, participant_id: UUID
) -> tuple[str, int]:
    """Register or replace a participant lease and return lease and unique count."""
    lease_id = str(uuid4())
    lease_key, expiry_key = _keys(classroom_id)
    expires_at = int(time.time()) + get_settings().websocket_presence_ttl_seconds
    count = await redis.eval(
        _REGISTER_SCRIPT,
        2,
        lease_key,
        expiry_key,
        str(participant_id),
        lease_id,
        expires_at,
        int(time.time()),
    )
    return lease_id, int(count)


async def refresh_participant(
    redis: Redis, classroom_id: UUID, participant_id: UUID, lease_id: str
) -> bool:
    """Refresh a lease only if it is still the participant's current socket."""
    lease_key, expiry_key = _keys(classroom_id)
    expires_at = int(time.time()) + get_settings().websocket_presence_ttl_seconds
    result = await redis.eval(
        _REFRESH_SCRIPT,
        2,
        lease_key,
        expiry_key,
        str(participant_id),
        lease_id,
        expires_at,
    )
    return bool(result)


async def remove_participant(
    redis: Redis, classroom_id: UUID, participant_id: UUID, lease_id: str
) -> int:
    """Remove a participant only when this socket still owns its lease."""
    lease_key, expiry_key = _keys(classroom_id)
    now = int(time.time())
    count = await redis.eval(
        _REMOVE_SCRIPT,
        2,
        lease_key,
        expiry_key,
        str(participant_id),
        lease_id,
        now,
    )
    return int(count)


async def count_participants(redis: Redis, classroom_id: UUID) -> int:
    """Expire stale participant leases and return distinct connected students."""
    lease_key, expiry_key = _keys(classroom_id)
    count = await redis.eval(_COUNT_SCRIPT, 2, lease_key, expiry_key, int(time.time()))
    return int(count)
