"""Shared fixtures. Test files that define their own fixture of the same name keep it."""

import tempfile
from pathlib import Path

import pytest

from src import auth, database, demo_secrets

# The demo-account key of the whole test run lives in a temporary folder, never in data/. It is set
# here, at import, because some test modules read a demo password when they are imported.
_DEMO_KEY = Path(tempfile.mkdtemp(prefix="welfare-demo-key-")) / "demo_account_key"
demo_secrets.key_path = lambda: _DEMO_KEY
from src.seed import seed


@pytest.fixture
def seeded_file(tmp_path, monkeypatch):
    """A seeded temporary database that the app reads instead of data/app.db."""
    path = tmp_path / "app.db"
    connection = database.connect(path)
    database.create_tables(connection)
    seed(connection)
    connection.close()
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    return path


@pytest.fixture(autouse=True)
def demo_mode_and_fresh_rate_limits(monkeypatch):
    """The existing tests describe the demo build, so they run in demo mode (the app's default is
    production). Tests of production behaviour set WELFARE_APP_MODE themselves. The in-memory
    sign-in throttle starts empty for every test."""
    from src import rate_limit
    monkeypatch.setenv("WELFARE_APP_MODE", "demo")
    rate_limit.reset()
    yield
    rate_limit.reset()


@pytest.fixture(autouse=True)
def fast_password_hashing(monkeypatch):
    """Cheaper scrypt in tests only. Stored hashes record their own cost, so they verify."""
    monkeypatch.setattr(auth, "SCRYPT_N", 2 ** 10)


@pytest.fixture(autouse=True)
def isolated_uploads(tmp_path, monkeypatch):
    """Uploaded files in tests go to a temporary folder, never to data/uploads."""
    from src import upload_service
    monkeypatch.setattr(upload_service, "UPLOAD_ROOT", tmp_path / "uploads")


@pytest.fixture(autouse=True)
def no_live_ai_settings(monkeypatch):
    """Tests never use a real AI key or provider choice from this computer's environment."""
    for name in ("AI_PROVIDER", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_MODEL",
                 "OLLAMA_HOST", "OLLAMA_MODEL"):
        monkeypatch.delenv(name, raising=False)
    # Nor the real .streamlit/secrets.toml: tests read settings from environment variables only.
    import os
    from src import ai_service
    monkeypatch.setattr(ai_service, "_secret", lambda name: os.environ.get(name) or None)
