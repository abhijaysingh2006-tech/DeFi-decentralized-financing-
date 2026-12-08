"""Per-key Redis rate limiter with in-memory fallback."""

import time
from collections import defaultdict

from fastapi import HTTPException, Request, status

from risk_engine.config import get_settings

_mem_counters: dict[str, list[float]] = defaultdict(list)


async def enforce_rate_limit(
    request: Request,
    api_key: str,
    limit_per_min: int,
    bucket: str = "read",
) -> None:
    """Sliding-window 60s rate limit per API key."""
    now = time.time()
    redis_client = getattr(request.app.state, "redis", None)
    key = f"rl:{bucket}:{api_key}:{int(now // 60)}"

    if redis_client is not None:
        try:
            count = await redis_client.incr(key)
            if count == 1:
                await redis_client.expire(key, 65)
            if count > limit_per_min:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded ({limit_per_min}/min for {bucket})",
                )
            return
        except HTTPException:
            raise
        except Exception:
            pass

    # In-memory fallback
    window_start = now - 60.0
    hits = [t for t in _mem_counters[key] if t >= window_start]
    if len(hits) >= limit_per_min:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded ({limit_per_min}/min for {bucket})",
        )
    hits.append(now)
    _mem_counters[key] = hits


def get_read_limit() -> int:
    return get_settings().rate_limit_read_per_min


def get_simulate_limit() -> int:
    return get_settings().rate_limit_simulate_per_min
