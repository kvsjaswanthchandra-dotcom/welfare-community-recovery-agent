"""Tests for the scheme catalogue (Milestone 2). All schemes are fictional demo content."""

import json
import sqlite3
from datetime import date

import pytest
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from tests.nav import go, main_buttons, menu_pages, open_app

from src import citizen_service as svc
from src import database, schemes
from src.dashboard_data import demo_date
from src.issue_service import detect
from src.seed import seed
from src.validation import PROJECT_ROOT, SCHEME_RULES_PATH, load_json

APP_FILE = str(PROJECT_ROOT / "app.py")
NEW_SCHEMES = {"DEMO-FARM": "Farmer Support Scheme",
               "DEMO-BIZ": "Small Business Support Scheme",
               "DEMO-LIVE": "Livelihood Assistance Scheme"}
DISCLAIMER = ("These schemes and eligibility criteria are fictional demonstration assumptions for an "
              "internship prototype. They are not official government schemes or rules.")


def raw_config() -> dict:
    return load_json(schemes.SCHEMES_PATH)


def write(tmp_path, content: dict):
    path = tmp_path / "schemes.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


# --- the configuration file ---------------------------------------------------------


def test_three_published_demo_schemes_and_ap_clss_is_hidden():
    published = dict(schemes.list_published_schemes())
    assert {k: v.name for k, v in published.items()} == NEW_SCHEMES
    assert schemes.LEGACY_SCHEME_ID not in published
    with pytest.raises(schemes.UnknownScheme):
        schemes.get_scheme(schemes.LEGACY_SCHEME_ID)
    with pytest.raises(schemes.UnknownScheme):
        schemes.get_scheme("NO-SUCH-SCHEME")


def test_configuration_is_approved_and_labelled_fictional():
    config = schemes.load_scheme_config()
    assert schemes.is_approved(config)
    schemes.require_approved(config)
    assert config.notice == DISCLAIMER and config.config_version == "1.3"
    assert config.common.state == "Telangana (demo)"
    for s in config.schemes.values():
        assert s.demo_assumptions and s.version == "1.3" and s.restrictions
        assert all(c.source in ("profile", "screening") for c in s.eligibility_criteria)


def test_a_proposal_that_is_not_approved_is_refused(tmp_path):
    content = raw_config()
    content["approval"]["status"] = "PROPOSED"
    config = schemes.load_scheme_config(write(tmp_path, content))
    assert not schemes.is_approved(config)
    with pytest.raises(schemes.SchemeNotApproved):
        schemes.require_approved(config)


@pytest.mark.parametrize("break_it", [
    lambda c: c["schemes"]["DEMO-FARM"]["eligibility_criteria"][1]["rule"].update(type="guess"),
    lambda c: c["schemes"]["DEMO-FARM"]["allowed_sectors"].append("ASTRONAUT"),
    lambda c: c["schemes"]["DEMO-BIZ"]["eligibility_criteria"][3]["rule"].update(value="six"),
    lambda c: c["schemes"]["DEMO-LIVE"].pop("name"),
    lambda c: c["schemes"]["DEMO-LIVE"].update(spelling_mistake=True),
    lambda c: c["schemes"]["DEMO-LIVE"].update(required_documents={}),
    lambda c: c["schemes"]["DEMO-BIZ"]["form_fields"].append(
        dict(c["schemes"]["DEMO-BIZ"]["form_fields"][0])),
    lambda c: c["schemes"].update({"AP-CLSS": c["schemes"]["DEMO-FARM"]}),
], ids=["unknown rule", "unknown sector", "text limit", "no name", "unknown key",
        "no documents", "duplicate field", "clashes with legacy"])
def test_a_broken_configuration_is_rejected(tmp_path, break_it):
    content = raw_config()
    break_it(content)
    with pytest.raises(ValidationError):
        schemes.load_scheme_config(write(tmp_path, content))


def test_criteria_values_are_in_configuration_not_code():
    """The sector rule of each scheme matches its allowed sectors."""
    for scheme_id, s in schemes.list_published_schemes():
        sector = next(c for c in s.eligibility_criteria if c.id == "sector")
        assert sector.rule.values == [x.value for x in s.allowed_sectors], scheme_id


# --- compatibility with AP-CLSS and the recovery engine -----------------------------


def test_ap_clss_rules_are_exactly_the_existing_file():
    assert schemes.get_scheme_rules("AP-CLSS") == load_json(SCHEME_RULES_PATH)
    assert schemes.scheme_name("AP-CLSS") == "AP-CLSS"


def test_rules_are_a_copy():
    schemes.get_scheme_rules("AP-CLSS")["stages"].clear()
    assert schemes.get_scheme_rules("AP-CLSS")["stages"]


def test_new_scheme_rules_have_the_shape_the_engine_reads():
    for scheme_id in NEW_SCHEMES:
        rules = schemes.get_scheme_rules(scheme_id)
        assert rules["scheme_id"] == scheme_id
        for stage in rules["stages"].values():
            assert set(stage) == {"max_days", "bank_details_required"}
            assert stage["bank_details_required"] is False
        assert "IDENTITY_PROOF" in rules["required_documents"]
        assert all("valid_for_days" in d for d in rules["required_documents"].values())


def test_detect_uses_the_application_scheme(tmp_path):
    """An application of a new scheme is checked against that scheme's documents."""
    db = database.connect(":memory:")
    database.create_tables(db)
    seed(db)
    db.execute("INSERT INTO applications (application_id, applicant_id, scheme_id, "
               "livelihood_sector, annual_household_income, application_date, "
               "application_status) VALUES ('TEST-FARM', 'CIT001', 'DEMO-FARM', "
               "'AGRICULTURE', 100000, '2026-12-01', 'SUBMITTED')")
    db.execute("INSERT INTO stage_events (application_id, event_type, stage, occurred_at) "
               "VALUES ('TEST-FARM', 'STAGE_ENTERED', 'SUBMITTED', '2026-12-01T10:00:00')")
    missing = {p["field"] for p in detect(db, "TEST-FARM", date(2026, 12, 8))
               if p["issue_code"] == "DOC_MISSING"}
    assert missing == {"IDENTITY_PROOF", "INCOME_CERTIFICATE", "LAND_RECORD"}
    db.close()


def test_existing_applications_give_the_same_issues_as_the_legacy_rules():
    """Every seeded AP-CLSS application, checked with the old single-file rules."""
    from src.document_checks import check_documents
    db = database.connect(":memory:")
    database.create_tables(db)
    seed(db)
    legacy = load_json(SCHEME_RULES_PATH)
    as_of = date.fromisoformat(demo_date())
    ids = [r[0] for r in db.execute("SELECT application_id FROM applications")]
    assert len(ids) == 75
    for app_id in ids:
        name = db.execute("SELECT p.name FROM applications a JOIN applicants p "
                          "USING (applicant_id) WHERE application_id = ?", (app_id,)).fetchone()[0]
        docs = db.execute("SELECT * FROM documents WHERE application_id = ?", (app_id,)).fetchall()
        expected = {(f.code, f.field) for f, _ in check_documents(name, docs, legacy, as_of)}
        found = {(p["issue_code"], p["field"]) for p in detect(db, app_id, as_of)
                 if p["issue_code"].startswith("DOC_")}
        assert found == expected, app_id
    db.close()


def test_the_real_database_is_not_changed_by_loading_schemes():
    path = database.DATABASE_PATH
    if not path.exists():
        pytest.skip("no local database")
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    # The original synthetic records stay on AP-CLSS. Applications a citizen submits later through the
    # portal (for example to DEMO-FARM) are new rows and are not part of this check.
    original = db.execute("SELECT DISTINCT scheme_id FROM applications WHERE application_id <= 'APP077'").fetchall()
    assert original == [("AP-CLSS",)]
    db.close()


# --- pages --------------------------------------------------------------------------


@pytest.fixture
def seeded_file(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    connection = database.connect(path)
    database.create_tables(connection)
    seed(connection)
    connection.close()
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    return path


def open_browse(seeded_file) -> AppTest:
    at = open_app(APP_FILE, "CITIZEN", 30)
    go(at, "Explore Schemes")
    return at


def test_explore_schemes_shows_three_cards_with_disclaimer(seeded_file):
    at = open_browse(seeded_file)
    assert not at.exception and not at.error
    cards = " ".join(m.value for m in at.markdown)
    for name in NEW_SCHEMES.values():
        assert name in cards
    assert "AP-CLSS" not in cards and DISCLAIMER not in cards  # the notice box was removed on request
    assert [b.key for b in at.button if b.key and b.key.startswith("view_")] == [f"view_{k}" for k in NEW_SCHEMES]
    assert [b.key for b in at.button if b.key and b.key.startswith("elig_")] == [f"elig_{k}" for k in NEW_SCHEMES]


def test_view_details_shows_configured_criteria_documents_and_disclaimer(seeded_file):
    at = open_browse(seeded_file)
    at.button(key="view_DEMO-FARM").click().run()
    assert not at.exception and not at.error
    assert at.title[0].value == "Farmer Support Scheme"
    text = " ".join(m.value for m in at.markdown)
    for c in schemes.get_scheme("DEMO-FARM").eligibility_criteria:
        assert c.summary in text
    for d in schemes.get_scheme("DEMO-FARM").required_documents.values():
        assert d.label in text
    assert DISCLAIMER not in text  # the notice box was removed on request
    at.button(key="detail_back").click().run()
    assert at.title[0].value == "Explore Schemes"


def test_between_rule_and_income_bands_are_configured():
    config = schemes.load_scheme_config()
    ages = {k: next(c.rule for c in s.eligibility_criteria if c.id == "age") for k, s in config.schemes.items()}
    assert {k: (r.type, r.min, r.max) for k, r in ages.items()} == {
        "DEMO-FARM": ("between", 18, 70), "DEMO-BIZ": ("between", 18, 65), "DEMO-LIVE": ("between", 18, 60)}
    assert [(b.code, b.min, b.max) for b in config.common.income_bands] == [
        ("B1", 0, 100000), ("B2", 100001, 200000), ("B3", 200001, 250000),
        ("B4", 250001, 300000), ("B5", 300001, 500000), ("B6", 500001, None)]


def test_a_between_rule_needs_both_limits(tmp_path):
    content = raw_config()
    content["schemes"]["DEMO-FARM"]["eligibility_criteria"][1]["rule"].pop("max")
    with pytest.raises(ValidationError):
        schemes.load_scheme_config(write(tmp_path, content))
