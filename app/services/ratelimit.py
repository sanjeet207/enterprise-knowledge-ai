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
