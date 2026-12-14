"""Unsafe uploads are refused with a clear reason, earlier uploads are kept, and the
My Applications dashboard shows each draft and application in the right state."""

import pytest

from src import application_service as apps, database, document_verification as dv
from src import upload_service as up
from src.demo_documents import text_pdf
from src.seed import seed
from src.validation import PROJECT_ROOT
from tests.nav import open_app
from tests.portal_helpers import new_citizen, png_bytes, ready_farm_draft

APP_FILE = str(PROJECT_ROOT / "app.py")


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture
def draft(db):
    a = new_citizen(db)
    return a["user_id"], apps.start_draft(db, a["user_id"], "DEMO-FARM")["draft_id"]


PLAIN_PDF = text_pdf(["LAND RECORD", "Name: Priya Test"])


@pytest.mark.parametrize("name,data,fragment", [
    ("notice.html", b"<html><body>hi</body></html>", "Web pages, scripts and programs"),
    ("run.js", b"alert(1)", "Web pages, scripts and programs"),
    ("image.svg", b"<svg onload=alert(1)/>", "Web pages, scripts and programs"),
    ("setup.exe", b"MZ" + b"\x00" * 64, "Web pages, scripts and programs"),
    ("letter.docx", b"PK\x03\x04" + b"\x00" * 64, "not accepted"),
    ("page.pdf", b"<!DOCTYPE html><html><script>x</script></html>", "really a web page or script"),
    ("photo.jpg", b"MZ" + b"\x00" * 64, "really a Windows program"),
    ("scan.pdf", b"PK\x03\x04" + b"\x00" * 64, "really a ZIP archive or Office document"),
    ("photo.png", png_bytes() + b"<script>alert(1)</script>", "web page or script code"),
    ("auto.pdf", PLAIN_PDF.replace(b"/Type /Catalog", b"/Type /Catalog /OpenAction << /S /JavaScript /JS (x) >>"),
     "contains JavaScript"),
    ("launch.pdf", PLAIN_PDF.replace(b"/Type /Catalog", b"/Type /Catalog /OpenAction << /S /Launch /F (cmd.exe) >>"),
     "contains a launch action"),
])
def test_unsafe_files_are_refused_and_nothing_is_stored(db, draft, name, data, fragment):
    uid, did = draft
    with pytest.raises(up.InvalidUpload, match=fragment):
        up.save_upload(db, uid, did, "LAND_RECORD", name, data)
    assert db.execute("SELECT COUNT(*) FROM uploaded_files").fetchone()[0] == 0


def test_a_plain_pdf_is_still_accepted(db, draft):
    uid, did = draft
    assert up.save_upload(db, uid, did, "LAND_RECORD", "land.pdf", PLAIN_PDF)["pages"] == 1


def test_upload_and_scan_reports_a_refused_file_without_storing_it(db, draft):
    uid, did = draft
    result = dv.upload_and_scan(db, uid, did, "LAND_RECORD", "page.html", b"<html></html>", use_ai=False)
    assert not result["saved"] and "Web pages" in result["problem"]
    assert up.current_files(db, uid, did) == {}


def test_replacing_keeps_the_earlier_file_in_the_history(db, draft):
    uid, did = draft
    first = up.save_upload(db, uid, did, "LAND_RECORD", "first.png", png_bytes())
    up.save_upload(db, uid, did, "LAND_RECORD", "second.png", png_bytes((50, 40)))
    earlier = up.earlier_files(db, uid, did, "LAND_RECORD")
    assert [f["file_id"] for f in earlier] == [first["file_id"]] and earlier[0]["status"] == "REPLACED"
    assert up.current_files(db, uid, did)["LAND_RECORD"]["name"] == "second.png"
    other = new_citizen(db, name="Other Person", login="9222222222")
    assert up.earlier_files(db, other["user_id"], did, "LAND_RECORD") == []  # only the owner sees them


# --- dashboard ------------------------------------------------------------------------------


def test_dashboard_shows_a_draft_with_progress_and_the_step_to_resume(db, draft):
    uid, did = draft
    rows = apps.application_overview(db, uid)
    assert [(r["kind"], r["id"], r["state"]) for r in rows] == [("draft", did, "DRAFT")]
    assert 0 < rows[0]["percent"] < 100 and rows[0]["resume_step"] in (1, 2, 3)
    # Starting the same scheme again returns the same draft: resuming never makes a second record.
    assert apps.start_draft(db, uid, "DEMO-FARM")["draft_id"] == did
    assert db.execute("SELECT COUNT(*) FROM application_drafts WHERE user_id = ?", (uid,)).fetchone()[0] == 1


def test_a_filled_draft_resumes_at_review(db):
    uid = new_citizen(db)["user_id"]
    did = ready_farm_draft(db, uid)
    row = apps.application_overview(db, uid)[0]
    assert row["percent"] == 100 and row["resume_step"] == 4


def test_submitted_application_states_on_the_dashboard(db):
    uid = new_citizen(db)["user_id"]
    app_id = apps.submit_draft(db, uid, ready_farm_draft(db, uid))
    row = next(r for r in apps.application_overview(db, uid) if r["id"] == app_id)
    # ready_farm_draft uploads plain test images that were never scanned, so a person must review them.
    assert row["state"] == "PENDING_REVIEW" and row["pending_reviews"] > 0
    assert row["kind"] == "application" and 0 < row["percent"] <= 100
    db.execute("UPDATE document_reviews SET status = 'ACCEPTED' WHERE application_id = ?", (app_id,))
    row = next(r for r in apps.application_overview(db, uid) if r["id"] == app_id)
    assert row["state"] == "IN_PROGRESS"
    apps.withdraw_application(db, uid, app_id, "changed my mind")
    row = next(r for r in apps.application_overview(db, uid) if r["id"] == app_id)
    assert row["state"] == "WITHDRAWN"


def test_dashboard_only_lists_the_citizens_own_records(db, draft):
    uid, did = draft
    other = new_citizen(db, name="Other Person", login="9222222222")
    assert apps.application_overview(db, other["user_id"]) == []


# --- Display wording: stored sample values read without "Demo" ------------------------------


def test_display_names_change_wording_only():
    from src.display_names import clean, district
    assert clean("Demo South") == district("Demo South") == "South District"
    assert clean("1 over the 7-day demo limit.") == "1 over the 7-day limit."
    assert clean("Demo Supervisor") == "Supervisor One"
    assert clean("Submitted from draft DRF-0003 for DEMO-FARM.") == "Submitted from draft DRF-0003 for Farmer Support Scheme."
    assert clean("Aaravi Demoraju") == "Aaravi Demoraju"          # a name is not changed
    assert clean("caseworker1@welfare.demo") == "caseworker1@welfare.demo"  # a sign-in email is not changed


def test_explore_schemes_has_no_demo_wording_or_notice_box(seeded_file):
    from tests.nav import go
    at = open_app(APP_FILE, "CITIZEN", 60)
    go(at, "Explore Schemes")
    shown = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    import re
    assert not at.exception and not re.search(r"\bdemo\b", shown, re.IGNORECASE)  # a surname like Demoraju is fine
    assert 'class="notice"' not in shown and not at.warning
