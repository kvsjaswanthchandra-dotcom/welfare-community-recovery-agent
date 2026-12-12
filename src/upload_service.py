"""Document uploads for application drafts: validation, safe storage, ownership.

Goes in:   a user_id, a draft_id, a document type and the uploaded bytes.
Comes out: a stored file and a row in uploaded_files, or a clear reason it was refused.

What is checked (basic structure only):
  * the extension is on the configured list, and the size is within the limit
  * the file's real content matches its extension (PDF, JPEG or PNG signature)
  * images open and are not corrupt (Pillow); PDFs parse, are not encrypted and have
    at least one page (pypdf)
This does NOT read the text, judge clarity, or verify that a document is genuine.
OCR and AI inspection are a later stage. Files are stored outside the source code, under
data/uploads/<citizen_id>/ with a random name. The citizen's file name is only a label.
"""

import hashlib
import io
import os
import re
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from src.citizen_service import AccessDenied
from src.schemes import load_scheme_config
from src.validation import PROJECT_ROOT

UPLOAD_ROOT = Path(os.environ.get("WELFARE_UPLOAD_DIR") or PROJECT_ROOT / "data" / "uploads")
MAX_PDF_PAGES = 30
MAX_IMAGE_PIXELS = 40_000_000
CITIZEN_ID = re.compile(r"CIT[0-9]{3,}")
SIGNATURES = {".pdf": (b"%PDF-",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",),
              ".png": (b"\x89PNG\r\n\x1a\n",)}
MIME = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


class InvalidUpload(ValueError):
    """The file was refused. The message is safe to show to the citizen."""


def _rules() -> dict:
    return load_scheme_config().common.upload_rules


def _upload_root() -> Path:
    return Path(UPLOAD_ROOT)


def check_file(filename: str, data: bytes) -> dict:
    """Validate a file. Returns {"extension", "mime", "pages" or None, "width", "height"}."""
    rules = _rules()
    extension = Path(filename or "").suffix.lower()
    if extension not in rules["accepted_extensions"]:
        allowed = ", ".join(rules["accepted_extensions"])
        raise InvalidUpload(f"This file type is not accepted. Please upload one of: {allowed}.")
    if not data:
        raise InvalidUpload("The file is empty.")
    limit = int(rules["max_size_mb"] * 1024 * 1024)
    if len(data) > limit:
        raise InvalidUpload(f"The file is larger than {rules['max_size_mb']} MB.")
    if not any(data.startswith(sig) for sig in SIGNATURES[extension]):
        raise InvalidUpload("The file's content does not match its type. It may be damaged "
                            "or renamed.")
    info = {"extension": extension, "mime": MIME[extension], "pages": None, "width": None,
            "height": None}
    if extension == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise InvalidUpload("The PDF is password-protected. Please upload an unprotected copy.")
            pages = len(reader.pages)
            if pages < 1:
                raise InvalidUpload("The PDF has no pages.")
            if pages > MAX_PDF_PAGES:
                raise InvalidUpload(f"The PDF has more than {MAX_PDF_PAGES} pages.")
            reader.pages[0]  # forces the first page to parse
            info["pages"] = pages
        except InvalidUpload:
            raise
        except (PyPdfError, ValueError, KeyError, OSError, RecursionError):
            raise InvalidUpload("The PDF could not be read. It may be damaged.")
    else:
        try:
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
                if width * height > MAX_IMAGE_PIXELS:
                    raise InvalidUpload("The image is too large to process.")
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                image.load()  # verify() alone does not decode every pixel
            info.update(width=width, height=height)
        except InvalidUpload:
            raise
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise InvalidUpload("The image could not be read. It may be damaged.")
    return info


# --- ownership ----------------------------------------------------------------------


def _citizen_id(db: sqlite3.Connection, user_id: int) -> str:
    row = db.execute("SELECT citizen_id FROM user_credentials WHERE user_id = ?",
                     (user_id,)).fetchone()
    if row is None or not row["citizen_id"] or not CITIZEN_ID.fullmatch(row["citizen_id"]):
        raise AccessDenied("This account cannot upload documents.")
    return row["citizen_id"]


def _own_open_draft(db: sqlite3.Connection, user_id: int, draft_id: str):
    row = db.execute("SELECT * FROM application_drafts WHERE draft_id = ? AND user_id = ?",
                     (draft_id, user_id)).fetchone()
    if row is None:
        raise AccessDenied("That draft is not one of yours.")
    if row["status"] != "OPEN":
        raise AccessDenied("Documents can only be changed while the application is a draft.")
    return row


def _safe_path(citizen_id: str, stored_name: str) -> Path:
    root = _upload_root().resolve()
    path = (root / citizen_id / stored_name).resolve()
    if root not in path.parents:  # never leave the uploads folder
        raise AccessDenied("Invalid file location.")
    return path


# --- store, replace, read -----------------------------------------------------------


def save_upload(db: sqlite3.Connection, user_id: int, draft_id: str, required_type: str,
                filename: str, data: bytes) -> dict:
    """Validate and store a file for one required document of a draft. Replaces any earlier
    file for that document (the earlier one is kept on disk and marked REPLACED)."""
    draft = _own_open_draft(db, user_id, draft_id)
    scheme = load_scheme_config().schemes.get(draft["scheme_id"])
    if scheme is None or required_type not in scheme.required_documents:
        raise InvalidUpload("That document is not required for this scheme.")
    info = check_file(filename, data)
    citizen_id = _citizen_id(db, user_id)
    stored_name = f"{secrets.token_hex(16)}{info['extension']}"
    path = _safe_path(citizen_id, stored_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    label = re.sub(r"[^A-Za-z0-9._ \-]", "_", Path(filename).name)[:80] or "document"
    now = datetime.now().isoformat(timespec="seconds")
    path.write_bytes(data)
    try:
        with db:
            db.execute("UPDATE uploaded_files SET status = 'REPLACED' WHERE draft_id = ? "
                       "AND required_type = ? AND status = 'UPLOADED'", (draft_id, required_type))
            file_id = db.execute(
                "INSERT INTO uploaded_files (owner_user_id, draft_id, required_type, original_name, "
                "stored_name, mime_type, size_bytes, sha256, status, uploaded_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'UPLOADED', ?)",
                (user_id, draft_id, required_type, label, stored_name, info["mime"], len(data),
                 hashlib.sha256(data).hexdigest(), now)).lastrowid
    except sqlite3.Error:
        path.unlink(missing_ok=True)  # no orphan file if the record could not be saved
        raise
    return {"file_id": file_id, **info, "name": label, "size_bytes": len(data)}


def remove_upload(db: sqlite3.Connection, user_id: int, draft_id: str, required_type: str) -> None:
    """Remove the current file of a draft document (the record is kept, marked REMOVED)."""
    _own_open_draft(db, user_id, draft_id)
    with db:
        db.execute("UPDATE uploaded_files SET status = 'REMOVED' WHERE draft_id = ? "
                   "AND required_type = ? AND status = 'UPLOADED' AND owner_user_id = ?",
                   (draft_id, required_type, user_id))


def current_files(db: sqlite3.Connection, user_id: int, draft_id: str) -> dict[str, dict]:
    """required_type -> the current uploaded file of this citizen's draft."""
    rows = db.execute("SELECT * FROM uploaded_files WHERE draft_id = ? AND owner_user_id = ? "
                      "AND status = 'UPLOADED'", (draft_id, user_id)).fetchall()
    return {r["required_type"]: {
        "file_id": r["file_id"], "name": r["original_name"], "mime": r["mime_type"],
        "size_bytes": r["size_bytes"], "uploaded_at": r["uploaded_at"], "status": r["status"]}
        for r in rows}


def application_files(db: sqlite3.Connection, user_id: int, application_id: str) -> list[dict]:
    """Files attached to one of this citizen's submitted applications."""
    rows = db.execute("SELECT * FROM uploaded_files WHERE application_id = ? AND owner_user_id = ? "
                      "AND status = 'UPLOADED' ORDER BY file_id", (application_id, user_id)).fetchall()
    return [{"file_id": r["file_id"], "required_type": r["required_type"], "name": r["original_name"],
             "mime": r["mime_type"], "size_bytes": r["size_bytes"],
             "uploaded_at": r["uploaded_at"]} for r in rows]


def read_file(db: sqlite3.Connection, user_id: int, file_id: int) -> tuple[bytes, dict]:
    """The bytes of a file, only if it belongs to this citizen. Anyone else gets AccessDenied."""
    row = db.execute("SELECT * FROM uploaded_files WHERE file_id = ? AND owner_user_id = ?",
                     (file_id, user_id)).fetchone()
    if row is None:
        raise AccessDenied("That file is not one of yours.")
    path = _safe_path(_citizen_id(db, user_id), row["stored_name"])
    if not path.is_file():
        raise AccessDenied("The stored file is missing.")
    return path.read_bytes(), {"name": row["original_name"], "mime": row["mime_type"],
                               "size_bytes": row["size_bytes"]}


def file_summary(data: bytes, info: dict) -> dict:
    """Small facts for the preview card: pages or pixel size."""
    try:
        return check_file(info["name"], data)
    except InvalidUpload:
        return {}


def read_file_for_staff(db: sqlite3.Connection, staff_user_id: int, file_id: int) -> tuple[bytes, dict]:
    """The bytes of a SUBMITTED file, for a case worker or supervisor only. Draft files stay private."""
    role = db.execute("SELECT role FROM users WHERE user_id = ?", (staff_user_id,)).fetchone()
    if role is None or role["role"] not in ("CASE_WORKER", "SUPERVISOR"):
        raise AccessDenied("Only case workers and supervisors can open submitted documents.")
    row = db.execute("SELECT * FROM uploaded_files WHERE file_id = ? AND application_id IS NOT NULL",
                     (file_id,)).fetchone()
    if row is None:
        raise AccessDenied("That file is not part of a submitted application.")
    path = _safe_path(_citizen_id(db, row["owner_user_id"]), row["stored_name"])
    if not path.is_file():
        raise AccessDenied("The stored file is missing.")
    return path.read_bytes(), {"name": row["original_name"], "mime": row["mime_type"],
                               "size_bytes": row["size_bytes"], "application_id": row["application_id"],
                               "required_type": row["required_type"], "document_id": row["document_id"]}
