"""Security phase 1: production/demo mode, generic sign-in failures, client throttling, sign-out audit,
sign out of all devices, and the staff account command."""

import pytest

from src import accounts, app_mode, auth, database, demo_documents, demo_login, rate_limit
from src.citizen_service import AccessDenied
from src.seed import seed
from tests.security_helpers import audit_events

PW = auth.DEMO_STAFF_PASSWORD
WORKER = "caseworker1@welfare.demo"


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)  # demo mode (conftest): demo logins exist
    yield connection
    connection.close()


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setenv("WELFARE_APP_MODE", "production")


# --- mode -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("value, expected", [
    (None, "production"), ("", "production"), ("prod", "production"), ("Production", "production"),
    ("demo", "demo"), (" DEMO ", "demo"), ("development", "production"),
])
def test_mode_is_production_unless_demo_is_set_explicitly(monkeypatch, value, expected):
    monkeypatch.setattr(app_mode, "_secret", lambda name: None)
    if value is None:
        monkeypatch.delenv("WELFARE_APP_MODE", raising=False)
    else:
        monkeypatch.setenv("WELFARE_APP_MODE", value)
    assert app_mode.mode() == expected


def test_production_seed_creates_no_demo_logins(production):
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    assert connection.execute("SELECT COUNT(*) FROM user_credentials").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM applications").fetchone()[0] > 0  # sample records still load
    assert demo_login.demo_accounts(connection, "SUPERVISOR") == []
    assert demo_login.demo_accounts(connection, "CITIZEN") == []
    connection.close()


def test_production_never_fills_or_accepts_the_published_demo_passwords(db, production):
    assert demo_login.demo_accounts(db, "CASE_WORKER") == []
    assert demo_login.demo_password(db, "CASE_WORKER", WORKER) is None
    assert not demo_documents.enabled()
    with pytest.raises(auth.AuthFailed) as problem:
        auth.sign_in(db, WORKER, PW, role="CASE_WORKER")
    assert str(problem.value) == auth.GENERIC_FAILURE
    assert any("demo account in production" in d for d in audit_events(db, "SIGN_IN_FAILED"))


def test_a_demo_session_stops_working_when_the_server_runs_in_production(db, monkeypatch):
    token = auth.sign_in(db, WORKER, PW, role="CASE_WORKER")["token"]
    assert auth.session_user_id(db, token, role="CASE_WORKER") is not None
    monkeypatch.setenv("WELFARE_APP_MODE", "production")
    assert auth.session_user_id(db, token, role="CASE_WORKER") is None
    assert auth.session_identity(db, token) is None


def test_real_staff_login_works_in_production(db, production):
    user_id = db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR' ORDER BY user_id").fetchone()[0]
    db.execute("DELETE FROM user_credentials WHERE user_id = ?", (user_id,))
    accounts.create_staff_login(db, user_id, "lead@department.example", "Long-Secret-2026x")
    result = auth.sign_in(db, "lead@department.example", "Long-Secret-2026x", role="SUPERVISOR")
    assert auth.session_user_id(db, result["token"], role="SUPERVISOR") == user_id


# --- sign-in messages and throttling ------------------------------------------------------------------


def test_unknown_wrong_locked_and_throttled_all_look_the_same(db):
    messages = set()
    for login, password in (("nobody@welfare.demo", PW), (WORKER, "Wrong12345")):
        with pytest.raises(auth.AuthFailed) as problem:
            auth.sign_in(db, login, password, role="CASE_WORKER")
        messages.add(str(problem.value))
    for _ in range(auth.MAX_FAILED):
        with pytest.raises(auth.AuthFailed):
            auth.sign_in(db, WORKER, "Wrong12345", role="CASE_WORKER")
    with pytest.raises(auth.AuthFailed) as locked:
        auth.sign_in(db, WORKER, PW, role="CASE_WORKER")
    messages.add(str(locked.value))
    client = rate_limit.client_key("ip:203.0.113.9")
    for _ in range(rate_limit.MAX_FAILURES):
        rate_limit.record_failure(client)
    with pytest.raises(auth.AuthFailed) as throttled:
        auth.sign_in(db, "supervisor1@welfare.demo", PW, role="SUPERVISOR", client=client)
    messages.add(str(throttled.value))
    assert messages == {auth.GENERIC_FAILURE}


def test_one_client_is_throttled_after_many_failures_but_others_are_not(db):
    attacker, other = rate_limit.client_key("ip:198.51.100.7"), rate_limit.client_key("ip:198.51.100.8")
    for n in range(rate_limit.MAX_FAILURES):  # spread over many logins, so no single account locks
        with pytest.raises(auth.AuthFailed):
            auth.sign_in(db, f"guess{n}@welfare.demo", "Wrong12345", role="CASE_WORKER", client=attacker)
    with pytest.raises(auth.AuthFailed):
        auth.sign_in(db, WORKER, PW, role="CASE_WORKER", client=attacker)  # right password, still refused
    assert auth.sign_in(db, WORKER, PW, role="CASE_WORKER", client=other)["token"]
    assert audit_events(db, "SIGN_IN_THROTTLED")


def test_throttle_window_expires():
    key = rate_limit.client_key("ip:192.0.2.1")
    for _ in range(rate_limit.MAX_FAILURES):
        rate_limit.record_failure(key, now=1000.0)
    assert rate_limit.is_blocked(key, now=1000.0 + 60)
    assert not rate_limit.is_blocked(key, now=1000.0 + rate_limit.WINDOW_SECONDS + 1)
    assert not rate_limit.is_blocked(None)


def test_failed_sign_ins_and_lockout_are_audited_without_the_typed_login(db):
    typed = "nobody.secret@welfare.demo"
    with pytest.raises(auth.AuthFailed):
        auth.sign_in(db, typed, "Wrong12345", role="CASE_WORKER")
    for _ in range(auth.MAX_FAILED):
        with pytest.raises(auth.AuthFailed):
            auth.sign_in(db, WORKER, "Wrong12345", role="CASE_WORKER")
    details = " ".join(audit_events(db, "SIGN_IN_FAILED") + audit_events(db, "ACCOUNT_LOCKED"))
    assert typed not in details and WORKER not in details and "Wrong12345" not in details
    assert audit_events(db, "ACCOUNT_LOCKED")
    assert any("unknown login" in d for d in audit_events(db, "SIGN_IN_FAILED"))


# --- sign out ---------------------------------------------------------------------------------------


def test_sign_out_is_audited(db):
    result = auth.sign_in(db, WORKER, PW, role="CASE_WORKER")
    auth.sign_out(db, result["token"])
    assert audit_events(db, "SIGNED_OUT", result["user_id"])


def test_sign_out_of_all_devices_ends_only_that_users_sessions(db):
    first = auth.sign_in(db, WORKER, PW, role="CASE_WORKER")
    second = auth.sign_in(db, WORKER, PW, role="CASE_WORKER")
    someone_else = auth.sign_in(db, "supervisor1@welfare.demo", PW, role="SUPERVISOR")
    assert auth.sign_out_everywhere(db, first["token"]) == 2
    assert auth.session_user_id(db, first["token"], role="CASE_WORKER") is None
    assert auth.session_user_id(db, second["token"], role="CASE_WORKER") is None
    assert auth.session_user_id(db, someone_else["token"], role="SUPERVISOR") == someone_else["user_id"]
    assert audit_events(db, "SIGNED_OUT_EVERYWHERE", first["user_id"])


def test_sign_out_of_all_devices_needs_a_valid_session(db):
    with pytest.raises(AccessDenied):
        auth.sign_out_everywhere(db, "not-a-real-token-" + "x" * 30)
    with pytest.raises(AccessDenied):
        auth.sign_out_everywhere(db, None)


# --- staff account command ----------------------------------------------------------------------------


def test_create_staff_login_validates(db):
    citizen = db.execute("SELECT user_id FROM users WHERE role = 'CITIZEN' LIMIT 1").fetchone()[0]
    worker = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id").fetchone()[0]
    with pytest.raises(accounts.AccountError, match="not a Case Worker"):
        accounts.create_staff_login(db, citizen, "x@department.example", "Long-Secret-2026x")
    with pytest.raises(accounts.AccountError, match="already has a login"):
        accounts.create_staff_login(db, worker, "x@department.example", "Long-Secret-2026x")
    assert accounts.staff_password_problems("short1")
    assert accounts.staff_password_problems(auth.DEMO_STAFF_PASSWORD)
    assert accounts.staff_password_problems("onlyletterslong")
    assert not accounts.staff_password_problems("Long-Secret-2026x")


def test_disable_demo_logins_switches_them_off_and_ends_their_sessions(db):
    token = auth.sign_in(db, WORKER, PW, role="CASE_WORKER")["token"]
    count = accounts.disable_demo_logins(db)
    assert count == db.execute("SELECT COUNT(*) FROM user_credentials WHERE is_demo = 1").fetchone()[0]
    assert auth.session_user_id(db, token, role="CASE_WORKER") is None
    with pytest.raises(auth.AuthFailed):
        auth.sign_in(db, WORKER, PW, role="CASE_WORKER")
    assert db.execute("SELECT COUNT(*) FROM user_credentials").fetchone()[0] == count  # nothing deleted


def test_accounts_command_backs_up_before_changing(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    connection = database.connect(path)
    database.create_tables(connection)
    seed(connection)
    connection.close()
    monkeypatch.setattr(accounts, "BACKUP_DIR", tmp_path / "backups")
    assert accounts.main(["--database", str(path), "disable-demo-logins"]) == 1  # needs --yes
    assert not (tmp_path / "backups").exists()
    assert accounts.main(["--database", str(path), "disable-demo-logins", "--yes"]) == 0
    assert len(list((tmp_path / "backups").glob("app.pre-disable-demo-logins-*.db"))) == 1


def test_trusted_proxy_header_is_used_only_when_enabled(monkeypatch):
    import types
    import streamlit as st
    fake = types.SimpleNamespace(ip_address="10.0.0.1", headers={"X-Forwarded-For": "203.0.113.5, 10.0.0.1"})
    monkeypatch.setattr(st, "context", fake)
    monkeypatch.delenv("WELFARE_TRUSTED_PROXY", raising=False)
    assert rate_limit.current_client() == rate_limit.client_key("ip:10.0.0.1")
    monkeypatch.setenv("WELFARE_TRUSTED_PROXY", "1")
    assert rate_limit.current_client() == rate_limit.client_key("ip:203.0.113.5")
