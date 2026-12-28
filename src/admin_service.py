"""Demo Admin backend: synthetic user management, scheme configuration view, AI and system status.

Role is checked in the database on every call. Staff accounts exist only because an admin
created them (there is no public staff registration). Scheme rules are shown read-only: the
approved criteria change only by an approved, versioned config edit, never from this screen.
All users here are synthetic. Passwords are stored only as salted scrypt hashes.
"""

import re
import sqlite3
from datetime import datetime

from src import ai_service, auth, demo_secrets, document_intelligence
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied
from src.schemes import SCHEMES_PATH, SchemeConfig, load_scheme_config
from src.validation import load_json

DEMO_ADMIN = "DEMO_ADMIN"
CREATABLE_ROLES = ("CASE_WORKER", "SUPERVISOR")
NAME = re.compile(r"[A-Za-z][A-Za-z .'\-]{1,79}")


def require_admin(db: sqlite3.Connection, user_id: int) -> None:
    row = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row is None or row["role"] != DEMO_ADMIN:
        raise AccessDenied("This is only for the administrator role.")


def require_monitor(db: sqlite3.Connection, user_id: int) -> None:
    """Read-only system status is for Supervisors (the Demo Admin role is retired from the app)."""
    row = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row is None or row["role"] not in ("SUPERVISOR", DEMO_ADMIN):
        raise AccessDenied("System status is only for Supervisors.")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _audit(db, admin_id, event, details) -> None:
    db.execute("INSERT INTO audit_log (user_id, event_type, details, created_at) VALUES (?, ?, ?, ?)",
               (admin_id, event, details, _now()))


def list_accounts(db: sqlite3.Connection, user_id: int) -> list[dict]:
    """Every user with their sign-in details. Never includes a password or hash."""
    require_admin(db, user_id)
    return [{"user_id": r["user_id"], "name": r["display_name"], "role": r["role"],
             "login": r["login_id"] or "no login", "active": bool(r["is_active"]) if r["login_id"] else None,
             "demo": bool(r["is_demo"]) if r["login_id"] else None, "last_sign_in": (r["last_login_at"] or "")[:16].replace("T", " ") or "never",
             "locked": bool(r["locked_until"] and r["locked_until"] > _now())}
            for r in db.execute("SELECT u.user_id, u.display_name, u.role, c.login_id, c.is_active, c.is_demo, "
                                "c.last_login_at, c.locked_until FROM users u LEFT JOIN user_credentials c USING (user_id) "
                                "ORDER BY u.role, u.user_id")]


def create_staff(db: sqlite3.Connection, admin_id: int, name: str, login: str, role: str, password: str) -> int:
    require_admin(db, admin_id)
    errors = []
    name = " ".join((name or "").split())
    if not NAME.fullmatch(name):
        errors.append("Enter a name (letters, spaces, . ' - only).")
    parsed = auth.normalise_login(login)
    if parsed is None or parsed[1] != "EMAIL":
        errors.append("The staff login must be an email address.")
    if role not in CREATABLE_ROLES:
        errors.append("Staff can be Case Workers or Supervisors.")
    if len(password or "") < 8 or not (re.search(r"[A-Za-z]", password or "") and re.search(r"\d", password or "")):
        errors.append("The password needs 8+ characters with a letter and a number.")
    if errors:
        raise InvalidInput(" ".join(errors))
    if db.execute("SELECT 1 FROM user_credentials WHERE login_id = ?", (parsed[0],)).fetchone():
        raise InvalidInput("That login is already in use.")
    now = _now()
    with db:
        new_id = db.execute("INSERT INTO users (display_name, role) VALUES (?, ?)", (name, role)).lastrowid
        db.execute("INSERT INTO user_credentials (user_id, login_id, login_kind, password_hash, is_demo, created_at) "
                   "VALUES (?, ?, 'EMAIL', ?, 1, ?)", (new_id, parsed[0], auth.hash_password(password), now))
        _audit(db, admin_id, "STAFF_CREATED", f"{role} account created for user {new_id}.")
    return new_id


def create_synthetic_citizen(db: sqlite3.Connection, admin_id: int, name: str, mobile: str) -> dict:
    """A synthetic citizen with this installation's demo password (src/demo_secrets.py). The citizen completes their own profile."""
    require_admin(db, admin_id)
    try:
        secret = demo_secrets.password("CITIZEN")
        result = auth.register_citizen(db, name, mobile, secret, secret)
    except auth.InvalidRegistration as problem:
        raise InvalidInput(" ".join(problem.errors))
    with db:
        db.execute("UPDATE user_credentials SET is_demo = 1 WHERE user_id = ?", (result["user_id"],))
        _audit(db, admin_id, "SYNTHETIC_CITIZEN_CREATED", f"Synthetic citizen {result['citizen_id']} created.")
    return result


def set_active(db: sqlite3.Connection, admin_id: int, user_id: int, active: bool) -> None:
    require_admin(db, admin_id)
    if user_id == admin_id:
        raise InvalidInput("You cannot switch off your own account.")
    if not db.execute("SELECT 1 FROM user_credentials WHERE user_id = ?", (user_id,)).fetchone():
        raise InvalidInput("That user has no login.")
    with db:
        db.execute("UPDATE user_credentials SET is_active = ? WHERE user_id = ?", (1 if active else 0, user_id))
        if not active:
            db.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (_now(), user_id))
        _audit(db, admin_id, "ACCOUNT_SWITCHED_" + ("ON" if active else "OFF"), f"User {user_id}.")


def reset_password(db: sqlite3.Connection, admin_id: int, user_id: int, new_password: str) -> None:
    require_admin(db, admin_id)
    if len(new_password or "") < 8 or not (re.search(r"[A-Za-z]", new_password) and re.search(r"\d", new_password)):
        raise InvalidInput("The password needs 8+ characters with a letter and a number.")
    if not db.execute("SELECT 1 FROM user_credentials WHERE user_id = ?", (user_id,)).fetchone():
        raise InvalidInput("That user has no login.")
    with db:
        db.execute("UPDATE user_credentials SET password_hash = ?, failed_attempts = 0, locked_until = NULL "
                   "WHERE user_id = ?", (auth.hash_password(new_password), user_id))
        db.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (_now(), user_id))
        _audit(db, admin_id, "PASSWORD_RESET", f"Password reset for user {user_id}. Sessions ended.")


def scheme_configuration(db: sqlite3.Connection, user_id: int) -> dict:
    """The approved scheme configuration, read-only, with a fresh validation result."""
    require_monitor(db, user_id)
    raw = load_json(SCHEMES_PATH)
    try:
        config = SchemeConfig.model_validate(raw)
        valid, problem = True, ""
    except Exception as error:  # noqa: BLE001
        config, valid, problem = None, False, str(error).splitlines()[0]
    out = {"file": "data/config/schemes.json", "valid": valid, "problem": problem,
           "version": raw.get("config_version"), "approval": raw.get("approval", {}), "schemes": []}
    if config:
        for sid, s in config.schemes.items():
            out["schemes"].append({"id": sid, "name": s.name, "version": s.version,
                                   "criteria": [{"id": c.id, "source": c.source, "summary": c.summary} for c in s.eligibility_criteria],
                                   "documents": [d.label for d in s.required_documents.values()],
                                   "restrictions": list(s.restrictions)})
        out["legacy"] = list(config.legacy_schemes)
        out["districts"] = list(config.common.district_choices)
        out["income_bands"] = [b.model_dump() for b in config.common.income_bands]
    return out


def ai_and_ocr_status(db: sqlite3.Connection, user_id: int) -> dict:
    require_monitor(db, user_id)
    by_task = [dict(r) for r in db.execute(
        "SELECT purpose, status, COUNT(*) AS calls FROM ai_calls GROUP BY purpose, status ORDER BY purpose, status")]
    return {"connected": ai_service.is_connected(), "model": ai_service.get_model(),
            "provider": ai_service.PROVIDER_LABEL.get(ai_service.get_provider(), "None"),
            "key_source": "environment or Streamlit secrets (never shown)" if ai_service.is_connected() else "none configured",
            "ocr_available": document_intelligence.ocr_available(), "ocr_engine": document_intelligence.OCR_ENGINE_NAME,
            "calls_by_task": by_task,
            "uploads": db.execute("SELECT COUNT(*) FROM uploaded_files WHERE status = 'UPLOADED'").fetchone()[0],
            # Files checked by the current pipeline, plus any from the older analysis table.
            "analyses": db.execute("SELECT COUNT(*) FROM citizen_document_checks").fetchone()[0]
                        + db.execute("SELECT COUNT(*) FROM document_analyses").fetchone()[0]}
