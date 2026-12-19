"""Staff account administration from the command line (needed in production mode).

In production mode no demo login is created, and staff cannot register themselves, so an
operator with access to the server creates staff logins here. Passwords are typed at a hidden
prompt, never passed on the command line (which would leave them in shell history).

  python -m src.accounts list
        Staff users, whether they have a login, and whether it is a demo or switched-off login.
  python -m src.accounts create-staff-login --user-id 3 --login maria@department.example
        Give an existing staff user (Case Worker or Supervisor) a login. Asks for the password twice.
  python -m src.accounts disable-demo-logins --yes
        Switch off every demo login (published password) and end its sessions. Backs up first.
        Use this before putting an existing demo database on a shared server.

Every change backs up the database first (data/backups/) and is written to audit_log.
Nothing is deleted: a switched-off login can be switched on again by an administrator.
"""

import argparse
import getpass
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from src import auth
from src.database import DATABASE_PATH, PROJECT_ROOT, connect

BACKUP_DIR = PROJECT_ROOT / "data" / "backups"
STAFF_ROLES = ("CASE_WORKER", "SUPERVISOR")
MIN_STAFF_PASSWORD = 12


class AccountError(ValueError):
    pass


def backup(path: Path, label: str) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"{path.stem}.pre-{label}-{datetime.now():%Y%m%d-%H%M%S}.db"
    source, destination = sqlite3.connect(path), sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def staff_password_problems(password: str) -> list[str]:
    problems = []
    if len(password or "") < MIN_STAFF_PASSWORD or len(password) > 128:
        problems.append(f"Staff passwords must be {MIN_STAFF_PASSWORD} to 128 characters.")
    if not (re.search(r"[A-Za-z]", password or "") and re.search(r"[0-9]", password or "")):
        problems.append("Use at least one letter and one number.")
    if password in (auth.DEMO_PASSWORD, auth.DEMO_STAFF_PASSWORD):
        problems.append("The published demo passwords cannot be used.")
    return problems


def list_staff(db: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in db.execute(
        "SELECT u.user_id, u.role, u.display_name, c.login_id, c.is_demo, c.is_active FROM users u "
        "LEFT JOIN user_credentials c USING (user_id) WHERE u.role IN ('CASE_WORKER', 'SUPERVISOR') "
        "ORDER BY u.role, u.user_id")]


def create_staff_login(db: sqlite3.Connection, user_id: int, login: str, password: str) -> None:
    role = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if role is None or role["role"] not in STAFF_ROLES:
        raise AccountError("That user is not a Case Worker or Supervisor.")
    parsed = auth.normalise_login(login)
    if parsed is None or parsed[1] != "EMAIL":
        raise AccountError("Staff logins must be an email address.")
    problems = staff_password_problems(password)
    if problems:
        raise AccountError(" ".join(problems))
    if db.execute("SELECT 1 FROM user_credentials WHERE user_id = ?", (user_id,)).fetchone():
        raise AccountError("That user already has a login. Nothing was changed.")
    if db.execute("SELECT 1 FROM user_credentials WHERE login_id = ?", (parsed[0],)).fetchone():
        raise AccountError("That login is already in use. Nothing was changed.")
    now = datetime.now().isoformat(timespec="seconds")
    with db:
        db.execute("INSERT INTO user_credentials (user_id, login_id, login_kind, password_hash, is_demo, created_at) "
                   "VALUES (?, ?, 'EMAIL', ?, 0, ?)", (user_id, parsed[0], auth.hash_password(password), now))
        db.execute("INSERT INTO audit_log (user_id, event_type, details, created_at) VALUES (?, 'STAFF_LOGIN_CREATED', ?, ?)",
                   (user_id, f"{role['role'].replace('_', ' ').title()} login created from the command line.", now))


def disable_demo_logins(db: sqlite3.Connection) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    with db:
        ids = [r[0] for r in db.execute("SELECT user_id FROM user_credentials WHERE is_demo = 1 AND is_active = 1")]
        for user_id in ids:
            db.execute("UPDATE user_credentials SET is_active = 0 WHERE user_id = ?", (user_id,))
            db.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (now, user_id))
            db.execute("INSERT INTO audit_log (user_id, event_type, details, created_at) VALUES "
                       "(?, 'ACCOUNT_SWITCHED_OFF', 'Demo login switched off from the command line.', ?)", (user_id, now))
    return len(ids)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    create = commands.add_parser("create-staff-login")
    create.add_argument("--user-id", type=int, required=True)
    create.add_argument("--login", required=True)
    disable = commands.add_parser("disable-demo-logins")
    disable.add_argument("--yes", action="store_true", help="confirm")
    options = parser.parse_args(argv)
    if not options.database.exists():
        print("The database file does not exist. Nothing was changed.")
        return 1
    db = connect(options.database)
    try:
        if options.command == "list":
            for row in list_staff(db):
                state = ("no login" if row["login_id"] is None else
                         ("demo " if row["is_demo"] else "") + ("active" if row["is_active"] else "switched off"))
                print(f"{row['user_id']:>4}  {row['role']:<12} {row['display_name']:<28} {row['login_id'] or '-':<34} {state}")
            return 0
        if options.command == "create-staff-login":
            password = getpass.getpass("New password: ")
            if password != getpass.getpass("Repeat password: "):
                print("The two passwords do not match. Nothing was changed.")
                return 1
            problems = staff_password_problems(password)
            if problems:
                print(" ".join(problems) + " Nothing was changed.")
                return 1
            print(f"Backup: {backup(options.database, 'create-staff-login')}")
            create_staff_login(db, options.user_id, options.login, password)
            print("Login created.")
            return 0
        if options.command == "disable-demo-logins":
            if not options.yes:
                print("Add --yes to confirm. Nothing was changed.")
                return 1
            print(f"Backup: {backup(options.database, 'disable-demo-logins')}")
            print(f"{disable_demo_logins(db)} demo login(s) switched off.")
            return 0
    except AccountError as problem:
        print(f"{problem}")
        return 1
    finally:
        db.close()
    return 1


if __name__ == "__main__":
    sys.exit(main())
