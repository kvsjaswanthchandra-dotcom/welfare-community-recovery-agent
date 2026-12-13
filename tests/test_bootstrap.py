"""A new server builds the demo database once; an existing database is never touched."""

from src import bootstrap, database, migrations


def test_missing_database_is_built_with_demo_logins(tmp_path, monkeypatch):
    path = tmp_path / "data" / "app.db"
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    assert bootstrap.ensure_database() is True
    db = database.connect(path)
    assert db.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 75
    assert db.execute("SELECT COUNT(*) FROM user_credentials WHERE is_demo = 1").fetchone()[0] == 8
    assert migrations.pending(db) == []
    assert [p.name for p in path.parent.iterdir()] == ["app.db"]  # no half-built file left behind


def test_existing_database_is_left_alone(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    path.write_bytes(b"keep me")
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    assert bootstrap.ensure_database() is False
    assert path.read_bytes() == b"keep me"
