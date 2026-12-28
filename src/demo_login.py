"""Demo accounts for the sign-in pages (development only).

Lists the demo accounts and looks up their password ON THE SERVER (src/demo_secrets.py) for the Quick
Access cards (src/quick_access.py). The password is only returned if the account is flagged
is_demo AND still uses this installation's demo password, so a reset or a real account is never
revealed, and it is never put into a form field or sent to the browser. Synthetic data only.
Production mode (src/app_mode.py): no accounts are listed and no demo password is returned.
"""

import sqlite3

from src import app_mode, auth, demo_secrets

ROLE_ORDER = ("CITIZEN", "CASE_WORKER", "SUPERVISOR")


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
    """This installation's demo password, only if this demo account still uses it (demo mode only)."""
    if not app_mode.is_demo():
        return None
    row = db.execute(
        "SELECT c.password_hash FROM user_credentials c JOIN users u USING (user_id) "
        "WHERE c.login_id = ? AND c.is_demo = 1 AND c.is_active = 1 AND u.role = ?",
        (login, role)).fetchone()
    secret = demo_secrets.for_role(role) if role in ROLE_ORDER else None
    if row and secret and auth.verify_password(secret, row["password_hash"]):
        return secret
    return None
