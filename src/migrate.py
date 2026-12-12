"""Safe migration of data/app.db.

  python -m src.migrate --backup    copy the database to data/backups/ (never changes it)
  python -m src.migrate --dry-run   migrate a temporary COPY and compare it with the original
  python -m src.migrate --apply     dry run, then migrate the real database and compare

Nothing is ever reset, deleted or overwritten. If any comparison fails, the command stops
and says so. It does not retry or force anything.
"""

import argparse
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from src import migrations
from src.database import DATABASE_PATH, PROJECT_ROOT, connect

BACKUP_DIR = PROJECT_ROOT / "data" / "backups"


def backup(path: Path) -> Path:
    """Consistent copy using SQLite's own backup API (safe even if the file is open)."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"{path.stem}.pre-stage2-{datetime.now():%Y%m%d-%H%M%S}.db"
    source = sqlite3.connect(path)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def compare(before: dict, after: dict, schema_before: dict, schema_after: dict) -> list[str]:
    """Problems found. An empty list means every original row and definition is unchanged."""
    problems = []
    for table, was in before.items():
        now = after[table]
        if was["rows"] != now["rows"]:
            problems.append(f"{table}: rows {was['rows']} -> {now['rows']}")
        if was["sha256"] != now["sha256"]:
            problems.append(f"{table}: row contents changed")
    for name, sql in schema_before.items():
        now_sql = schema_after.get(name)
        if now_sql == sql:
            continue
        # A table added by a later migration may gain columns (migration 5 adds is_active). The old
        # definition must still be the start of the new one, so nothing was removed or retyped.
        if name in migrations.ADDITIVELY_EXTENDED and now_sql and now_sql.startswith(sql.rstrip()[:-1].rstrip()):
            continue
        problems.append(f"definition of {name} changed or missing")
    return problems


def migrate_and_compare(path: Path) -> tuple[list[str], dict, dict, list[int]]:
    """Migrate the file at `path` and compare before and after."""
    connection = connect(path)
    try:
        before = migrations.fingerprint(connection)
        schema_before = migrations.schema_objects(connection)
        applied = migrations.apply_pending(connection)
        after = migrations.fingerprint(connection)
        schema_after = migrations.schema_objects(connection)
        return compare(before, after, schema_before, schema_after), before, after, applied
    finally:
        connection.close()


def dry_run(path: Path) -> bool:
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "copy.db"
        source = sqlite3.connect(path)
        destination = sqlite3.connect(copy)
        source.backup(destination)
        destination.close()
        source.close()
        problems, before, after, applied = migrate_and_compare(copy)
    print(f"Dry run on a copy: migrations applied {applied or 'none (already up to date)'}")
    print_table(before, after)
    if problems:
        print("DRY RUN FAILED:\n  " + "\n  ".join(problems))
    else:
        print("Dry run passed: every original row and definition is identical.")
    return not problems


def print_table(before: dict, after: dict) -> None:
    print(f"  {'table':<16}{'rows before':>12}{'rows after':>12}  contents")
    for table in before:
        same = before[table]["sha256"] == after[table]["sha256"]
        print(f"  {table:<16}{before[table]['rows']:>12}{after[table]['rows']:>12}  "
              f"{'identical' if same else 'CHANGED'}")


def apply(path: Path) -> int:
    if not dry_run(path):
        print("Stopped. The real database was not touched.")
        return 1
    saved = backup(path)
    print(f"Backup written: {saved}")
    problems, before, after, applied = migrate_and_compare(path)
    print(f"Real database: migrations applied {applied or 'none (already up to date)'}")
    print_table(before, after)
    if problems:
        print("PRESERVATION CHECK FAILED:\n  " + "\n  ".join(problems))
        print(f"Nothing was forced. The pre-migration backup is {saved}.")
        return 2
    # Demo citizen accounts only write to the new credentials table.
    from src import auth
    connection = connect(path)
    try:
        created = auth.seed_demo_citizens(connection)
        staff_created = auth.seed_demo_staff(connection)
        after_seed = migrations.fingerprint(connection)
    finally:
        connection.close()
    if any(after_seed[t] != after[t] for t in after):
        print("PRESERVATION CHECK FAILED after seeding demo accounts.")
        return 2
    print(f"Demo citizen accounts created: {created}; demo staff accounts created: {staff_created} "
          "(original tables still identical)")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--backup", action="store_true")
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--apply", action="store_true")
    options = parser.parse_args()
    if not options.database.exists():
        sys.exit(f"{options.database} does not exist. Nothing to migrate.")
    if options.backup:
        print(f"Backup written: {backup(options.database)}")
    elif options.dry_run:
        sys.exit(0 if dry_run(options.database) else 1)
    else:
        sys.exit(apply(options.database))


if __name__ == "__main__":
    main()
