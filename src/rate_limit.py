"""Sign-in throttling per client, on top of the per-account lockout in src/auth.py.

The account lockout (5 wrong passwords -> 15 minutes) protects one account. This limit protects
against one client trying many accounts or many passwords: after MAX_FAILURES failed sign-ins
from the same client within WINDOW_SECONDS, further sign-ins from it are refused until the
window has passed. A refused attempt gets the same generic message as a wrong password.

The client is the IP address Streamlit reports, or the browser session when there is none.
Behind a reverse proxy every request comes from the proxy's address, so one client's failures
would pause sign-in for everybody. Set WELFARE_TRUSTED_PROXY=1 only when a proxy you control
sets X-Forwarded-For; the first address in that header is then used instead.
A successful sign-in does not clear the count (a client with one valid account could otherwise
keep guessing others). Only a SHA-256 of the client is kept, in memory, in this process. A
restart clears it, and several server processes keep separate counts (see docs/SECURITY.md
for a shared store later).
"""

import hashlib
import os
import threading
import time

MAX_FAILURES = 10
WINDOW_SECONDS = 15 * 60

_lock = threading.Lock()
_failures: dict[str, list[float]] = {}


def client_key(raw: str | None) -> str | None:
    if not raw:
        return None
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _recent(key: str, now: float) -> list[float]:
    stamps = [t for t in _failures.get(key, []) if now - t < WINDOW_SECONDS]
    if stamps:
        _failures[key] = stamps
    else:
        _failures.pop(key, None)
    return stamps


def is_blocked(key: str | None, now: float | None = None) -> bool:
    if key is None:
        return False
    with _lock:
        return len(_recent(key, now if now is not None else time.monotonic())) >= MAX_FAILURES


def record_failure(key: str | None, now: float | None = None) -> None:
    if key is None:
        return
    moment = now if now is not None else time.monotonic()
    with _lock:
        _recent(key, moment)
        _failures.setdefault(key, []).append(moment)


def reset(key: str | None = None) -> None:
    """Forget one client's failures, or everything (used by tests)."""
    with _lock:
        if key is None:
            _failures.clear()
        else:
            _failures.pop(key, None)


def current_client() -> str | None:
    """A key for the client of the running Streamlit script: its IP address, else its session."""
    try:
        import streamlit as st
        ip = None
        if os.environ.get("WELFARE_TRUSTED_PROXY") == "1":
            forwarded = st.context.headers.get("X-Forwarded-For") or ""
            ip = forwarded.split(",")[0].strip() or None
        ip = ip or st.context.ip_address
        if ip:
            return client_key("ip:" + ip)
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        ctx = get_script_run_ctx()
        return client_key("session:" + ctx.session_id) if ctx else None
    except Exception:  # noqa: BLE001 - outside Streamlit there is no client
        return None
