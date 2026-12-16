"""Demo account picker for the sign-in pages (development only).

Choosing a demo account fills the login and password boxes so a reviewer can sign in with
one click. The password is only filled if the account is flagged is_demo AND still uses the
published demo password, so a reset or a real account is never revealed. Synthetic data only.
Production mode (src/app_mode.py): no picker is drawn and no demo password is ever filled.
"""

import sqlite3

import streamlit as st

from src import app_mode, auth
from src import dashboard_data as data
from src.display_names import clean

ROLE_ORDER = ("CITIZEN", "CASE_WORKER", "SUPERVISOR")
DEMO_PASSWORD_FOR = {"CITIZEN": auth.DEMO_PASSWORD, "CASE_WORKER": auth.DEMO_STAFF_PASSWORD,
                     "SUPERVISOR": auth.DEMO_STAFF_PASSWORD}


def demo_accounts(db: sqlite3.Connection, role: str) -> list[dict]:
    """Active demo accounts of one role: {login, name}. No passwords here.

    Staff roles list one account each (the first), so the demo has exactly two staff logins:
    Case Worker and Supervisor (plus the separate Citizen picker). Other staff accounts still exist and can sign in.
    """
    if not app_mode.is_demo():
        return []
    rows = [{"login": r["login_id"], "name": r["display_name"]} for r in db.execute(
        "SELECT c.login_id, u.display_name FROM user_credentials c JOIN users u USING (user_id) "
        "WHERE c.is_demo = 1 AND c.is_active = 1 AND u.role = ? ORDER BY u.user_id", (role,))]
    return rows if role == "CITIZEN" else rows[:1]


def demo_password(db: sqlite3.Connection, role: str, login: str) -> str | None:
    """The published demo password, only if this demo account still uses it (demo mode only)."""
    if not app_mode.is_demo():
        return None
    row = db.execute(
        "SELECT c.password_hash FROM user_credentials c JOIN users u USING (user_id) "
        "WHERE c.login_id = ? AND c.is_demo = 1 AND c.is_active = 1 AND u.role = ?",
        (login, role)).fetchone()
    secret = DEMO_PASSWORD_FOR.get(role)
    if row and secret and auth.verify_password(secret, row["password_hash"]):
        return secret
    return None


def render_picker(db: sqlite3.Connection, role: str, login_key: str, password_key: str) -> None:
    """A select box above the sign-in form. Picking an account fills the form's two boxes."""
    accounts = demo_accounts(db, role)
    if not accounts:
        return
    names = {a["login"]: a["name"] for a in accounts}
    pick_key = f"demo_pick_{role}"

    def fill() -> None:
        login = st.session_state.get(pick_key)
        if login:
            st.session_state[login_key] = login
            with data.database_session() as callback_db:  # the page's own connection is closed by now
                st.session_state[password_key] = demo_password(callback_db, role, login) or ""

    st.selectbox("Test account (development only)", [None, *names], key=pick_key, on_change=fill,
                 format_func=lambda v: "Choose a test account to fill the form" if v is None
                 else (clean(names[v]) if "@" in str(v) else f"{clean(names[v])} · {v}"),
                 help="Fictional test accounts for reviewing the app. They share a published test "
                      "password and are not for real use.")
