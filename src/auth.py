"""Citizen accounts, passwords and server-side sessions.

Goes in:   an open connection and what the citizen typed.
Comes out: a user_id and a session token, or a clear error.

Security notes
  * Passwords are hashed with scrypt (standard library) and a random salt per password.
    The plaintext is never stored, logged or returned.
  * A wrong login and an unknown login give the same message, and take similar time.
  * Five wrong passwords lock that account for 15 minutes. A wrong password, an unknown login,
    a locked account and a throttled client all get the SAME message, so the message never
    reveals whether an account exists or is locked (security phase 1).
  * One client (IP address or browser session) is also limited: src/rate_limit.py.
  * In production mode (src/app_mode.py) accounts flagged is_demo cannot sign in and their
    sessions are not accepted, and no demo login is created.
  * Failed sign-ins, lockouts, throttling and sign-outs are written to audit_log. The login
    text a person typed is never written there.
  * A session token is random. Only its SHA-256 hash is stored, so a copy of the
    database cannot be used to sign in. Tokens expire, and sign-out revokes them.
  * Pages never trust a user_id from the screen. They get it from session_user_id().
Session times use the real clock. Business records elsewhere use the demo date.
The browser also carries the random token in a cookie (src/session_cookie.py), so a
refresh restores the same server-side session. The role is still read from the
database, never from the cookie.

"""

import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import datetime, timedelta

from src import app_mode, audit, demo_secrets, rate_limit
from src.citizen_service import AccessDenied
from src.validation import MOBILE_PATTERN

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
MAX_FAILED, LOCK_MINUTES, SESSION_HOURS = 5, 15, 8
EMAIL_PATTERN = re.compile(r"[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)+")
NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z .'\-]{1,79}")

# Demo-account passwords are not in the code: src/demo_secrets.py supplies them (demo mode only).
GENERIC_FAILURE = ("The sign-in details are not correct, or sign-in is paused for a few minutes after "
                   "several attempts. Please check them and try again later.")


class InvalidRegistration(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


class AuthFailed(Exception):
    """Wrong credentials, or the account is temporarily locked."""


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


# --- passwords ----------------------------------------------------------------------


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R,
                            p=SCRYPT_P, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, expected = stored.split("$")
        if kind != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=int(n),
                                r=int(r), p=int(p), dklen=len(expected) // 2)
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = None


def _dummy_hash() -> str:
    """Checked when the login is unknown, so timing does not reveal which logins exist."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_hex(8))
    return _DUMMY_HASH


# --- validation ---------------------------------------------------------------------


def normalise_login(value: str) -> tuple[str, str] | None:
    """(login_id, 'EMAIL' | 'MOBILE') for a valid email or 10-digit mobile, else None."""
    text = (value or "").strip().lower().replace(" ", "")
    if MOBILE_PATTERN.fullmatch(text):
        return text, "MOBILE"
    if len(text) <= 120 and EMAIL_PATTERN.fullmatch(text):
        return text, "EMAIL"
    return None


def validate_registration(name: str, login: str, password: str, confirm: str) -> list[str]:
    errors = []
    if not NAME_PATTERN.fullmatch((name or "").strip()):
        errors.append("Enter your full name (letters, spaces, . ' - only, 2 to 80 characters).")
    if normalise_login(login) is None:
        errors.append("Enter a valid email address or a 10-digit mobile number.")
    if len(password or "") < 8 or len(password) > 128:
        errors.append("The password must be 8 to 128 characters.")
    elif not (re.search(r"[A-Za-z]", password) and re.search(r"[0-9]", password)):
        errors.append("The password must contain at least one letter and one number.")
    if password != confirm:
        errors.append("The two passwords do not match.")
    return errors


# --- accounts -----------------------------------------------------------------------


def _next_citizen_id(db: sqlite3.Connection) -> str:
    highest = 0
    for table, column in (("applicants", "applicant_id"), ("user_credentials", "citizen_id")):
        for (value,) in db.execute(f"SELECT {column} FROM {table} WHERE {column} GLOB 'CIT[0-9]*'"):
            highest = max(highest, int(value[3:]))
    return f"CIT{highest + 1:03d}"


def register_citizen(db: sqlite3.Connection, name: str, login: str, password: str,
                     confirm: str) -> dict:
    """Create the account. Returns {"user_id", "citizen_id"}. Raises InvalidRegistration."""
    errors = validate_registration(name, login, password, confirm)
    if errors:
        raise InvalidRegistration(errors)
    login_id, kind = normalise_login(login)
    if db.execute("SELECT 1 FROM user_credentials WHERE login_id = ?", (login_id,)).fetchone():
        raise InvalidRegistration(["An account with this mobile number or email already exists. "
                                   "Please sign in."])
    hashed = hash_password(password)
    stamp = _stamp(_now())
    for _ in range(3):  # a second sign-up at the same moment could pick the same citizen ID
        try:
            with db:
                citizen_id = _next_citizen_id(db)
                user_id = db.execute(
                    "INSERT INTO users (display_name, role) VALUES (?, 'CITIZEN')",
                    (" ".join(name.split()),)).lastrowid
                db.execute(
                    "INSERT INTO user_credentials (user_id, citizen_id, login_id, login_kind, "
                    "password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, citizen_id, login_id, kind, hashed, stamp))
                db.execute(
                    "INSERT INTO audit_log (user_id, event_type, details, created_at) "
                    "VALUES (?, 'CITIZEN_REGISTERED', ?, ?)",
                    (user_id, f"Citizen account {citizen_id} created.", stamp))
            return {"user_id": user_id, "citizen_id": citizen_id}
        except sqlite3.IntegrityError as problem:
            if "login_id" in str(problem):
                raise InvalidRegistration(["An account with this mobile number or email "
                                           "already exists. Please sign in."])
    raise InvalidRegistration(["The account could not be created. Please try again."])


def _role_label(role: str) -> str:
    return role.replace("_", " ").title()


def sign_in(db: sqlite3.Connection, login: str, password: str, role: str = "CITIZEN",
            client: str | None = None) -> dict:
    """Check the credentials for an account of this role. Returns {"user_id", "token"}.

    Raises AuthFailed, always with GENERIC_FAILURE: a valid password for a different role, a
    switched-off or locked account, a demo account in production and a throttled client all
    look the same as a wrong password. `client` is a hashed client key (src/rate_limit.py).
    """
    parsed = normalise_login(login)
    row = None
    if parsed:
        row = db.execute(
            "SELECT c.*, u.role FROM user_credentials c JOIN users u USING (user_id) "
            "WHERE c.login_id = ?", (parsed[0],)).fetchone()
    now = _now()
    if rate_limit.is_blocked(client):
        verify_password(password or "", _dummy_hash())  # same work, so timing does not differ
        audit.record(db, None, audit.SIGN_IN_THROTTLED,
                     f"{_role_label(role)} sign-in refused: too many failed attempts from one client.", dedupe=True)
        raise AuthFailed(GENERIC_FAILURE)
    if row and row["locked_until"] and row["locked_until"] > _stamp(now):
        verify_password(password or "", _dummy_hash())
        rate_limit.record_failure(client)
        audit.record(db, row["user_id"], audit.SIGN_IN_FAILED, "Sign-in refused: the account is locked.",
                     dedupe=True)
        raise AuthFailed(GENERIC_FAILURE)
    good = verify_password(password or "", row["password_hash"] if row else _dummy_hash())
    demo_refused = bool(row) and bool(row["is_demo"]) and app_mode.is_production()
    if not row or not good or row["role"] != role or not row["is_active"] or demo_refused:
        rate_limit.record_failure(client)
        if row:
            attempts = row["failed_attempts"] + 1
            lock = _stamp(now + timedelta(minutes=LOCK_MINUTES)) if attempts >= MAX_FAILED else None
            reason = ("a demo account in production mode" if demo_refused and good else
                      "wrong role" if good and row["role"] != role else
                      "switched-off account" if good and not row["is_active"] else "wrong password")
            with db:
                db.execute("UPDATE user_credentials SET failed_attempts = ?, locked_until = ? "
                           "WHERE user_id = ?", (0 if lock else attempts, lock, row["user_id"]))
            audit.record(db, row["user_id"], audit.SIGN_IN_FAILED,
                         f"{_role_label(role)} sign-in failed: {reason}.")
            if lock:
                audit.record(db, row["user_id"], audit.ACCOUNT_LOCKED,
                             f"Locked for {LOCK_MINUTES} minutes after {MAX_FAILED} failed sign-ins.")
        else:
            audit.record(db, None, audit.SIGN_IN_FAILED,
                         f"{_role_label(role)} sign-in failed: unknown login.", dedupe=True)
        raise AuthFailed(GENERIC_FAILURE)
    with db:
        db.execute("UPDATE user_credentials SET failed_attempts = 0, locked_until = NULL, "
                   "last_login_at = ? WHERE user_id = ?", (_stamp(now), row["user_id"]))
        db.execute("INSERT INTO audit_log (user_id, event_type, details, created_at) "
                   "VALUES (?, ?, ?, ?)",
                   (row["user_id"], "CITIZEN_SIGNED_IN" if role == "CITIZEN" else "STAFF_SIGNED_IN",
                    f"{role.replace('_', ' ').title()} signed in.", _stamp(now)))
    return {"user_id": row["user_id"], "token": start_session(db, row["user_id"])}


# --- sessions -----------------------------------------------------------------------


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def start_session(db: sqlite3.Connection, user_id: int, hours: float = SESSION_HOURS,
                  now: datetime | None = None) -> str:
    now = now or _now()
    token = secrets.token_urlsafe(32)
    with db:
        db.execute("INSERT INTO user_sessions (session_hash, user_id, created_at, expires_at) "
                   "VALUES (?, ?, ?, ?)",
                   (_token_hash(token), user_id, _stamp(now), _stamp(now + timedelta(hours=hours))))
    return token


def session_user_id(db: sqlite3.Connection, token: str | None,
                    now: datetime | None = None, role: str = "CITIZEN") -> int | None:
    """The signed-in user's user_id for this role, or None if the token is missing, expired,
    revoked, or belongs to an account of another role or one that is switched off."""
    if not token:
        return None
    row = db.execute(
        "SELECT s.user_id FROM user_sessions s JOIN users u USING (user_id) "
        "JOIN user_credentials c USING (user_id) "
        "WHERE s.session_hash = ? AND s.revoked_at IS NULL AND s.expires_at > ? "
        "AND u.role = ? AND c.is_active = 1 AND (c.is_demo = 0 OR ?)",
        (_token_hash(token), _stamp(now or _now()), role, app_mode.is_demo())).fetchone()
    return row["user_id"] if row else None


def session_identity(db: sqlite3.Connection, token: str | None,
                     now: datetime | None = None) -> dict | None:
    """The signed-in user and their database role for a token, or None.

    Used to restore a cookie session before a portal has been chosen. The role
    comes from the users table, so a cookie can never grant another role.
    """
    if not token:
        return None
    row = db.execute(
        "SELECT s.user_id, u.role FROM user_sessions s JOIN users u USING (user_id) "
        "JOIN user_credentials c USING (user_id) "
        "WHERE s.session_hash = ? AND s.revoked_at IS NULL AND s.expires_at > ? "
        "AND c.is_active = 1 AND (c.is_demo = 0 OR ?)",
        (_token_hash(token), _stamp(now or _now()), app_mode.is_demo())).fetchone()
    return {"user_id": row["user_id"], "role": row["role"]} if row else None


def require_citizen(db: sqlite3.Connection, token: str | None) -> int:
    """Backend check for any citizen action. Raises AccessDenied without a valid session."""
    user_id = session_user_id(db, token)
    if user_id is None:
        raise AccessDenied("Please sign in to continue.")
    return user_id


def sign_out(db: sqlite3.Connection, token: str | None) -> None:
    if token:
        row = db.execute("SELECT user_id FROM user_sessions WHERE session_hash = ? AND revoked_at IS NULL",
                         (_token_hash(token),)).fetchone()
        with db:
            db.execute("UPDATE user_sessions SET revoked_at = ? WHERE session_hash = ? "
                       "AND revoked_at IS NULL", (_stamp(_now()), _token_hash(token)))
        if row:
            audit.record(db, row["user_id"], audit.SIGNED_OUT, "Signed out on this device.")


def sign_out_everywhere(db: sqlite3.Connection, token: str | None) -> int:
    """End every open session of the signed-in user (all browsers and devices). Returns how many.

    Needs a valid current session token, so nobody can sign another person out.
    """
    identity = session_identity(db, token)
    if identity is None:
        raise AccessDenied("Please sign in to continue.")
    with db:
        ended = db.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                           (_stamp(_now()), identity["user_id"])).rowcount
    audit.record(db, identity["user_id"], audit.SIGNED_OUT_EVERYWHERE,
                 f"Signed out of all devices ({ended} session(s) ended).")
    return ended


# --- demo accounts ------------------------------------------------------------------


class NotADemoDatabase(Exception):
    """Demo mode was asked to use a database that was not built in demo mode."""


def check_demo_database(db: sqlite3.Connection) -> None:
    """Demo mode: raise NotADemoDatabase unless the database is empty or was built in demo mode."""
    from src import database
    if app_mode.is_demo() and database.has_records(db) and not database.is_demo_database(db):
        raise NotADemoDatabase("Demo mode only uses the separate demo database. This database was not "
                               "built in demo mode, so it was not opened for the demo.")


def ensure_demo_accounts(db: sqlite3.Connection) -> int:
    """Demo mode only: make sure the fictional Citizen, Case Worker and Supervisor logins exist and
    use this installation's demo passwords. Safe to repeat. Returns how many logins were added.

    Refuses (NotADemoDatabase) a database that has records but was not built in demo mode, so demo
    mode can never add known logins to a production database. Production mode: does nothing.
    """
    from src import database
    if not app_mode.is_demo():
        return 0
    check_demo_database(db)
    database.mark_as_demo(db)
    added = seed_demo_citizens(db) + seed_demo_staff(db)
    _refresh_demo_passwords(db)
    return added


def _refresh_demo_passwords(db: sqlite3.Connection) -> None:
    """Demo logins whose stored hash no longer matches this installation's demo password (for example
    after the secret was changed) get the current one. Only rows flagged is_demo are touched."""
    rows = db.execute("SELECT c.user_id, c.password_hash, u.role FROM user_credentials c "
                      "JOIN users u USING (user_id) WHERE c.is_demo = 1").fetchall()
    changed = [(hash_password(demo_secrets.for_role(r["role"])), r["user_id"]) for r in rows
               if not verify_password(demo_secrets.for_role(r["role"]), r["password_hash"])]
    if changed:
        with db:
            db.executemany("UPDATE user_credentials SET password_hash = ? WHERE user_id = ? AND is_demo = 1", changed)


def seed_demo_citizens(db: sqlite3.Connection) -> int:
    """Give each existing demo citizen a login. Safe to repeat: it only adds missing ones.

    Login is the citizen's mobile number from their applicant record. Their user ID,
    citizen ID, applicant record and applications are not touched.
    Production mode: does nothing (no account with a published password is ever created).
    """
    if not app_mode.is_demo():
        return 0
    rows = db.execute(
        "SELECT u.user_id, u.applicant_id, a.mobile FROM users u "
        "JOIN applicants a USING (applicant_id) "
        "WHERE u.role = 'CITIZEN' AND u.user_id NOT IN (SELECT user_id FROM user_credentials) "
        "ORDER BY u.user_id").fetchall()
    stamp = _stamp(_now())
    added = 0
    with db:
        for row in rows:
            if db.execute("SELECT 1 FROM user_credentials WHERE login_id = ?",
                          (row["mobile"],)).fetchone():
                continue  # a real registration already uses this mobile. Never overwrite it.
            db.execute(
                "INSERT INTO user_credentials (user_id, citizen_id, login_id, login_kind, "
                "password_hash, is_demo, created_at) VALUES (?, ?, ?, 'MOBILE', ?, 1, ?)",
                (row["user_id"], row["applicant_id"], row["mobile"], hash_password(demo_secrets.password("CITIZEN")),
                 stamp))
            added += 1
    return added


# --- demo staff accounts (development only) ------------------------------------------

STAFF_ROLES = ("CASE_WORKER", "SUPERVISOR")  # Demo Admin is retired; existing admin rows are left untouched
STAFF_LOGIN_PREFIX = {"CASE_WORKER": "caseworker", "SUPERVISOR": "supervisor", "DEMO_ADMIN": "admin"}


def staff_login_for(role: str, position: int) -> str:
    return f"{STAFF_LOGIN_PREFIX[role]}{position}@welfare.demo"


def seed_demo_staff(db: sqlite3.Connection) -> int:
    """Give each existing staff user a login (caseworker1@welfare.demo ...). Only adds missing
    ones. Never changes an existing login or password. Staff cannot register themselves.
    Production mode: does nothing. Staff logins are then created with `python -m src.accounts`."""
    if not app_mode.is_demo():
        return 0
    stamp = _stamp(_now())
    added = 0
    with db:
        for role in STAFF_ROLES:
            users = db.execute("SELECT user_id FROM users WHERE role = ? ORDER BY user_id", (role,)).fetchall()
            for position, user in enumerate(users, start=1):
                if db.execute("SELECT 1 FROM user_credentials WHERE user_id = ?", (user["user_id"],)).fetchone():
                    continue
                login = staff_login_for(role, position)
                if db.execute("SELECT 1 FROM user_credentials WHERE login_id = ?", (login,)).fetchone():
                    continue
                db.execute("INSERT INTO user_credentials (user_id, login_id, login_kind, password_hash, "
                           "is_demo, created_at) VALUES (?, ?, 'EMAIL', ?, 1, ?)",
                           (user["user_id"], login, hash_password(demo_secrets.password("STAFF")), stamp))
                added += 1
    return added
