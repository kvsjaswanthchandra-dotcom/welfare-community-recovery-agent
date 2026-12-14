"""Demo account picker on the sign-in pages: lists demo accounts per role and autofills the form."""

import pytest
from streamlit.testing.v1 import AppTest

from src import auth, demo_login
from src.validation import PROJECT_ROOT
from tests.test_staff_workflow import db  # noqa: F401  (in-memory seeded database fixture)

APP_FILE = str(PROJECT_ROOT / "app.py")
FIELDS = {"CITIZEN": ("si_login", "si_password"),
          "CASE_WORKER": ("staff_login_CASE_WORKER", "staff_password_CASE_WORKER"),
          "SUPERVISOR": ("staff_login_SUPERVISOR", "staff_password_SUPERVISOR")}


def test_every_role_has_demo_accounts_and_their_password_works(db):
    for role in demo_login.ROLE_ORDER:
        accounts = demo_login.demo_accounts(db, role)
        assert accounts, role
        for account in accounts:
            password = demo_login.demo_password(db, role, account["login"])
            assert password and auth.sign_in(db, account["login"], password, role=role)["token"]


def test_exactly_three_staff_demo_accounts_and_citizens_separate(db):
    staff = [a for role in ("CASE_WORKER", "SUPERVISOR") for a in demo_login.demo_accounts(db, role)]
    assert [a["login"] for a in staff] == ["caseworker1@welfare.demo", "supervisor1@welfare.demo"]
    assert "DEMO_ADMIN" not in demo_login.ROLE_ORDER and demo_login.demo_accounts(db, "DEMO_ADMIN") == []
    assert all("@" not in a["login"] for a in demo_login.demo_accounts(db, "CITIZEN"))


def test_password_is_never_offered_for_reset_real_or_wrong_role_accounts(db):
    login = demo_login.demo_accounts(db, "CASE_WORKER")[0]["login"]
    assert demo_login.demo_password(db, "SUPERVISOR", login) is None            # wrong role
    db.execute("UPDATE user_credentials SET is_demo = 0 WHERE login_id = ?", (login,))
    assert demo_login.demo_password(db, "CASE_WORKER", login) is None           # not a demo account
    assert login not in [a["login"] for a in demo_login.demo_accounts(db, "CASE_WORKER")]
    other = demo_login.demo_accounts(db, "SUPERVISOR")[0]["login"]
    auth_user = db.execute("SELECT user_id FROM user_credentials WHERE login_id = ?", (other,)).fetchone()[0]
    db.execute("UPDATE user_credentials SET password_hash = ? WHERE user_id = ?",
               (auth.hash_password("Changed#Pass9"), auth_user))
    assert demo_login.demo_password(db, "SUPERVISOR", other) is None            # password was changed


def test_registered_citizen_is_not_listed(db):
    from tests.portal_helpers import new_citizen
    new_citizen(db)
    assert "9111111111" not in [a["login"] for a in demo_login.demo_accounts(db, "CITIZEN")]


@pytest.mark.parametrize("role", demo_login.ROLE_ORDER)
def test_choosing_a_demo_account_fills_the_form_and_signs_in(seeded_file, role):
    at = AppTest.from_file(APP_FILE, default_timeout=60)
    at.session_state["entered"], at.session_state["portal"] = True, role
    at.run()
    assert not at.exception
    picker = next(s for s in at.selectbox if s.key == f"demo_pick_{role}")
    login_key, password_key = FIELDS[role]
    assert at.text_input(key=login_key).value == ""
    assert picker.options[1] != picker.options[0]  # staff options show the name only; citizens add the mobile number
    picker.select_index(1).run()
    assert not at.exception
    chosen = at.selectbox(key=f"demo_pick_{role}").value
    assert at.text_input(key=login_key).value == chosen
    assert at.text_input(key=password_key).value == demo_login.DEMO_PASSWORD_FOR[role]
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert not at.exception and not at.error
    assert any(b.label.lower() == "sign out" for b in at.button)
