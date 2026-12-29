from __future__ import annotations

import asyncio
from collections import deque
import math
import time

from fastapi import HTTPException, Request

from app.core.config import settings


def extract_client_ip(request: Request) -> str:
    """Resolve client IP, respecting X-Forwarded-For behind trusted proxy."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first_ip = forwarded.split(",", 1)[0].strip()
        if first_ip:
            return first_ip
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SlidingWindowRateLimiter:
    """Simple single-process sliding-window rate limiter keyed by client IP."""

    def __init__(
        self,
        *,
        max_requests: int = 30,
        window_seconds: float = 60.0,
        max_keys: int = 10_000,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    def _prune(self, now_mono: float) -> None:
        cutoff = now_mono - self.window_seconds
        stale_keys = []
        for key, dq in self._hits.items():
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq:
                stale_keys.append(key)
        for key in stale_keys:
            self._hits.pop(key, None)

        if len(self._hits) > self.max_keys:
            overflow = len(self._hits) - self.max_keys
            for key in list(self._hits.keys())[:overflow]:
                self._hits.pop(key, None)

    async def check_and_record(
        self,
        key: str,
        *,
        limit: int | None = None,
    ) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        effective_limit = (
            limit if limit is not None else self.max_requests
        )
        now_mono = time.monotonic()
        cutoff = now_mono - self.window_seconds

        async with self._lock:
            dq = self._hits.get(key)
            if dq is None:
                if len(self._hits) >= self.max_keys:
                    self._prune(now_mono)
                dq = deque()
                self._hits[key] = dq
            else:
                while dq and dq[0] <= cutoff:
                    dq.popleft()

            if len(dq) >= effective_limit:
                oldest = dq[0]
                retry_after = max(
                    1,
                    int(math.ceil((oldest + self.window_seconds) - now_mono)),
                )
                return False, retry_after

            dq.append(now_mono)
            return True, 0

    async def enforce(
        self,
        request: Request,
        *,
        limit: int | None = None,
    ) -> None:
        client_ip = extract_client_ip(request)
        effective_limit = (
            limit
            if limit is not None
            else settings.PUBLIC_TRACKING_RATE_LIMIT_PER_MINUTE
        )
        allowed, retry_after = await self.check_and_record(
            client_ip,
            limit=effective_limit,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=(
                    "Too many tracking requests. "
                    f"Please wait {retry_after} seconds and try again."
                ),
                headers={"Retry-After": str(retry_after)},
            )

    async def reset(self) -> None:
        async with self._lock:
            self._hits.clear()


public_tracking_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.PUBLIC_TRACKING_RATE_LIMIT_PER_MINUTE,
    window_seconds=60.0,
)
