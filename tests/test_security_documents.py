"""Security phase 1: document access is checked before any byte is read, reads are audited, files are private."""

import os
import stat
import sys

import pytest

from src import case_service as cases, citizen_documents as cd, database, document_intelligence as di
from src import document_verification as dv, upload_service as up
from src.citizen_service import AccessDenied
from src.seed import seed
from tests.portal_helpers import new_citizen, png_bytes, ready_farm_draft
from tests.security_helpers import audit_events, case_workers, submitted_application, supervisor


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture
def app(db):
    return submitted_application(db)


@pytest.fixture
def no_file_reads(monkeypatch):
    """Fails the test if a stored file is opened. Used to prove refusals happen BEFORE reading."""
    def forbidden(*args, **kwargs):
        raise AssertionError("the file was read before access was checked")
    monkeypatch.setattr(up, "_read_checked", forbidden)


def test_unassigned_case_worker_is_refused_before_the_file_is_read(db, app, no_file_reads):
    worker = case_workers(db)[0]
    for file_id in app["files"]:
        with pytest.raises(AccessDenied, match="Take this case"):
            up.read_file_for_staff(db, worker, file_id)
    assert len(audit_events(db, "ACCESS_DENIED", worker)) == len(app["files"])
    assert audit_events(db, "DOCUMENT_VIEWED", worker) == []


def test_other_case_workers_document_is_refused_before_the_file_is_read(db, app, monkeypatch):
    first, second = case_workers(db)[:2]
    cases.claim(db, first, app["application_id"])
    def forbidden(*args, **kwargs):
        raise AssertionError("read before check")
    monkeypatch.setattr(up, "_read_checked", forbidden)
    with pytest.raises(AccessDenied, match="not on one of your cases"):
        up.read_file_for_staff(db, second, app["files"][0])


def test_assigned_case_worker_and_supervisor_can_read_and_the_view_is_logged_once(db, app):
    worker = case_workers(db)[0]
    cases.claim(db, worker, app["application_id"])
    file_id = app["files"][0]
    data, meta = up.read_file_for_staff(db, worker, file_id)
    up.read_file_for_staff(db, worker, file_id)  # rerun of the same page
    assert data.startswith(b"%PDF") and meta["file_id"] == file_id
    assert len(audit_events(db, "DOCUMENT_VIEWED", worker)) == 1
    boss = supervisor(db)
    assert up.read_file_for_staff(db, boss, file_id)[0] == data
    assert len(audit_events(db, "DOCUMENT_VIEWED", boss)) == 1
    detail = audit_events(db, "DOCUMENT_VIEWED", worker)[0]
    stored = db.execute("SELECT stored_name FROM uploaded_files WHERE file_id = ?", (file_id,)).fetchone()[0]
    assert stored not in detail and "uploads" not in detail  # no storage path in the audit text


def test_download_is_logged_every_time_and_refused_when_not_assigned(db, app):
    worker = case_workers(db)[0]
    with pytest.raises(AccessDenied):
        up.record_download(db, worker, app["files"][0])
    cases.claim(db, worker, app["application_id"])
    up.record_download(db, worker, app["files"][0])
    up.record_download(db, worker, app["files"][0])
    assert len(audit_events(db, "DOCUMENT_DOWNLOADED", worker)) == 2


def test_citizen_cannot_read_another_citizens_file_or_use_staff_access(db, app, no_file_reads):
    other = new_citizen(db, name="Ravi Test", login="9222222222")["user_id"]
    with pytest.raises(AccessDenied, match="not one of yours"):
        up.read_file(db, other, app["files"][0])
    with pytest.raises(AccessDenied):
        up.read_file_for_staff(db, app["citizen"], app["files"][0])
    with pytest.raises(AccessDenied):
        cd.staff_check_for_file(db, app["citizen"], app["files"][0])
    assert audit_events(db, "ACCESS_DENIED", other)


def test_staff_cannot_read_a_citizens_unsubmitted_draft_file(db, no_file_reads):
    citizen = new_citizen(db)["user_id"]
    draft_id = ready_farm_draft(db, citizen)
    file_id = db.execute("SELECT file_id FROM uploaded_files WHERE draft_id = ? LIMIT 1", (draft_id,)).fetchone()[0]
    for user in (supervisor(db), case_workers(db)[0]):
        with pytest.raises(AccessDenied, match="not part of a submitted application"):
            up.read_file_for_staff(db, user, file_id)


def test_ocr_analysis_and_citizen_check_view_need_the_assignment_first(db, app, monkeypatch, no_file_reads):
    worker = case_workers(db)[0]
    monkeypatch.setattr(di, "run_ocr", lambda *a: pytest.fail("OCR ran before the access check"))
    with pytest.raises(AccessDenied):
        di.analyse_file(db, worker, app["files"][0], use_ai=False)
    with pytest.raises(AccessDenied):
        cd.staff_check_for_file(db, worker, app["files"][0])


def test_analysis_by_the_assigned_case_worker_is_logged(db, app, monkeypatch):
    worker = case_workers(db)[0]
    cases.claim(db, worker, app["application_id"])
    monkeypatch.setattr(di, "run_ocr", lambda data, ext: {"status": "DONE", "method": "IMAGE_OCR", "engine": "test",
                                                         "text": "Name: Priya Test", "confidence": 0.9, "note": ""})
    di.analyse_file(db, worker, app["files"][0], use_ai=False)
    assert audit_events(db, "DOCUMENT_READ_FOR_ANALYSIS", worker)


def test_document_review_queue_is_masked_and_detail_refused_until_taken(db, app, no_file_reads):
    worker = case_workers(db)[0]
    items = [i for i in dv.review_queue(db, worker, include_decided=True) if i["application_id"] == app["application_id"]]
    assert items and all(not i["assigned_to_me"] for i in items)
    for item in items:
        assert item["file_name"] == dv.MASKED and item["fields"] == {}
        assert all(r["message"] == "" for r in item["reasons"])
        assert "extracted_json" not in item and "original_name" not in item
        with pytest.raises(AccessDenied):
            dv.review_detail(db, worker, item["review_id"])


def test_document_review_detail_opens_after_taking_the_case(db, app):
    worker = case_workers(db)[0]
    cases.claim(db, worker, app["application_id"])
    item = next(i for i in dv.review_queue(db, worker, include_decided=True) if i["application_id"] == app["application_id"])
    assert item["file_name"] != dv.MASKED
    detail = dv.review_detail(db, worker, item["review_id"])
    assert detail["data"].startswith(b"%PDF") and detail["assigned_to_me"]


def test_changed_file_on_disk_is_refused_without_revealing_the_path(db, app):
    worker = case_workers(db)[0]
    cases.claim(db, worker, app["application_id"])
    row = db.execute("SELECT * FROM uploaded_files WHERE file_id = ?", (app["files"][0],)).fetchone()
    path = up._safe_path(up._citizen_id(db, row["owner_user_id"]), row["stored_name"])
    os.chmod(path, 0o600)
    path.write_bytes(path.read_bytes() + b"tampered")
    with pytest.raises(AccessDenied) as problem:
        up.read_file_for_staff(db, worker, row["file_id"])
    message = str(problem.value)
    assert "integrity" in message and row["stored_name"] not in message and str(up.UPLOAD_ROOT) not in message
    assert audit_events(db, "DOCUMENT_INTEGRITY_FAILED", worker)
    with pytest.raises(AccessDenied):
        up.read_file(db, app["citizen"], row["file_id"])  # the owner is protected too


@pytest.mark.parametrize("citizen_id, stored", [
    ("CIT076", "../../app.db"), ("CIT076", "a" * 32 + ".exe"), ("CIT076", "../" + "a" * 32 + ".pdf"),
    ("../CIT076", "a" * 32 + ".pdf"), ("CIT076", "A" * 32 + ".pdf"), ("CIT076", ""),
])
def test_safe_path_refuses_anything_but_a_generated_name(citizen_id, stored):
    with pytest.raises(AccessDenied, match="Invalid file location"):
        up._safe_path(citizen_id, stored)


@pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX file modes")
def test_new_uploads_are_private_to_the_app_user(db):
    citizen = new_citizen(db)["user_id"]
    draft_id = ready_farm_draft(db, citizen, upload=False)
    saved = up.save_upload(db, citizen, draft_id, "IDENTITY_PROOF", "id.png", png_bytes())
    row = db.execute("SELECT * FROM uploaded_files WHERE file_id = ?", (saved["file_id"],)).fetchone()
    path = up._safe_path(up._citizen_id(db, citizen), row["stored_name"])
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(up._upload_root().stat().st_mode) == 0o700


def test_existing_upload_limits_and_safety_checks_are_unchanged(db):
    rules = up._rules()
    assert rules["max_size_mb"] == 5
    with pytest.raises(up.InvalidUpload, match="larger than 5 MB"):
        up.check_file("big.pdf", b"%PDF-" + b"0" * (5 * 1024 * 1024))
    with pytest.raises(up.InvalidUpload, match="really a Windows program"):
        up.check_file("invoice.pdf", b"MZ" + b"\0" * 100)
    with pytest.raises(up.InvalidUpload):
        up.check_file("page.html", b"<html></html>")
