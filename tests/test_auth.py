"""Citizen registration, sign-in, sessions, isolation and the sign-in screens."""

from datetime import timedelta

import pytest
from streamlit.testing.v1 import AppTest

from src import auth, citizen_portal, citizen_service, database, session_cookie
from src import demo_secrets
from src.seed import seed
from src.validation import PROJECT_ROOT
from tests.nav import menu_pages, open_app

APP_FILE = str(PROJECT_ROOT / "app.py")
GOOD = dict(name="Priya Test", login="priya.test@example.org", password="Sunrise2026", confirm="Sunrise2026")


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


def register(db, **changes):
    return auth.register_citizen(db, **{**GOOD, **changes})


# --- registration -------------------------------------------------------------------


def test_registration_creates_user_credentials_and_unique_citizen_id(db):
    first = register(db)
    second = register(db, login="9111111111", name="Second Person")
    assert first["citizen_id"] == "CIT076" and second["citizen_id"] == "CIT077"
    row = db.execute("SELECT role, display_name, applicant_id FROM users WHERE user_id = ?",
                     (first["user_id"],)).fetchone()
    assert (row["role"], row["display_name"], row["applicant_id"]) == ("CITIZEN", "Priya Test", None)
    assert db.execute("SELECT event_type FROM audit_log WHERE user_id = ?",
                      (first["user_id"],)).fetchone()[0] == "CITIZEN_REGISTERED"


def test_email_is_stored_lower_case_and_mobile_accepted(db):
    register(db, login="  Priya.Test@Example.ORG ")
    assert db.execute("SELECT login_id, login_kind FROM user_credentials WHERE citizen_id='CIT076'"
                      ).fetchone()[:] == ("priya.test@example.org", "EMAIL")


@pytest.mark.parametrize("changes,fragment", [
    ({"name": ""}, "full name"), ({"name": "X1"}, "full name"),
    ({"login": "not-an-email"}, "valid email"), ({"login": "12345"}, "valid email"),
    ({"password": "short1", "confirm": "short1"}, "8 to 128"),
    ({"password": "onlyletters", "confirm": "onlyletters"}, "letter and one number"),
    ({"password": "12345678", "confirm": "12345678"}, "letter and one number"),
    ({"confirm": "Different2026"}, "do not match"),
])
def test_invalid_registration_is_refused_and_saves_nothing(db, changes, fragment):
    users_before = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    with pytest.raises(auth.InvalidRegistration) as problem:
        register(db, **changes)
    assert fragment in " ".join(problem.value.errors)
    assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == users_before


def test_duplicate_account_is_prevented_even_with_different_capitals(db):
    register(db)
    with pytest.raises(auth.InvalidRegistration, match="already exists"):
        register(db, login="PRIYA.TEST@example.org", name="Someone Else")
    assert db.execute("SELECT COUNT(*) FROM user_credentials WHERE login_kind = 'EMAIL' AND citizen_id IS NOT NULL").fetchone()[0] == 1


def test_demo_citizen_login_cannot_be_registered_again(db):
    with pytest.raises(auth.InvalidRegistration, match="already exists"):
        register(db, login="9000000001")


# --- passwords ----------------------------------------------------------------------


def test_password_is_hashed_salted_and_never_stored_in_plaintext(db):
    register(db)
    register(db, login="9222222222", name="Same Password")
    hashes = [r[0] for r in db.execute("SELECT password_hash FROM user_credentials WHERE is_demo = 0")]
    assert all(h.startswith("scrypt$") for h in hashes)
    assert hashes[0] != hashes[1]  # random salt: same password, different hash
    dump = " ".join(str(tuple(r)) for t in ("user_credentials", "users", "audit_log")
                    for r in db.execute(f"SELECT * FROM {t}"))
    assert "Sunrise2026" not in dump and demo_secrets.password("CITIZEN") not in dump


def test_verify_password_accepts_right_and_rejects_wrong_or_garbage():
    stored = auth.hash_password("Sunrise2026")
    assert auth.verify_password("Sunrise2026", stored)
    assert not auth.verify_password("sunrise2026", stored)
    assert not auth.verify_password("x", "garbage") and not auth.verify_password("x", "scrypt$a$b")


# --- sign-in ------------------------------------------------------------------------


def test_new_citizen_can_sign_in_with_email_or_after_registering(db):
    account = register(db)
    result = auth.sign_in(db, "priya.test@example.org", "Sunrise2026")
    assert result["user_id"] == account["user_id"]
    assert auth.session_user_id(db, result["token"]) == account["user_id"]


def test_invalid_credentials_give_one_generic_message(db):
    register(db)
    for login, password in [("priya.test@example.org", "WrongPass1"), ("nobody@example.org", "Sunrise2026"),
                            ("", ""), ("9333333333", "x")]:
        with pytest.raises(auth.AuthFailed) as problem:
            auth.sign_in(db, login, password)
        assert str(problem.value) == auth.GENERIC_FAILURE


def test_account_locks_after_five_failures_and_right_password_is_then_refused(db):
    register(db)
    for _ in range(auth.MAX_FAILED):
        with pytest.raises(auth.AuthFailed):
            auth.sign_in(db, "priya.test@example.org", "WrongPass1")
    # Security phase 1: the locked account gets the same generic message as a wrong password,
    # so the message does not reveal that the account exists or is locked.
    with pytest.raises(auth.AuthFailed) as problem:
        auth.sign_in(db, "priya.test@example.org", "Sunrise2026")
    assert str(problem.value) == auth.GENERIC_FAILURE


def test_successful_sign_in_resets_failed_attempts(db):
    register(db)
    for _ in range(3):
        with pytest.raises(auth.AuthFailed):
            auth.sign_in(db, "priya.test@example.org", "WrongPass1")
    auth.sign_in(db, "priya.test@example.org", "Sunrise2026")
    assert db.execute("SELECT failed_attempts FROM user_credentials WHERE citizen_id='CIT076'").fetchone()[0] == 0


def test_staff_cannot_sign_in_through_the_citizen_door(db):
    with pytest.raises(auth.AuthFailed):
        auth.sign_in(db, "caseworker1@welfare.demo", demo_secrets.password("STAFF"))


# --- sessions -----------------------------------------------------------------------


def test_session_expires_and_sign_out_revokes(db):
    token = auth.start_session(db, 101)
    assert auth.session_user_id(db, token) == 101
    later = auth._now() + timedelta(hours=auth.SESSION_HOURS, minutes=1)
    assert auth.session_user_id(db, token, now=later) is None
    auth.sign_out(db, token)
    assert auth.session_user_id(db, token) is None
    assert auth.session_user_id(db, None) is None and auth.session_user_id(db, "forged") is None


def test_only_the_hash_of_a_token_is_stored(db):
    token = auth.start_session(db, 101)
    assert token not in str([tuple(r) for r in db.execute("SELECT * FROM user_sessions")])


def test_session_identity_reads_the_role_from_the_database(db):
    citizen = auth.start_session(db, 101)
    staff = auth.start_session(db, 1)  # user 1 is a case worker
    assert auth.session_identity(db, citizen) == {"user_id": 101, "role": "CITIZEN"}
    assert auth.session_identity(db, staff) == {"user_id": 1, "role": "CASE_WORKER"}
    assert auth.session_identity(db, "forged") is None
    later = auth._now() + timedelta(hours=auth.SESSION_HOURS, minutes=1)
    assert auth.session_identity(db, citizen, now=later) is None


def test_require_citizen_refuses_a_missing_or_staff_session(db):
    with pytest.raises(citizen_service.AccessDenied):
        auth.require_citizen(db, None)
    staff_token = auth.start_session(db, 1)  # user 1 is a case worker
    with pytest.raises(citizen_service.AccessDenied):
        auth.require_citizen(db, staff_token)


# --- returning citizens and isolation ------------------------------------------------


def test_returning_demo_citizen_gets_existing_profile_and_applications(db):
    result = auth.sign_in(db, "9000000001", demo_secrets.password("CITIZEN"))
    assert result["user_id"] == 101
    assert citizen_service.get_profile(db, 101)["name"]
    ids = [a["application_id"] for a in citizen_service.list_applications(db, 101)]
    assert "APP001" in ids and "APP031" not in ids


def test_demo_accounts_are_idempotent_and_keep_ids(db):
    assert auth.seed_demo_citizens(db) == 0
    rows = db.execute("SELECT user_id, citizen_id, is_demo FROM user_credentials "
                      "WHERE citizen_id IS NOT NULL ORDER BY user_id").fetchall()
    assert [tuple(r) for r in rows] == [(101, "CIT001", 1), (116, "CIT016", 1), (131, "CIT031", 1),
                                        (146, "CIT046", 1), (161, "CIT061", 1)]


def test_seeding_never_overwrites_a_real_registration(db):
    db.execute("DELETE FROM user_credentials WHERE user_id = 101")
    real = register(db, login="9000000001", name="Real Owner") if False else None  # mobile is reserved by format
    db.execute("INSERT INTO users (user_id, display_name, role) VALUES (500, 'Real Owner', 'CITIZEN')")
    db.execute("INSERT INTO user_credentials (user_id, citizen_id, login_id, login_kind, password_hash, created_at) "
               "VALUES (500, 'CIT500', '9000000001', 'MOBILE', ?, 'now')", (auth.hash_password("Mine12345"),))
    assert auth.seed_demo_citizens(db) == 0
    assert auth.sign_in(db, "9000000001", "Mine12345")["user_id"] == 500
    assert db.execute("SELECT COUNT(*) FROM user_credentials WHERE user_id = 101").fetchone()[0] == 0


def test_citizen_cannot_read_another_citizens_application(db):
    for call in (citizen_service.track_application, citizen_service.get_fix_checklist):
        with pytest.raises(citizen_service.AccessDenied):
            call(db, 101, "APP031")  # APP031 belongs to citizen 131


def test_new_citizen_without_applications_sees_nothing_of_others(db):
    account = register(db)
    with pytest.raises(citizen_service.AccessDenied):
        citizen_service.list_applications(db, account["user_id"])


# --- the screens --------------------------------------------------------------------


def start_citizen_entry(seeded_file):
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    next(b for b in at.button if b.key == "enter_CITIZEN").click().run()
    return at


def press(at, label):
    next(b for b in at.button if b.label == label).click().run()


def test_sign_up_screen_creates_account_and_shows_profile_page(seeded_file):
    at = start_citizen_entry(seeded_file)
    at.text_input(key="su_name").input("Priya Test")
    at.text_input(key="su_login").input("priya.test@example.org")
    at.text_input(key="su_password").input("Sunrise2026")
    at.text_input(key="su_confirm").input("Sunrise2026")
    press(at, "Create account")
    assert not at.exception and not at.error
    assert at.title[0].value == "Complete My Profile"
    assert menu_pages(at) == citizen_portal.NAV_ITEMS
    db = database.connect(seeded_file)
    assert db.execute("SELECT citizen_id FROM user_credentials WHERE login_id='priya.test@example.org'"
                      ).fetchone()[0] == "CIT076"


def test_sign_up_screen_shows_errors_and_creates_nothing(seeded_file):
    at = start_citizen_entry(seeded_file)
    at.text_input(key="su_name").input("Priya Test")
    at.text_input(key="su_login").input("bad")
    at.text_input(key="su_password").input("abc")
    at.text_input(key="su_confirm").input("xyz")
    press(at, "Create account")
    assert len(at.error) >= 3
    assert database.connect(seeded_file).execute("SELECT COUNT(*) FROM users").fetchone()[0] == 9


def test_sign_in_screen_opens_returning_citizens_dashboard(seeded_file):
    at = start_citizen_entry(seeded_file)
    at.text_input(key="si_login").input("9000000001")
    at.text_input(key="si_password").input(demo_secrets.password("CITIZEN"))
    press(at, "Sign in")
    assert not at.exception and not at.error
    assert at.title[0].value == "Welcome, Aaravi"  # a returning citizen lands on Home
    assert menu_pages(at) == citizen_portal.NAV_ITEMS


def test_sign_in_screen_rejects_wrong_password_with_generic_error(seeded_file):
    at = start_citizen_entry(seeded_file)
    at.text_input(key="si_login").input("9000000001")
    at.text_input(key="si_password").input("WrongPass1")
    press(at, "Sign in")
    assert at.error[0].value == auth.GENERIC_FAILURE and not menu_pages(at)


def test_sign_out_revokes_session_and_returns_to_landing(seeded_file):
    at = open_app(APP_FILE, "CITIZEN", 30, 101)
    token = at.session_state["citizen_token"]
    next(b for b in at.button if b.key == "sign_out").click().run()
    assert any((b.key or "").startswith("enter_") for b in at.button)
    db = database.connect(seeded_file)
    assert auth.session_user_id(db, token) is None


def test_sign_out_forgets_the_page_so_the_next_person_starts_at_home(seeded_file):
    at = open_app(APP_FILE, "CITIZEN", 30, 101,
                  state={"citizen_page": "Check Eligibility", "citizen_scheme": "DEMO-FARM"})
    next(b for b in at.button if b.key == "sign_out").click().run()
    assert "citizen_page" not in at.session_state and "citizen_scheme" not in at.session_state


def test_staff_sign_out_forgets_the_open_case(seeded_file):
    at = open_app(APP_FILE, "CASE_WORKER", 30, state={"page": "Case Workspace"})
    next(b for b in at.button if b.key == "sign_out").click().run()
    assert "page" not in at.session_state and "cw_case" not in at.session_state


def test_forged_or_expired_token_shows_sign_in_not_data(seeded_file):
    at = AppTest.from_file(APP_FILE, default_timeout=30)
    at.session_state["entered"] = True
    at.session_state["portal"] = "CITIZEN"
    at.session_state["citizen_token"] = "forged"
    at.run()
    assert [t.label for t in at.tabs] == ["Sign in", "Sign up"] and not menu_pages(at)


def test_cookie_token_restores_the_portal_after_a_refresh(seeded_file, monkeypatch):
    db = database.connect(seeded_file)
    try:
        token = auth.start_session(db, 101)
    finally:
        db.close()
    monkeypatch.setattr(session_cookie, "read_token", lambda: token)
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    assert not at.exception and not at.error
    assert at.title[0].value == "Welcome, Aaravi"
    assert menu_pages(at) == citizen_portal.NAV_ITEMS


def test_invalid_cookie_returns_to_the_landing_page(seeded_file, monkeypatch):
    monkeypatch.setattr(session_cookie, "read_token", lambda: "forged")
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    assert any((b.key or "").startswith("enter_") for b in at.button)
    assert not menu_pages(at)
