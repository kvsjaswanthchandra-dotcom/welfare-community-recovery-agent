"""Run mode: DEMO (local development and reviews) or PRODUCTION (any shared or public server).

Setting   WELFARE_APP_MODE = "demo" | "production"
Source    an environment variable, else .streamlit/secrets.toml. The environment wins.
Default   PRODUCTION. A missing, empty or misspelt value also means PRODUCTION, so a server
          that nobody configured never offers the published demo passwords (fail closed).

What DEMO mode switches on (all of it is off in PRODUCTION)
  * demo logins with the published passwords are created when the database is built or seeded
  * the "Test account (development only)" picker that fills the sign-in form
  * sign-in with an account flagged is_demo (an existing demo login is refused in production,
    even if its row is still in the database, so moving a demo database to a server is safe)
  * the "fill with sample data" and sample-document helpers for citizens

For local development run, for example in PowerShell:
    $env:WELFARE_APP_MODE = "demo"; .\\venv\\Scripts\\python.exe -m streamlit run app.py
"""

import os

DEMO, PRODUCTION = "demo", "production"
SETTING = "WELFARE_APP_MODE"


def _secret(name: str) -> str | None:
    try:
        import streamlit as st
        value = st.secrets.get(name)
    except Exception:  # noqa: BLE001 - no secrets file, or not running under Streamlit
        return None
    return str(value) if value is not None else None


def mode() -> str:
    """DEMO only when explicitly set to "demo"; everything else is PRODUCTION."""
    value = os.environ.get(SETTING)
    if value is None:
        value = _secret(SETTING)
    return DEMO if (value or "").strip().lower() == DEMO else PRODUCTION


def is_demo() -> bool:
    return mode() == DEMO


def is_production() -> bool:
    return mode() == PRODUCTION
