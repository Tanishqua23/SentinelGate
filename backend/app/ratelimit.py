"""Redis sliding-window rate limiter (one sorted set per tenant)."""
import time
import uuid
from dataclasses import dataclass
from redis import Redis


@dataclass
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after: int


class SlidingWindowLimiter:
    def __init__(self, redis: Redis, limit: int, window_seconds: int):
        self.redis, self.limit, self.window = redis, limit, window_seconds

    def check(self, tenant_id: str, now: float | None = None) -> RateLimitResult:
        now = time.time() if now is None else now
        key = f"rl:{tenant_id}"
        member = f"{now}:{uuid.uuid4().hex[:8]}"
        pipe = self.redis.pipeline(transaction=True)
        pipe.zremrangebyscore(key, 0, now - self.window)  # evict hits outside the window
        pipe.zadd(key, {member: now})
        pipe.zcard(key)
        pipe.zrange(key, 0, 0, withscores=True)
        pipe.expire(key, self.window + 1)
        _, _, count, oldest, _ = pipe.execute()
        if count > self.limit:
            self.redis.zrem(key, member)  # rejected hits don't consume quota
            retry = max(1, int(oldest[0][1] + self.window - now) + 1) if oldest else self.window
            return RateLimitResult(False, 0, retry)
        return RateLimitResult(True, self.limit - count, 0)
