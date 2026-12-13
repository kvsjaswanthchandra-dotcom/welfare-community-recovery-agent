"""Drafts, submission, the one-open rule, freezing, withdrawal and tracking."""

import json
import sqlite3

import pytest

from src import application_service as apps, auth, citizen_service, database, eligibility, migrations
from src import profile_service as ps, upload_service as up
from src.citizen_service import AccessDenied
from src.schemes import UnknownScheme
from src.seed import seed
from tests.portal_helpers import FARM_FORM, GOOD_PROFILE, new_citizen, png_bytes, ready_farm_draft


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


def fingerprint(db):
    return migrations.fingerprint(db, ["applicants", "documents", "stage_events", "issues"])


# --- drafts -------------------------------------------------------------------------


def test_draft_needs_a_complete_profile(db):
    account = auth.register_citizen(db, "Priya Test", "9222222222", "Sunrise2026", "Sunrise2026")
    with pytest.raises(eligibility.ProfileIncomplete):
        apps.start_draft(db, account["user_id"], "DEMO-FARM")


def test_legacy_and_unknown_schemes_cannot_be_applied_to(db):
    a = new_citizen(db)
    for scheme_id in ("AP-CLSS", "NOPE"):
        with pytest.raises(UnknownScheme):
            apps.start_draft(db, a["user_id"], scheme_id)


def test_draft_is_prefilled_from_profile_and_screening_answers(db):
    a = new_citizen(db)
    eligibility.run_check(db, a["user_id"], "DEMO-FARM", {"cultivates_land": "YES", "landholding_acres": "4"})
    draft = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    assert draft["draft_id"] == "DRF-0001" and draft["resumed"] is False
    assert draft["form"]["common"]["district"] == "Demo North" and draft["form"]["scheme"]["landholding_acres"] == "4"
    assert draft["form"]["common"]["annual_household_income"] == ""  # never invented


def test_starting_again_resumes_the_same_draft(db):
    a = new_citizen(db)
    first = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    again = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    assert again["draft_id"] == first["draft_id"] and again["resumed"] is True
    assert db.execute("SELECT COUNT(*) FROM application_drafts").fetchone()[0] == 1


def test_draft_saves_partial_input_resumes_and_drops_unknown_fields(db):
    a = new_citizen(db)
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    apps.save_draft(db, a["user_id"], d["draft_id"], {"common": {"annual_household_income": "90000", "evil": "x"},
                                                      "scheme": {"main_crop": "Millet", "nope": "1"}, "bogus": 1})
    again = apps.get_draft(db, a["user_id"], d["draft_id"])
    assert again["form"]["common"]["annual_household_income"] == "90000" and "evil" not in again["form"]["common"]
    assert again["form"]["scheme"]["main_crop"] == "Millet" and "nope" not in again["form"]["scheme"]
    assert [x["draft_id"] for x in apps.list_drafts(db, a["user_id"])] == [d["draft_id"]]


def test_draft_is_private(db):
    a = new_citizen(db)
    b = new_citizen(db, name="Second Person", login="9333333333", mobile="9333333333")
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    for call in (lambda: apps.get_draft(db, b["user_id"], d["draft_id"]),
                 lambda: apps.save_draft(db, b["user_id"], d["draft_id"], FARM_FORM),
                 lambda: apps.discard_draft(db, b["user_id"], d["draft_id"]),
                 lambda: apps.submit_draft(db, b["user_id"], d["draft_id"]),
                 lambda: apps.validate_draft(db, b["user_id"], d["draft_id"])):
        with pytest.raises(AccessDenied):
            call()


def test_discarded_draft_frees_the_scheme(db):
    a = new_citizen(db)
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    apps.discard_draft(db, a["user_id"], d["draft_id"])
    assert apps.start_draft(db, a["user_id"], "DEMO-FARM")["draft_id"] != d["draft_id"]


def test_profile_edit_does_not_change_a_draft_already_filled_in(db):
    a = new_citizen(db)
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    ps.save_profile(db, a["user_id"], {**GOOD_PROFILE, "district": "Demo East"})
    assert apps.get_draft(db, a["user_id"], d["draft_id"])["form"]["common"]["district"] == "Demo North"


# --- validation ---------------------------------------------------------------------


def test_validation_lists_required_fields_and_missing_documents(db):
    a = new_citizen(db)
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    result = apps.validate_draft(db, a["user_id"], d["draft_id"])
    text = " ".join(result["errors"])
    assert "Annual household income (INR) is required" in text and "Is the land owned or leased is required" in text
    assert set(result["missing_documents"]) == {"Identity / name proof", "Income proof", "Land ownership or cultivation evidence"}


def test_validation_rules_for_values_and_documents(db):
    a = new_citizen(db)
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    bad = json.loads(json.dumps(FARM_FORM))
    bad["common"].update(mobile="123", annual_household_income="abc", district="Atlantis")
    bad["scheme"].update(landholding_acres="5000", land_tenure="MAYBE")
    bad["documents"]["IDENTITY_PROOF"].update(name_on_document="", issue_date="2999-01-01")
    apps.save_draft(db, a["user_id"], d["draft_id"], bad)
    up.save_upload(db, a["user_id"], d["draft_id"], "IDENTITY_PROOF", "id.png", png_bytes())
    errors = " | ".join(apps.validate_draft(db, a["user_id"], d["draft_id"])["errors"])
    for fragment in ("10-digit", "must be a number", "valid option", "between 0 and 1000", "name printed", "issue date"):
        assert fragment in errors, fragment


def test_application_details_may_differ_from_profile_with_a_warning(db):
    a = new_citizen(db)
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    form = json.loads(json.dumps(FARM_FORM))
    form["common"]["annual_household_income"] = "450000"  # profile band B2 is up to 2,00,000
    apps.save_draft(db, a["user_id"], d["draft_id"], form)
    warnings = apps.validate_draft(db, a["user_id"], d["draft_id"])["warnings"]
    assert any("outside the income band" in w for w in warnings)
    assert ps.get_profile(db, a["user_id"])["income_band"] == "B2"  # profile untouched


# --- submission ---------------------------------------------------------------------


def test_cannot_submit_an_incomplete_draft(db):
    a = new_citizen(db)
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    with pytest.raises(apps.InvalidApplication):
        apps.submit_draft(db, a["user_id"], d["draft_id"])
    assert db.execute("SELECT COUNT(*) FROM applications WHERE scheme_id = 'DEMO-FARM'").fetchone()[0] == 0


def test_submission_saves_everything_in_one_go(db):
    a = new_citizen(db)
    eligibility.run_check(db, a["user_id"], "DEMO-FARM", {"cultivates_land": "YES", "landholding_acres": "3"})
    draft_id = ready_farm_draft(db, a["user_id"])
    app_id = apps.submit_draft(db, a["user_id"], draft_id)
    assert app_id == "APP076"
    row = db.execute("SELECT * FROM applications WHERE application_id = ?", (app_id,)).fetchone()
    assert (row["scheme_id"], row["application_status"], row["annual_household_income"]) == ("DEMO-FARM", "SUBMITTED", 150000.0)
    assert db.execute("SELECT applicant_id FROM users WHERE user_id = ?", (a["user_id"],)).fetchone()[0] == "CIT076"
    assert db.execute("SELECT stage FROM stage_events WHERE application_id = ?", (app_id,)).fetchone()[0] == "SUBMITTED"
    assert db.execute("SELECT COUNT(*) FROM documents WHERE application_id = ?", (app_id,)).fetchone()[0] == 3
    files = db.execute("SELECT application_id, document_id FROM uploaded_files WHERE status='UPLOADED'").fetchall()
    assert len(files) == 3 and all(f["application_id"] == app_id and f["document_id"] for f in files)
    assert db.execute("SELECT status, submitted_application_id FROM application_drafts").fetchone()[:] == ("SUBMITTED", app_id)
    events = [r[0] for r in db.execute("SELECT event_type FROM audit_log WHERE application_id = ? ORDER BY audit_id", (app_id,))]
    assert "CITIZEN_APPLICATION_SUBMITTED" in events
    # Files saved without the immediate scan are never silently accepted: they go to a case worker.
    assert "DOCUMENTS_PENDING_CASE_WORKER_REVIEW" in events
    details = apps.submitted_details(db, a["user_id"], app_id)
    assert details["eligibility_screening"]["outcome"] == eligibility.PRELIMINARY_SATISFIED
    assert details["scheme"]["version"] == "1.2" and "typed by the citizen" in details["note"]


def test_submitted_application_is_frozen_against_profile_changes_and_edits(db):
    a = new_citizen(db)
    app_id = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    before = apps.submitted_details(db, a["user_id"], app_id)
    ps.save_profile(db, a["user_id"], {**GOOD_PROFILE, "full_name": "Priya Changed", "district": "Demo East", "income_band": "B6"})
    assert apps.submitted_details(db, a["user_id"], app_id) == before
    assert db.execute("SELECT name FROM applicants WHERE applicant_id = 'CIT076'").fetchone()[0] == "Priya Test"
    with pytest.raises(sqlite3.IntegrityError, match="cannot be changed"):
        db.execute("UPDATE application_details SET snapshot_json = '{}' WHERE application_id = ?", (app_id,))
    with pytest.raises(AccessDenied):  # the draft is closed to edits
        apps.save_draft(db, a["user_id"], "DRF-0001", FARM_FORM)
    with pytest.raises(AccessDenied):
        up.remove_upload(db, a["user_id"], "DRF-0001", "IDENTITY_PROOF")


def test_submission_runs_the_recovery_checks_for_the_new_scheme(db):
    a = new_citizen(db)
    app_id = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    codes = {r[0] for r in db.execute("SELECT issue_code FROM issues WHERE application_id = ?", (app_id,))}
    assert not {"DOC_MISSING", "DOC_EXPIRED", "DOC_NAME_MISMATCH", "DOC_WRONG_TYPE"} & codes


def test_a_mismatched_document_name_is_flagged_by_the_existing_checks(db):
    a = new_citizen(db)
    d = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    form = json.loads(json.dumps(FARM_FORM))
    form["documents"]["IDENTITY_PROOF"]["name_on_document"] = "Someone Else"
    apps.save_draft(db, a["user_id"], d["draft_id"], form)
    for rtype in form["documents"]:
        up.save_upload(db, a["user_id"], d["draft_id"], rtype, "x.png", png_bytes())
    app_id = apps.submit_draft(db, a["user_id"], d["draft_id"])
    assert "DOC_NAME_MISMATCH" in {r[0] for r in db.execute("SELECT issue_code FROM issues WHERE application_id = ?", (app_id,))}


def test_document_without_a_printed_name_is_not_compared(db):
    a = new_citizen(db, livelihood_sector="SELF_EMPLOYED", income_band="B1")
    d = apps.start_draft(db, a["user_id"], "DEMO-LIVE")
    apps.save_draft(db, a["user_id"], d["draft_id"], {
        "common": {**FARM_FORM["common"], "livelihood_sector": "SELF_EMPLOYED", "annual_household_income": "90000"},
        "scheme": {"livelihood_activity": "Weaving", "years_in_activity": "3", "work_location": "HOME"},
        "documents": {"IDENTITY_PROOF": FARM_FORM["documents"]["IDENTITY_PROOF"],
                      "INCOME_CERTIFICATE": FARM_FORM["documents"]["INCOME_CERTIFICATE"],
                      "LIVELIHOOD_PROOF": {"name_on_document": "", "issue_date": "2026-03-01"}}})
    for rtype in ("IDENTITY_PROOF", "INCOME_CERTIFICATE", "LIVELIHOOD_PROOF"):
        up.save_upload(db, a["user_id"], d["draft_id"], rtype, "x.png", png_bytes())
    app_id = apps.submit_draft(db, a["user_id"], d["draft_id"])
    assert "DOC_NAME_MISMATCH" not in {r[0] for r in db.execute("SELECT issue_code FROM issues WHERE application_id = ?", (app_id,))}


def test_submission_does_not_touch_other_records(db):
    before = fingerprint(db)
    legacy_apps = db.execute("SELECT * FROM applications WHERE application_id <= 'APP075'").fetchall()
    a = new_citizen(db)
    apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    after = fingerprint(db)
    assert after["applicants"]["rows"] == before["applicants"]["rows"] + 1
    assert db.execute("SELECT * FROM applications WHERE application_id <= 'APP075'").fetchall() == legacy_apps


def test_legacy_citizen_can_apply_and_their_applicant_record_is_not_changed(db):
    legacy = tuple(db.execute("SELECT * FROM applicants WHERE applicant_id = 'CIT001'").fetchone())
    ps.save_profile(db, 101, {**GOOD_PROFILE, "full_name": "Aaravi Demoraju", "mobile": "9000000001"})
    app_id = apps.submit_draft(db, 101, ready_farm_draft(db, 101))
    assert db.execute("SELECT applicant_id FROM applications WHERE application_id = ?", (app_id,)).fetchone()[0] == "CIT001"
    assert tuple(db.execute("SELECT * FROM applicants WHERE applicant_id = 'CIT001'").fetchone()) == legacy
    assert db.execute("SELECT COUNT(*) FROM applications WHERE applicant_id = 'CIT001'").fetchone()[0] == 2


# --- one open application per scheme ---------------------------------------------------


def test_only_one_open_application_or_draft_per_scheme(db):
    a = new_citizen(db)
    app_id = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    with pytest.raises(apps.OpenApplicationExists) as problem:
        apps.start_draft(db, a["user_id"], "DEMO-FARM")
    assert problem.value.application_id == app_id
    ps.save_profile(db, a["user_id"], {**GOOD_PROFILE, "livelihood_sector": "SMALL_BUSINESS"})
    assert apps.start_draft(db, a["user_id"], "DEMO-BIZ")["draft_id"]  # another scheme is fine


def test_a_new_application_is_possible_after_withdrawal_or_closing(db):
    a = new_citizen(db)
    first = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    apps.withdraw_application(db, a["user_id"], first, "Changed my mind")
    second = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    assert second != first
    db.execute("UPDATE applications SET application_status = 'CLOSED' WHERE application_id = ?", (second,))
    assert apps.start_draft(db, a["user_id"], "DEMO-FARM")["resumed"] is False


def test_legacy_ap_clss_duplicates_are_untouched(db):
    assert db.execute("SELECT COUNT(*) FROM applications WHERE scheme_id = 'AP-CLSS'").fetchone()[0] == 75


# --- withdrawal ---------------------------------------------------------------------


def test_withdrawal_is_recorded_everywhere_and_is_only_for_the_owner(db):
    a = new_citizen(db)
    b = new_citizen(db, name="Second Person", login="9333333333", mobile="9333333333")
    app_id = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    with pytest.raises(AccessDenied):
        apps.withdraw_application(db, b["user_id"], app_id)
    apps.withdraw_application(db, a["user_id"], app_id, "No longer needed")
    assert db.execute("SELECT application_status FROM applications WHERE application_id = ?", (app_id,)).fetchone()[0] == "WITHDRAWN_BY_APPLICANT"
    event = db.execute("SELECT * FROM stage_events WHERE application_id = ? ORDER BY event_id DESC", (app_id,)).fetchone()
    assert (event["event_type"], event["reason_code"], event["owner"]) == ("STAGE_UPDATED", "APPLICANT_WITHDREW", "APPLICANT")
    audit = db.execute("SELECT details FROM audit_log WHERE application_id = ? AND event_type = 'CITIZEN_APPLICATION_WITHDRAWN'", (app_id,)).fetchone()
    assert "No longer needed" in audit[0]
    with pytest.raises(apps.InvalidApplication):
        apps.withdraw_application(db, a["user_id"], app_id)  # not twice


def test_a_finished_application_cannot_be_withdrawn(db):
    a = new_citizen(db)
    app_id = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    db.execute("INSERT INTO stage_events (application_id, event_type, stage, occurred_at) VALUES (?, 'STAGE_ENTERED', 'COMPLETED', '2026-12-09T10:00:00')", (app_id,))
    with pytest.raises(apps.InvalidApplication):
        apps.withdraw_application(db, a["user_id"], app_id)


def test_a_legacy_application_can_be_withdrawn_by_its_owner_only(db):
    with pytest.raises(AccessDenied):
        apps.withdraw_application(db, 101, "APP031")


# --- lists and tracking ----------------------------------------------------------------


def test_new_citizen_lists_are_empty_not_errors(db):
    a = new_citizen(db)
    assert apps.list_my_applications(db, a["user_id"]) == [] and apps.my_messages(db, a["user_id"]) == []
    assert apps.pending_actions(db, a["user_id"]) == []


def test_pending_actions_include_drafts_and_fixes(db):
    a = new_citizen(db)
    apps.start_draft(db, a["user_id"], "DEMO-FARM")
    assert [p["kind"] for p in apps.pending_actions(db, a["user_id"])] == ["draft"]
    assert any(p["kind"] == "fix" for p in apps.pending_actions(db, 101))  # APP001 has an open fix


def test_tracking_uses_real_events_and_marks_unreached_stages_honestly(db):
    a = new_citizen(db)
    app_id = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    t = apps.application_timeline(db, a["user_id"], app_id)
    assert t["scheme_name"] == "Demo Farmer Support Scheme" and t["can_withdraw"]
    real = [i for i in t["timeline"] if i["when"] != "Not reached yet"]
    assert [i["title"] for i in real] == ["Moved to Submitted"] and real[0]["state"] == "current"
    upcoming = [i["title"] for i in t["timeline"] if i["when"] == "Not reached yet"]
    assert upcoming == ["Doc Verification", "Dept Scrutiny", "Completed"]
    assert all("not promised" in i["detail"] for i in t["timeline"] if i["when"] == "Not reached yet")


def test_tracking_another_citizens_application_is_refused(db):
    a = new_citizen(db)
    app_id = apps.submit_draft(db, a["user_id"], ready_farm_draft(db, a["user_id"]))
    with pytest.raises(AccessDenied):
        apps.application_timeline(db, 101, app_id)
    with pytest.raises(AccessDenied):
        apps.application_timeline(db, a["user_id"], "APP031")


def test_legacy_application_tracking_still_works(db):
    t = apps.application_timeline(db, 101, "APP001")
    assert t["application_id"] == "APP001" and t["timeline"]
