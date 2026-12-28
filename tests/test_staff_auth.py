"""Staff sign-in, sessions and role enforcement."""

import pytest
from streamlit.testing.v1 import AppTest

from src import auth, database
from src import demo_secrets
from src.seed import seed
from src.validation import PROJECT_ROOT
from tests.nav import menu_pages, open_app

APP_FILE = str(PROJECT_ROOT / "app.py")
PW = demo_secrets.password("STAFF")


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


def test_every_staff_user_has_a_hashed_login_and_seeding_is_repeatable(db):
    rows = db.execute("SELECT u.role, c.login_id, c.password_hash, c.citizen_id FROM users u "
                      "JOIN user_credentials c USING (user_id) WHERE u.role <> 'CITIZEN' ORDER BY u.user_id").fetchall()
    # case worker x2 and supervisor get logins; the retired Demo Admin user row is kept but gets none on a fresh seed
    assert len(rows) == 3 and {r["role"] for r in rows} == {"CASE_WORKER", "SUPERVISOR"}
    assert db.execute("SELECT COUNT(*) FROM users WHERE role <> 'CITIZEN'").fetchone()[0] == 4
    assert [r["login_id"] for r in rows if r["role"] == "CASE_WORKER"][0] == "caseworker1@welfare.demo"
    for r in rows:
        assert r["password_hash"].startswith("scrypt$") and PW not in r["password_hash"] and r["citizen_id"] is None
    assert auth.seed_demo_staff(db) == 0


@pytest.mark.parametrize("role,login", [("CASE_WORKER", "caseworker1@welfare.demo"),
                                        ("SUPERVISOR", "supervisor1@welfare.demo")])
def test_staff_sign_in_works_only_through_their_own_role(db, role, login):
    result = auth.sign_in(db, login, PW, role=role)
    assert auth.session_user_id(db, result["token"], role=role) == result["user_id"]
    for other in {"CASE_WORKER", "SUPERVISOR", "DEMO_ADMIN", "CITIZEN"} - {role}:
        assert auth.session_user_id(db, result["token"], role=other) is None
        with pytest.raises(auth.AuthFailed):
            auth.sign_in(db, login, PW, role=other)
    assert db.execute("SELECT COUNT(*) FROM audit_log WHERE event_type = 'STAFF_SIGNED_IN'").fetchone()[0] == 1


def test_citizen_session_is_useless_for_staff_pages(db):
    token = auth.start_session(db, 101)
    for role in ("CASE_WORKER", "SUPERVISOR", "DEMO_ADMIN"):
        assert auth.session_user_id(db, token, role=role) is None


def test_wrong_password_is_generic_and_locks_after_five_attempts(db):
    for _ in range(5):
        with pytest.raises(auth.AuthFailed) as problem:
            auth.sign_in(db, "supervisor1@welfare.demo", "Wrong12345", role="SUPERVISOR")
    with pytest.raises(auth.AuthFailed) as locked:  # generic since security phase 1
        auth.sign_in(db, "supervisor1@welfare.demo", PW, role="SUPERVISOR")
    assert str(locked.value) == auth.GENERIC_FAILURE
    with pytest.raises(auth.AuthFailed) as unknown:
        auth.sign_in(db, "nobody@welfare.demo", "Wrong12345", role="SUPERVISOR")
    assert str(unknown.value) == auth.GENERIC_FAILURE


def test_a_switched_off_account_cannot_sign_in_and_its_sessions_stop_working(db):
    token = auth.sign_in(db, "caseworker1@welfare.demo", PW, role="CASE_WORKER")["token"]
    db.execute("UPDATE user_credentials SET is_active = 0 WHERE login_id = 'caseworker1@welfare.demo'")
    assert auth.session_user_id(db, token, role="CASE_WORKER") is None
    with pytest.raises(auth.AuthFailed):
        auth.sign_in(db, "caseworker1@welfare.demo", PW, role="CASE_WORKER")


def test_sign_out_revokes_a_staff_session(db):
    result = auth.sign_in(db, "supervisor1@welfare.demo", PW, role="SUPERVISOR")
    auth.sign_out(db, result["token"])
    assert auth.session_user_id(db, result["token"], role="SUPERVISOR") is None


# --- the screens ---------------------------------------------------------------------


def staff_entry(role):
    at = AppTest.from_file(APP_FILE, default_timeout=60).run()
    next(b for b in at.button if b.key == f"enter_{role}").click().run()
    return at


def test_staff_sign_in_screen_opens_the_workspace(seeded_file):
    at = staff_entry("SUPERVISOR")
    at.text_input(key="staff_login_SUPERVISOR").input("supervisor1@welfare.demo")
    at.text_input(key="staff_password_SUPERVISOR").input(PW)
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert not at.exception and not at.error
    assert "Audit Logs" in menu_pages(at)


def test_staff_sign_in_screen_rejects_the_wrong_role_and_password(seeded_file):
    at = staff_entry("SUPERVISOR")
    at.text_input(key="staff_login_SUPERVISOR").input("caseworker1@welfare.demo")
    at.text_input(key="staff_password_SUPERVISOR").input(PW)
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert at.error[0].value == auth.GENERIC_FAILURE and not menu_pages(at)


def test_forged_or_cross_role_token_shows_sign_in_not_data(seeded_file):
    at = AppTest.from_file(APP_FILE, default_timeout=30)
    at.session_state["entered"] = True
    at.session_state["portal"] = "SUPERVISOR"
    at.session_state["staff_token_SUPERVISOR"] = "forged"
    at.run()
    assert not menu_pages(at) and at.title[0].value == "Supervisor sign-in"
    # a real case-worker session must not open the supervisor workspace
    db = database.connect(seeded_file)
    token = auth.start_session(db, 1)
    at2 = AppTest.from_file(APP_FILE, default_timeout=30)
    at2.session_state["entered"] = True
    at2.session_state["portal"] = "SUPERVISOR"
    at2.session_state["staff_token_SUPERVISOR"] = token
    at2.run()
    assert not menu_pages(at2) and at2.title[0].value == "Supervisor sign-in"


def test_staff_sign_out_returns_to_landing_and_revokes(seeded_file):
    at = open_app(APP_FILE, "SUPERVISOR", 60)
    token = at.session_state["staff_token_SUPERVISOR"]
    next(b for b in at.sidebar.button if b.key == "sign_out").click().run()
    assert any((b.key or "").startswith("enter_") for b in at.button)
    assert auth.session_user_id(database.connect(seeded_file), token, role="SUPERVISOR") is None
