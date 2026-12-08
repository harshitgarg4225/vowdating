"""A small limiter for public forms, so nobody can hammer sign-in, joining or the enquiry forms.

It lives in memory: there is one server, and forgetting everything on a restart is fine.
"""
import time

HITS: dict[str, list[float]] = {}


def who(request) -> str:
    """The caller's address. Uvicorn is started with --proxy-headers, so this is the visitor, not Railway's proxy."""
    return request.client.host if request.client else "?"


def allow(key: str, limit: int, seconds: int) -> bool:
    """May this go ahead? Counts it if so. `key` names the caller and the action, such as "login:1.2.3.4"."""
    at = time.time()
    recent = [t for t in HITS.get(key, []) if t > at - seconds]
    if len(recent) >= limit:
        HITS[key] = recent
        return False
    HITS[key] = recent + [at]
    if len(HITS) > 20000:                                   # a flood of different callers: drop whatever has gone quiet
        for k in [k for k, v in HITS.items() if not v or v[-1] < at - 3600]:
            del HITS[k]
    return True


def used(key: str, seconds: int) -> int:
    at = time.time()
    return len([t for t in HITS.get(key, []) if t > at - seconds])


def forget(key: str):
    HITS.pop(key, None)
