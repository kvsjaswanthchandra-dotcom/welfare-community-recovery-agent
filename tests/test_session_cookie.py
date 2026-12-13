"""Browser session persistence: what the cookie carries and when it is refused. Synthetic data only."""

from datetime import datetime, timedelta

import pytest
from streamlit.testing.v1 import AppTest

from src import auth, database, session_cookie
from tests.nav import menu_pages
from tests.test_auth import APP_FILE


def test_cookie_script_sets_safe_flags():
    script = session_cookie._write_script("abc_DEF-123", 3600)
    assert "SameSite=Strict" in script and "max-age=3600" in script and "path=/" in script
    assert "'; Secure'" in script and "https:" in script  # Secure whenever served over HTTPS
    assert "encodeURIComponent(value)" in script
    assert "HttpOnly" not in script  # cannot be set from JavaScript; documented in the module


def test_cookie_lifetime_matches_the_server_session():
    assert session_cookie.MAX_AGE_SECONDS == auth.SESSION_HOURS * 3600


@pytest.mark.parametrize("value", ["", "short", "x" * 200, "abc;def=1" + "a" * 40, "<script>" + "a" * 40, None, 42])
def test_malformed_cookie_values_are_never_looked_up(monkeypatch, value):
    monkeypatch.setattr(session_cookie.st, "context", type("C", (), {"cookies": {session_cookie.COOKIE_NAME: value}})())
    assert session_cookie.read_token() is None


def test_real_token_shape_is_accepted(monkeypatch):
    token = "A" * 43
    monkeypatch.setattr(session_cookie.st, "context", type("C", (), {"cookies": {session_cookie.COOKIE_NAME: token}})())
    assert session_cookie.read_token() == token


def _token(seeded_file, user_id: int, **kwargs) -> str:
    db = database.connect(seeded_file)
    try:
        return auth.start_session(db, user_id, **kwargs)
    finally:
        db.close()


def _landing(at) -> bool:
    return any((b.key or "").startswith("enter_") for b in at.button) and not menu_pages(at)


def test_revoked_cookie_session_does_not_sign_in(seeded_file, monkeypatch):
    token = _token(seeded_file, 101)
    db = database.connect(seeded_file)
    auth.sign_out(db, token)
    db.close()
    monkeypatch.setattr(session_cookie, "read_token", lambda: token)
    assert _landing(AppTest.from_file(APP_FILE, default_timeout=30).run())


def test_expired_cookie_session_does_not_sign_in(seeded_file, monkeypatch):
    token = _token(seeded_file, 101, now=datetime.now() - timedelta(hours=auth.SESSION_HOURS + 1))
    monkeypatch.setattr(session_cookie, "read_token", lambda: token)
    assert _landing(AppTest.from_file(APP_FILE, default_timeout=30).run())


def test_staff_cookie_restores_the_role_from_the_database(seeded_file, monkeypatch):
    db = database.connect(seeded_file)
    supervisor = db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]
    db.close()
    token = _token(seeded_file, supervisor)
    monkeypatch.setattr(session_cookie, "read_token", lambda: token)
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    assert not at.exception and at.session_state["portal"] == "SUPERVISOR"
