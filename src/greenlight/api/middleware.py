"""Rate limit and request size limit."""

import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

from greenlight.config import settings

# Request times per client IP. Kept in memory, so each API instance counts separately.
_hits: defaultdict[str, deque[float]] = defaultdict(deque)


def is_rate_limited(client: str) -> bool:
    now = time.monotonic()
    if len(_hits) > 10_000:  # keep memory bounded
        _hits.clear()
    hits = _hits[client]
    while hits and now - hits[0] > settings.rate_limit_window_seconds:
        hits.popleft()
    if len(hits) >= settings.rate_limit_requests:
        return True
    hits.append(now)
    return False


async def limit_requests(request: Request, call_next):
    if request.url.path == "/health":
        return await call_next(request)

    client = request.client.host if request.client else "unknown"
    if is_rate_limited(client):
        return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)

    # Count the bytes received, because a chunked upload has no Content-Length.
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > settings.max_request_bytes:
            return JSONResponse({"detail": "Request body too large"}, status_code=413)
    request._body = body  # lets the route read the body again

    return await call_next(request)
