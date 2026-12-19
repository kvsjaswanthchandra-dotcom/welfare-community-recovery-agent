"""First start on a new server: build the demo database if there is none.

A hosted copy (for example Streamlit Community Cloud) starts without data/app.db, because the
database is kept out of Git. On the first page load this builds it from the synthetic dataset in
data/synthetic, exactly like `python -m src.seed`. An existing database is never changed: if the
file is there, nothing happens. The file is built under a temporary name and then moved into
place, so a half-built database is never used.
In production mode (src/app_mode.py, the default) the sample records are loaded but NO demo login
with a published password is created; staff logins are then made with `python -m src.accounts`.
"""

import os
from pathlib import Path

from src import database


def ensure_database() -> bool:
    """Create the demo database when it is missing. Returns True if it was created now."""
    path = Path(database.DATABASE_PATH)
    if path.exists():
        return False
    from src.seed import seed  # imported here: only needed on a brand-new server
    path.parent.mkdir(parents=True, exist_ok=True)
    building = path.with_name(f"{path.stem}.building-{os.getpid()}.db")
    connection = database.connect(building)
    try:
        database.create_tables(connection)
        seed(connection)
    finally:
        connection.close()
    if path.exists():  # another process finished first; keep theirs
        building.unlink(missing_ok=True)
        return False
    os.replace(building, path)
    return True
