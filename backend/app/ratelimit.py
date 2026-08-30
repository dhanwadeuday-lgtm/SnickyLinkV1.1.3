"""In-memory sliding-window rate limiter (spec section 18).

Per-IP buckets; per-route class limits. For multi-node production deploys
swap the store for Redis (interface kept minimal for that purpose).
"""
import time
from collections import defaultdict, deque
from fastapi import Request, HTTPException
from .config import settings

_buckets: dict[str, deque] = defaultdict(deque)
WINDOW = 60.0


def _allow(key: str, limit: int) -> bool:
    now = time.monotonic()
    q = _buckets[key]
    while q and q[0] < now - WINDOW:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def check_rate_limit(request: Request):
    """Route-class limits: strict on auth, moderate on writes, loose reads."""
    ip = request.client.host if request.client else "unknown"
    path = request.url.path
    method = request.method
    if path.startswith("/auth/"):
        limit, cls = settings.RATE_LIMIT_AUTH_PER_MIN, "auth"
    elif method in ("POST", "PATCH", "DELETE") and (
            path.startswith("/community") or path.startswith("/chat")):
        limit, cls = settings.RATE_LIMIT_POST_PER_MIN, "write"
    else:
        limit, cls = settings.RATE_LIMIT_GENERAL_PER_MIN, "general"
    if not _allow(f"{cls}:{ip}", limit):
        raise HTTPException(429, "Too many requests — please slow down a little")


def reset_rate_limits():
    """Test helper."""
    _buckets.clear()
