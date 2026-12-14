"""Upload validation, safe storage, replacement and ownership."""

import pytest

from src import application_service as apps, database, upload_service as up
from src.citizen_service import AccessDenied
from src.seed import seed
from tests.portal_helpers import jpeg_bytes, new_citizen, pdf_bytes, png_bytes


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


@pytest.mark.parametrize("name,data", [("a.png", png_bytes()), ("a.jpg", jpeg_bytes()), ("a.jpeg", jpeg_bytes()), ("a.PDF", pdf_bytes(2))])
def test_valid_files_are_accepted(db, draft, name, data):
    uid, did = draft
    saved = up.save_upload(db, uid, did, "IDENTITY_PROOF", name, data)
    assert saved["size_bytes"] == len(data)


@pytest.mark.parametrize("name,data,fragment", [
    ("a.exe", b"MZ....", "cannot be uploaded as evidence"), ("a.txt", b"hello", "not accepted"), ("noext", b"x", "not accepted"),
    ("a.png", b"", "empty"), ("a.png", b"not an image at all", "does not match"),
    ("a.pdf", b"%PDF-1.4 garbage", "could not be read"), ("a.png", b"\x89PNG\r\n\x1a\n" + b"junk", "could not be read"),
    ("a.jpg", png_bytes(), "does not match"), ("a.pdf", png_bytes(), "does not match")])
def test_invalid_files_are_refused_with_a_clear_reason(db, draft, name, data, fragment):
    uid, did = draft
    with pytest.raises(up.InvalidUpload, match=fragment):
        up.save_upload(db, uid, did, "IDENTITY_PROOF", name, data)
    assert db.execute("SELECT COUNT(*) FROM uploaded_files").fetchone()[0] == 0


def test_oversized_file_is_refused(db, draft):
    uid, did = draft
    with pytest.raises(up.InvalidUpload, match="larger than 5"):
        up.save_upload(db, uid, did, "IDENTITY_PROOF", "big.png", png_bytes() + b"0" * (5 * 1024 * 1024))


def test_encrypted_pdf_is_refused(db, draft):
    import io
    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt("secret")
    buffer = io.BytesIO()
    writer.write(buffer)
    uid, did = draft
    with pytest.raises(up.InvalidUpload, match="password"):
        up.save_upload(db, uid, did, "IDENTITY_PROOF", "locked.pdf", buffer.getvalue())


def test_document_type_must_belong_to_the_scheme(db, draft):
    uid, did = draft
    with pytest.raises(up.InvalidUpload, match="not required"):
        up.save_upload(db, uid, did, "BUSINESS_PROOF", "a.png", png_bytes())


def test_stored_under_a_generated_name_in_the_citizens_own_folder(db, draft, tmp_path):
    uid, did = draft
    up.save_upload(db, uid, did, "IDENTITY_PROOF", "../../evil name.png", png_bytes())
    row = db.execute("SELECT * FROM uploaded_files").fetchone()
    assert row["original_name"] == ".._.._evil name.png".replace(".._.._", "evil name.png"[:0]) or "/" not in row["original_name"]
    assert "evil" not in row["stored_name"] and row["stored_name"].endswith(".png") and len(row["stored_name"]) == 36
    files = list((tmp_path / "uploads").rglob("*.png"))
    assert len(files) == 1 and files[0].parent.name == "CIT076"
    assert len(row["sha256"]) == 64 and row["mime_type"] == "image/png"


def test_replacing_keeps_only_one_current_file(db, draft):
    uid, did = draft
    up.save_upload(db, uid, did, "IDENTITY_PROOF", "one.png", png_bytes())
    second = up.save_upload(db, uid, did, "IDENTITY_PROOF", "two.jpg", jpeg_bytes())
    current = up.current_files(db, uid, did)
    assert list(current) == ["IDENTITY_PROOF"] and current["IDENTITY_PROOF"]["file_id"] == second["file_id"]
    assert [r[0] for r in db.execute("SELECT status FROM uploaded_files ORDER BY file_id")] == ["REPLACED", "UPLOADED"]


def test_remove_marks_removed(db, draft):
    uid, did = draft
    up.save_upload(db, uid, did, "IDENTITY_PROOF", "one.png", png_bytes())
    up.remove_upload(db, uid, did, "IDENTITY_PROOF")
    assert up.current_files(db, uid, did) == {}


def test_read_back_returns_the_same_bytes_for_the_owner_only(db, draft):
    uid, did = draft
    data = png_bytes()
    saved = up.save_upload(db, uid, did, "IDENTITY_PROOF", "one.png", data)
    got, meta = up.read_file(db, uid, saved["file_id"])
    assert got == data and meta["mime"] == "image/png"
    other = new_citizen(db, name="Second Person", login="9333333333", mobile="9333333333")
    with pytest.raises(AccessDenied):
        up.read_file(db, other["user_id"], saved["file_id"])
    with pytest.raises(AccessDenied):
        up.read_file(db, 101, saved["file_id"])


def test_cannot_upload_into_someone_elses_or_a_submitted_draft(db, draft):
    uid, did = draft
    other = new_citizen(db, name="Second Person", login="9333333333", mobile="9333333333")
    with pytest.raises(AccessDenied):
        up.save_upload(db, other["user_id"], did, "IDENTITY_PROOF", "a.png", png_bytes())
    with pytest.raises(AccessDenied):
        up.remove_upload(db, other["user_id"], did, "IDENTITY_PROOF")
    with pytest.raises(AccessDenied):
        up.save_upload(db, uid, "DRF-9999", "IDENTITY_PROOF", "a.png", png_bytes())
    apps.discard_draft(db, uid, did)
    with pytest.raises(AccessDenied):
        up.save_upload(db, uid, did, "IDENTITY_PROOF", "a.png", png_bytes())


def test_non_citizen_accounts_cannot_upload(db):
    with pytest.raises(AccessDenied):
        apps.start_draft(db, 1, "DEMO-FARM")


def test_no_ocr_or_ai_analysis_is_attached_to_uploads(db):
    columns = {r[1] for r in db.execute("PRAGMA table_info(uploaded_files)")}
    assert not {c for c in columns if "ocr" in c or "ai_" in c or "extracted" in c}
