"""Per-IP request throttling for the unauthenticated auth endpoints (NFR §8).

The existing protections are per-account (5 PIN attempts locks the user, 5 OTP
attempts kills the code). Neither stops an attacker walking the phone-number
space from one IP, and `POST /v1/auth/otp/send` had no limit at all — free SMS
on someone else's bill once the dev stub is replaced by a real gateway.

Deliberately dependency-free and in-process: a fixed-window counter in a dict.
That is honest about its limits — the window resets hard, and each worker keeps
its own counters, so N workers allow N×limit. It raises the cost of a brute
force by orders of magnitude, which is the point. Swap the backend for Redis
when the deployment grows past one box; `_Bucket` is the only thing to replace.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from fastapi import HTTPException, Request, status


@dataclass
class _Bucket:
    """Fixed-window counter: `hits` since `window_start`."""

    window_start: float
    hits: int = 0


@dataclass
class RateLimiter:
    """Allow `limit` requests per `window_seconds` per key."""

    limit: int
    window_seconds: int
    name: str = "requests"
    _buckets: dict[str, _Bucket] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    # Sweep stale buckets occasionally so a long-lived process that has seen
    # many distinct IPs does not hold them all forever.
    _last_sweep: float = 0.0

    def _key(self, request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    def check(self, request: Request) -> None:
        """Raise 429 when the caller is over budget, otherwise count the hit."""
        now = time.monotonic()
        key = self._key(request)
        with self._lock:
            self._maybe_sweep(now)
            bucket = self._buckets.get(key)
            if bucket is None or now - bucket.window_start >= self.window_seconds:
                self._buckets[key] = _Bucket(window_start=now, hits=1)
                return
            bucket.hits += 1
            if bucket.hits > self.limit:
                retry_after = int(self.window_seconds - (now - bucket.window_start)) + 1
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    f"Too many {self.name}. Try again in {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )

    def _maybe_sweep(self, now: float) -> None:
        if now - self._last_sweep < self.window_seconds:
            return
        self._last_sweep = now
        cutoff = now - self.window_seconds
        for key in [k for k, b in self._buckets.items() if b.window_start < cutoff]:
            del self._buckets[key]

    def reset(self) -> None:
        """Clear all counters. Used by tests to isolate cases."""
        with self._lock:
            self._buckets.clear()
            self._last_sweep = 0.0

    def __call__(self, request: Request) -> None:
        """Usable directly as a FastAPI dependency."""
        self.check(request)


# OTP send is the expensive one — each hit is an SMS. Kept tightest.
otp_send_limiter = RateLimiter(limit=5, window_seconds=300, name="OTP requests")
# Credential-guessing surface: login, PIN set, invite acceptance, OTP verify.
credential_limiter = RateLimiter(limit=20, window_seconds=300, name="attempts")


def reset_all() -> None:
    otp_send_limiter.reset()
    credential_limiter.reset()
