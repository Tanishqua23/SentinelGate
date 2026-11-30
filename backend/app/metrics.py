"""Redis-backed metrics so every API replica contributes to one shared view."""
import json
import time
from redis import Redis

LAT_KEY, EVT_KEY = "m:latency", "m:events"
MAX_SAMPLES = 1000


def _pct(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, round(p / 100 * (len(sorted_vals) - 1))))
    return round(sorted_vals[idx], 2)


class Metrics:
    def __init__(self, redis: Redis):
        self.r = redis

    def record_latency(self, ms: float) -> None:
        pipe = self.r.pipeline()
        pipe.lpush(LAT_KEY, ms)
        pipe.ltrim(LAT_KEY, 0, MAX_SAMPLES - 1)
        pipe.incr("m:requests")
        pipe.execute()

    def record_cache(self, hit: bool) -> None:
        self.r.incr("m:cache_hit" if hit else "m:cache_miss")

    def record_tokens(self, tenant: str, n: int) -> None:
        self.r.incrby("m:tokens", n)
        self.r.hincrby("m:tokens_by_tenant", tenant, n)

    def record_block(self, tenant: str, user: str, findings: list[dict]) -> None:
        self.r.incr("m:blocked")
        evt = {"ts": time.time(), "tenant": tenant, "user": user, "findings": findings}
        pipe = self.r.pipeline()
        pipe.lpush(EVT_KEY, json.dumps(evt))
        pipe.ltrim(EVT_KEY, 0, 99)
        pipe.execute()

    def record_rate_limited(self) -> None:
        self.r.incr("m:rate_limited")

    def summary(self) -> dict:
        lats = sorted(float(x) for x in self.r.lrange(LAT_KEY, 0, -1))
        hit, miss = int(self.r.get("m:cache_hit") or 0), int(self.r.get("m:cache_miss") or 0)
        events = [json.loads(e) for e in self.r.lrange(EVT_KEY, 0, 19)]
        return {
            "requests": int(self.r.get("m:requests") or 0),
            "latency_ms": {"p50": _pct(lats, 50), "p95": _pct(lats, 95), "samples": len(lats)},
            "cache": {"hits": hit, "misses": miss, "hit_rate": round(hit / (hit + miss), 3) if hit + miss else 0.0},
            "tokens": int(self.r.get("m:tokens") or 0),
            "blocked": int(self.r.get("m:blocked") or 0),
            "rate_limited": int(self.r.get("m:rate_limited") or 0),
            "recent_blocks": events,
        }
