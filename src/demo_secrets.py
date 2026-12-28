"""Passwords of the fictional demo accounts (demo mode only). Never in code, docs, logs or the page.

Nobody needs to type these passwords: Quick Access (src/quick_access.py) looks the password up on
the server and passes it to the normal sign-in (auth.sign_in), so the role check, rate limit,
lockout and audit log all still apply.

Where a password comes from
  1. DEMO_CITIZEN_PASSWORD / DEMO_STAFF_PASSWORD, from an environment variable or Streamlit
     secrets, if set and strong enough (8+ characters, a letter and a number); otherwise
  2. derived (HMAC-SHA256) from a random key made once per installation and kept next to the
     demo database: <demo data folder>/.demo_account_key. That folder is git-ignored, the key is
     never printed, and a new installation gets new passwords.
Production mode never calls this module: no demo account exists there.
"""

import base64
import hashlib
import hmac
import os
import re
import secrets
from pathlib import Path

from src import database

CITIZEN, STAFF = "CITIZEN", "STAFF"
SETTING = {CITIZEN: "DEMO_CITIZEN_PASSWORD", STAFF: "DEMO_STAFF_PASSWORD"}
KEY_FILE = ".demo_account_key"


def _configured(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None:
        try:
            import streamlit as st
            value = st.secrets.get(name)
        except Exception:  # noqa: BLE001 - no secrets file, or not running under Streamlit
            value = None
    value = str(value).strip() if value is not None else ""
    return value or None


def strong_enough(password: str) -> bool:
    return (8 <= len(password) <= 128 and bool(re.search(r"[A-Za-z]", password))
            and bool(re.search(r"[0-9]", password)))


def key_path() -> Path:
    return Path(database.DATABASE_PATH).parent / KEY_FILE


def _key() -> bytes:
    """The installation's random key, created on first use (owner-only file permissions)."""
    path = key_path()
    try:
        return path.read_bytes()
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        key = secrets.token_bytes(32)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:  # another process made it first
            return path.read_bytes()
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(key)
        return key


def password(kind: str) -> str:
    """The password of the demo accounts of one kind (CITIZEN or STAFF)."""
    chosen = _configured(SETTING[kind])
    if chosen and strong_enough(chosen):
        return chosen
    digest = hmac.new(_key(), f"welfare-demo-{kind}".encode(), hashlib.sha256).digest()
    return "Dm" + base64.urlsafe_b64encode(digest).decode()[:26] + "7"  # a letter and a number, always


def for_role(role: str) -> str:
    return password(CITIZEN if role == "CITIZEN" else STAFF)
