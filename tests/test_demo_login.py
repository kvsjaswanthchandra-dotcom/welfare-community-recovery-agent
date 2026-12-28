"""Demo accounts per role, and the Quick Access cards that choose one without revealing its password."""

import pytest
from streamlit.testing.v1 import AppTest

from src import app_mode, auth, demo_login, quick_access
from src import demo_secrets
from src import database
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


def sign_in_page(role: str, production: bool = False, monkeypatch=None) -> AppTest:
    if production:
        monkeypatch.setenv("WELFARE_APP_MODE", "production")
    at = AppTest.from_file(APP_FILE, default_timeout=60)
    at.session_state["entered"], at.session_state["portal"] = True, role
    return at.run()


def signed_in(at) -> bool:
    return any((b.label or "").lower() == "sign out" for b in at.button)


def everything_shown(at) -> str:
    """Every text and field value on the page, to prove the password is never part of it."""
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [t.value for t in at.text_input]
    parts += [str(o) for s in at.selectbox for o in s.options] + [b.label or "" for b in at.button]
    parts += [x.value for x in at.info] + [x.value for x in at.error] + [str(b.help or "") for b in at.button]
    return " ".join(parts)


@pytest.mark.parametrize("role", demo_login.ROLE_ORDER)
def test_quick_access_card_fills_the_login_only_and_never_signs_in_by_itself(seeded_file, role):
    at = sign_in_page(role)
    assert not at.exception
    assert [b.key for b in at.button if (b.key or "").startswith("qa_use_")] == \
        [f"qa_use_{r}" for r in demo_login.ROLE_ORDER]
    login_key, password_key = FIELDS[role]
    at.button(key=f"qa_use_{role}").click().run()
    assert not at.exception and not signed_in(at)                     # choosing is not signing in
    chosen = demo_login.demo_accounts(database.connect(seeded_file), role)[0]["login"]
    assert at.text_input(key=login_key).value == chosen
    assert at.text_input(key=password_key).value == ""                # the password stays on the server
    assert demo_secrets.for_role(role) not in everything_shown(at)
    assert any("Sample account chosen" in m.value for m in at.markdown)
    next(b for b in at.button if b.label == "Sign in").click().run()  # the explicit action
    assert not at.exception and not at.error and signed_in(at)


def test_a_card_for_another_role_opens_that_sign_in_page_without_signing_in(seeded_file):
    at = sign_in_page("CITIZEN")
    at.button(key="qa_use_SUPERVISOR").click().run()
    assert not at.exception and not signed_in(at)
    assert [t.value for t in at.title] == ["Supervisor sign-in"]
    assert at.text_input(key="staff_login_SUPERVISOR").value == "supervisor1@welfare.demo"
    assert at.text_input(key="staff_password_SUPERVISOR").value == ""


def test_choosing_another_sample_citizen_fills_that_login(seeded_file):
    at = sign_in_page("CITIZEN")
    picker = at.selectbox(key="demo_pick_CITIZEN")
    picker.select_index(2).run()
    chosen = at.selectbox(key="demo_pick_CITIZEN").value
    assert chosen and at.text_input(key="si_login").value == chosen
    assert at.text_input(key="si_password").value == "" and not signed_in(at)
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert not at.error and signed_in(at)


def test_typed_credentials_still_work_on_every_sign_in_page(seeded_file):
    for role, login in (("CITIZEN", "9000000001"), ("CASE_WORKER", "caseworker1@welfare.demo")):
        at = sign_in_page(role)
        login_key, password_key = FIELDS[role]
        at.text_input(key=login_key).input(login)
        at.text_input(key=password_key).input(demo_secrets.for_role(role))
        next(b for b in at.button if b.label == "Sign in").click().run()
        assert not at.error and signed_in(at), role


def test_editing_the_login_after_choosing_does_not_borrow_the_sample_password(seeded_file):
    at = sign_in_page("CITIZEN")
    at.button(key="qa_use_CITIZEN").click().run()
    other = demo_login.demo_accounts(database.connect(seeded_file), "CITIZEN")[1]["login"]
    at.text_input(key="si_login").input(other)
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert at.error and at.error[0].value == auth.GENERIC_FAILURE and not signed_in(at)


def test_a_locked_sample_account_stays_locked_through_quick_access(seeded_file):
    connection = database.connect(seeded_file)
    connection.execute("UPDATE user_credentials SET locked_until = '2999-01-01T00:00:00' "
                       "WHERE login_id = 'caseworker1@welfare.demo'")
    connection.commit()
    at = sign_in_page("CASE_WORKER")
    at.button(key="qa_use_CASE_WORKER").click().run()
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert at.error and at.error[0].value == auth.GENERIC_FAILURE and not signed_in(at)


def test_a_sample_account_whose_password_was_changed_cannot_be_used(seeded_file):
    connection = database.connect(seeded_file)
    connection.execute("UPDATE user_credentials SET password_hash = ? WHERE login_id = 'supervisor1@welfare.demo'",
                       (auth.hash_password("Changed#Pass9"),))
    connection.commit()
    at = sign_in_page("SUPERVISOR")
    at.button(key="qa_use_SUPERVISOR").click().run()
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert at.error and at.error[0].value == auth.GENERIC_FAILURE and not signed_in(at)


@pytest.mark.parametrize("role", demo_login.ROLE_ORDER)
def test_production_has_no_quick_access_and_ignores_a_forged_choice(seeded_file, monkeypatch, role):
    at = sign_in_page(role, production=True, monkeypatch=monkeypatch)
    assert not at.exception
    assert not [b for b in at.button if (b.key or "").startswith(("qa_use_", "qa_clear_"))]
    assert not [s for s in at.selectbox if (s.key or "").startswith("demo_pick")]
    assert "Quick access" not in everything_shown(at)
    # Even if the browser session claimed a chosen sample account, no password is looked up.
    login = {"CITIZEN": "9000000001", "CASE_WORKER": "caseworker1@welfare.demo",
             "SUPERVISOR": "supervisor1@welfare.demo"}[role]
    at.session_state[quick_access.CHOSEN_KEY] = {role: login}
    at.text_input(key=FIELDS[role][0]).input(login)
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert at.error and at.error[0].value == auth.GENERIC_FAILURE and not signed_in(at)


def test_server_password_lookup_rules(db, monkeypatch):
    login = demo_login.demo_accounts(db, "CASE_WORKER")[0]["login"]
    monkeypatch.setattr(quick_access, "chosen", lambda role: login if role == "CASE_WORKER" else None)
    assert quick_access.password_for_sign_in(db, "CASE_WORKER", login, "typed") == "typed"
    assert quick_access.password_for_sign_in(db, "CASE_WORKER", login, "") == demo_secrets.password("STAFF")
    assert quick_access.password_for_sign_in(db, "CASE_WORKER", "someone@else", "") == ""
    assert quick_access.password_for_sign_in(db, "SUPERVISOR", login, "") == ""
    monkeypatch.setenv("WELFARE_APP_MODE", "production")
    assert not app_mode.is_demo()
    assert quick_access.password_for_sign_in(db, "CASE_WORKER", login, "") == ""


def test_masked_hides_the_middle_of_a_sample_mobile_number():
    assert quick_access.masked("9000000001") == "90••••••01"
    assert quick_access.masked("caseworker1@welfare.demo") == "caseworker1@welfare.demo"
