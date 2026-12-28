"""The Stage 2 migrations must add tables and change nothing that already existed."""

import sqlite3

import pytest

from src import auth, database, migrate, migrations, seed as seed_module


@pytest.fixture
def old_style_db(tmp_path, monkeypatch):
    """A database as it was before Stage 2: nine tables, the full synthetic data, no new tables."""
    path = tmp_path / "old.db"
    monkeypatch.setattr(migrations, "apply_pending", lambda connection: [])
    monkeypatch.setattr(auth, "seed_demo_citizens", lambda connection: 0)
    monkeypatch.setattr(auth, "seed_demo_staff", lambda connection: 0)
    monkeypatch.setattr(auth, "ensure_demo_accounts", lambda connection: 0)
    connection = database.connect(path)
    database.create_tables(connection)
    seed_module.seed(connection)
    connection.close()
    monkeypatch.undo()
    return path


def test_old_style_fixture_really_has_only_nine_tables(old_style_db):
    names = {r[0] for r in sqlite3.connect(old_style_db).execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert names == set(migrations.ORIGINAL_TABLES)


def test_migration_preserves_every_original_row_and_definition(old_style_db):
    problems, before, after, applied = migrate.migrate_and_compare(old_style_db)
    assert problems == [] and applied == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert before == after
    assert before["applications"]["rows"] == 75 and before["documents"]["rows"] > 0


def test_migrating_twice_changes_nothing_more(old_style_db):
    migrate.migrate_and_compare(old_style_db)
    problems, _, _, applied = migrate.migrate_and_compare(old_style_db)
    assert problems == [] and applied == []


def test_dry_run_leaves_the_real_file_untouched(old_style_db):
    before = old_style_db.read_bytes()
    assert migrate.dry_run(old_style_db) is True
    assert old_style_db.read_bytes() == before


def test_backup_is_a_faithful_copy(old_style_db, tmp_path, monkeypatch):
    monkeypatch.setattr(migrate, "BACKUP_DIR", tmp_path / "backups")
    copy = migrate.backup(old_style_db)
    a, b = sqlite3.connect(old_style_db), sqlite3.connect(copy)
    assert migrations.fingerprint(a) == migrations.fingerprint(b)


def test_a_failing_migration_rolls_back_completely(old_style_db, monkeypatch):
    bad = (99, "bad", "CREATE TABLE half_done (a INTEGER); INSERT INTO table_that_does_not_exist VALUES (1);")
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, bad])
    connection = database.connect(old_style_db)
    with pytest.raises(sqlite3.Error):
        migrations.apply_pending(connection)
    tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "half_done" not in tables
    assert 99 not in migrations.applied_versions(connection)
    assert {1, 2, 3, 4} <= migrations.applied_versions(connection)  # earlier ones stayed applied


def test_comparison_detects_a_changed_row(old_style_db):
    connection = database.connect(old_style_db)
    before = migrations.fingerprint(connection)
    schema = migrations.schema_objects(connection)
    connection.execute("UPDATE applicants SET name = 'Changed' WHERE applicant_id = 'CIT001'")
    assert migrate.compare(before, migrations.fingerprint(connection), schema, schema)


def test_foreign_keys_hold_after_migration_and_seeding(old_style_db):
    connection = database.connect(old_style_db)
    migrations.apply_pending(connection)
    auth.seed_demo_citizens(connection)
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


# --- triggers and constraints -------------------------------------------------------


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed_module.seed(connection)
    yield connection
    connection.close()


def add_application(db, application_id, scheme="DEMO-FARM", status="SUBMITTED", applicant="CIT001"):
    db.execute("INSERT INTO applications (application_id, applicant_id, scheme_id, livelihood_sector, "
               "annual_household_income, application_date, application_status) "
               "VALUES (?, ?, ?, 'AGRICULTURE', 100000, '2026-12-08', ?)",
               (application_id, applicant, scheme, status))


def test_second_open_application_for_same_scheme_is_refused_until_the_first_is_closed(db):
    add_application(db, "APP900")
    with pytest.raises(sqlite3.IntegrityError, match="open application"):
        add_application(db, "APP901")
    add_application(db, "APP901", scheme="DEMO-BIZ")  # a different scheme is fine
    db.execute("UPDATE applications SET application_status = 'WITHDRAWN_BY_APPLICANT' WHERE application_id = 'APP900'")
    add_application(db, "APP902")  # allowed once the earlier one is closed or withdrawn


def test_legacy_ap_clss_duplicates_are_still_allowed(db):
    add_application(db, "APP903", scheme="AP-CLSS")
    add_application(db, "APP904", scheme="AP-CLSS")


def test_draft_is_editable_but_only_one_open_draft_per_scheme(db):
    insert = ("INSERT INTO application_drafts (draft_id, user_id, scheme_id, scheme_version, form_json, "
              "created_at, updated_at) VALUES (?, 101, ?, '1.2', '{}', 'now', 'now')")
    db.execute(insert, ("DRF-0001", "DEMO-FARM"))
    db.execute("UPDATE application_drafts SET form_json = '{\"a\": 1}' WHERE draft_id = 'DRF-0001'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(insert, ("DRF-0002", "DEMO-FARM"))
    db.execute(insert, ("DRF-0003", "DEMO-BIZ"))
    db.execute("UPDATE application_drafts SET status = 'DISCARDED' WHERE draft_id = 'DRF-0001'")
    db.execute(insert, ("DRF-0004", "DEMO-FARM"))


def test_new_draft_refused_while_an_application_is_open_for_that_scheme(db):
    add_application(db, "APP905")
    with pytest.raises(sqlite3.IntegrityError, match="open application"):
        db.execute("INSERT INTO application_drafts (draft_id, user_id, scheme_id, scheme_version, form_json, "
                   "created_at, updated_at) VALUES ('DRF-0009', 101, 'DEMO-FARM', '1.2', '{}', 'n', 'n')")


def test_submitted_application_details_cannot_be_changed_or_deleted(db):
    add_application(db, "APP906")
    db.execute("INSERT INTO application_details (application_id, user_id, scheme_id, scheme_version, "
               "snapshot_json, submitted_at) VALUES ('APP906', 101, 'DEMO-FARM', '1.2', '{}', 'now')")
    with pytest.raises(sqlite3.IntegrityError, match="cannot be changed"):
        db.execute("UPDATE application_details SET snapshot_json = '{\"x\":1}' WHERE application_id = 'APP906'")
    with pytest.raises(sqlite3.IntegrityError, match="cannot be deleted"):
        db.execute("DELETE FROM application_details WHERE application_id = 'APP906'")


def test_one_profile_per_account(db):
    insert = ("INSERT INTO citizen_profiles (user_id, full_name, created_at, updated_at) "
              "VALUES (101, 'A', 'n', 'n')")
    db.execute(insert)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(insert)


def test_seed_reset_refuses_when_citizens_have_registered(tmp_path, monkeypatch, capsys):
    path = tmp_path / "app.db"
    connection = database.connect(path)
    database.create_tables(connection)
    seed_module.seed(connection)
    auth.register_citizen(connection, "Priya Test", "priya@example.org", "Sunrise2026", "Sunrise2026")
    connection.close()
    monkeypatch.setattr("sys.argv", ["seed", "--reset", "--database", str(path)])
    with pytest.raises(SystemExit, match="Refusing to reset"):
        seed_module.main()
    assert path.exists() and not (tmp_path / "app.backup.db").exists()


def test_only_additive_changes_to_a_later_table_pass_the_comparison():
    old = "CREATE TABLE user_credentials (a INTEGER, b TEXT)"
    ok = "CREATE TABLE user_credentials (a INTEGER, b TEXT, c INTEGER NOT NULL DEFAULT 1)"
    bad = "CREATE TABLE user_credentials (a TEXT, b TEXT, c INTEGER)"
    assert migrate.compare({}, {}, {"user_credentials": old}, {"user_credentials": ok}) == []
    assert migrate.compare({}, {}, {"user_credentials": old}, {"user_credentials": bad})
    assert migrate.compare({}, {}, {"applicants": old}, {"applicants": ok})
