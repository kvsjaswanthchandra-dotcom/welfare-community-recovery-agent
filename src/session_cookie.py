"""Persist the server-side session token in a browser cookie.

Streamlit has no API for setting cookies, only for reading them from
``st.context.cookies``. The token is therefore written with a tiny component
that sets ``document.cookie`` on the page. The cookie only carries the same
random token that would otherwise live in ``st.session_state``; the identity
and role are still looked up in the database on every run.

The cookie is deliberately not HttpOnly (JavaScript must be able to write it).
That matches the demo's threat model: the token is random, only its SHA-256
hash is stored, it expires after ``auth.SESSION_HOURS`` and sign-out revokes it.
Other protections: SameSite=Strict (not sent by other sites' links or forms),
Secure whenever the page is served over HTTPS, and only a well-formed token is
ever looked up. The role always comes from the database, never from the cookie.
"""

import json
import re

import streamlit as st
import streamlit.components.v1 as components

from src import auth

COOKIE_NAME = "welfare_session"
MAX_AGE_SECONDS = int(auth.SESSION_HOURS * 3600)
_REMEMBERED = "_session_cookie_token"
# auth.start_session uses secrets.token_urlsafe(32): 43 URL-safe characters.
_TOKEN_SHAPE = re.compile(r"[A-Za-z0-9_-]{32,128}")


def _run_script(script: str) -> None:
    try:
        components.html(script, height=0)
    except Exception:  # a missing component runtime must never break the app
        pass


def _write_script(value: str, max_age: int) -> str:
    name = json.dumps(COOKIE_NAME)
    token = json.dumps(value)
    return (
        "<script>(function(){"
        f"var name={name}, value={token};"
        f"var cookie=name+'='+encodeURIComponent(value)+'; path=/; max-age={max_age}; SameSite=Strict';"
        "var w;try{w=window.parent||window;w.document;}catch(e){w=window;}"
        # Over HTTPS the cookie is never sent on a plain-HTTP request.
        "if(w.location&&w.location.protocol==='https:'){cookie+='; Secure';}"
        "try{w.document.cookie=cookie;}catch(e){}"
        "})();</script>"
    )


def read_token() -> str | None:
    """The session token from the browser cookie, or None."""
    try:
        value = st.context.cookies.get(COOKIE_NAME)
    except Exception:
        return None
    if not isinstance(value, str) or not _TOKEN_SHAPE.fullmatch(value):
        return None  # empty, cleared or tampered with: never looked up
    return value


def remember(token: str) -> None:
    """Write the token to the cookie once per Streamlit session."""
    if not token or st.session_state.get(_REMEMBERED) == token:
        return
    _run_script(_write_script(token, MAX_AGE_SECONDS))
    st.session_state[_REMEMBERED] = token


def forget() -> None:
    """Expire the cookie on the browser."""
    st.session_state.pop(_REMEMBERED, None)
    _run_script(_write_script("", 0))
