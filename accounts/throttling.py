"""Simple in-memory sliding-window throttle for the auth endpoints.

Counters live in process memory: they reset on restart and are NOT shared
across multiple worker processes. That is fine for the single-process dev
server and modest deployments; for a multi-worker production setup, back this
with a shared cache (e.g. Redis) instead.

`X-Forwarded-For` is honoured so the real client IP survives the same-origin
Next.js API proxy (the proxy forwards the header as-is). Only trust it when
the backend is not directly reachable from the internet — i.e. it must sit
behind the proxy.
"""
import threading
import time
from collections import defaultdict, deque

# Login: 5 failed attempts per 5 minutes, keyed on the account identifier.
LOGIN_LIMIT = 5
LOGIN_WINDOW = 300
# Register: 10 registration attempts per hour, keyed on the client IP.
REGISTER_LIMIT = 10
REGISTER_WINDOW = 3600
# Email OTP verification: 10 failed attempts per 10 minutes per email/IP.
VERIFY_OTP_LIMIT = 10
VERIFY_OTP_WINDOW = 600
# Resend OTP: 4 resend requests per 15 minutes per email, 12 per hour per IP.
RESEND_OTP_LIMIT = 4
RESEND_OTP_WINDOW = 900
RESEND_OTP_IP_LIMIT = 12
RESEND_OTP_IP_WINDOW = 3600

_lock = threading.Lock()
_attempts: dict[str, deque] = defaultdict(deque)


def client_ip(request) -> str:
    """Best-effort client IP: first X-Forwarded-For entry, else REMOTE_ADDR."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def is_throttled(key: str, limit: int, window: int) -> bool:
    """True when `key` already made `limit` attempts within the last `window` seconds."""
    now = time.monotonic()
    with _lock:
        attempts = _attempts[key]
        while attempts and attempts[0] <= now - window:
            attempts.popleft()
        return len(attempts) >= limit


def record_attempt(key: str) -> None:
    with _lock:
        _attempts[key].append(time.monotonic())