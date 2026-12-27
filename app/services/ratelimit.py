"""Per-person request limit (sliding window). In memory: one process. Behind several instances this moves to Redis."""
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional


class SlidingWindow:
    def __init__(self, limit: int, window_seconds: float = 60.0):
        self.limit = limit
        self.window = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def allow(self, key: str, now: Optional[float] = None) -> bool:
        if now is None and _redis() is not None:
            shared = self._allow_shared(key)
            if shared is not None:
                return shared
        now = time.monotonic() if now is None else now
        hits = self._hits[key]
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


def client_key(request) -> str:
    """Who is calling, for the sign-in limit. Behind a reverse proxy every request arrives from the proxy's address, so
    one shared bucket would let anyone block everyone's sign-in. With TRUSTED_PROXY on, use the address the proxy itself
    recorded: the last entry of X-Forwarded-For (earlier entries are written by the caller and can be faked)."""
    from app import config
    if config.TRUSTED_PROXY:
        parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if parts:
            return parts[-1][:64]
    return request.client.host if request.client else "unknown"


_client = None
_client_tried = False


def _redis():
    """A shared counter store when REDIS_URL is set (several copies of the app then share one limit). None means use
    this process's memory. A missing package or an unreachable server never blocks anyone: the limit falls back."""
    global _client, _client_tried
    if _client_tried:
        return _client
    _client_tried = True
    from app import config
    if config.REDIS_URL:
        try:
            import redis
            _client = redis.Redis.from_url(config.REDIS_URL, socket_timeout=0.25, socket_connect_timeout=0.25)
        except Exception:  # package not installed or bad URL
            _client = None
    return _client


def _allow_shared(self, key: str):
    """Fixed window in Redis: one counter per person per window, expiring by itself. True/False, or None on failure."""
    try:
        bucket = f"rl:{self.limit}:{self.window}:{key}:{int(time.time() // self.window)}"
        pipe = _redis().pipeline()
        pipe.incr(bucket)
        pipe.expire(bucket, int(self.window) + 1)
        count = pipe.execute()[0]
        return count <= self.limit
    except Exception:
        return None


SlidingWindow._allow_shared = _allow_shared
