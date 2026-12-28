"""Document uploads for application drafts: validation, safe storage, ownership.

Goes in:   a user_id, a draft_id, a document type and the uploaded bytes.
Comes out: a stored file and a row in uploaded_files, or a clear reason it was refused.

What is checked (basic structure only):
  * the extension is on the configured list, and the size is within the limit
  * the file's real content matches its extension (PDF, JPEG or PNG signature); web pages,
    scripts, programs and archives are named and refused even when renamed
  * no active content: PDFs with JavaScript, launch actions, embedded files, XFA forms or
    rich media are refused, and no file may carry HTML or script markup
  * images open and are not corrupt (Pillow); PDFs parse, are not encrypted and have
    at least one page (pypdf)
This does NOT read the text, judge clarity, or verify that a document is genuine.
Reading a file back (security phase 1): access is checked in src/authz.py BEFORE the file is
opened (a case worker only on applications assigned to them), the SHA-256 recorded at upload is
checked again, and staff reads are written to audit_log. Folders are created private (0700) and
files are written private (0600) where the operating system supports it. Messages never contain
a path or a stored file name.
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

from src import app_mode, audit, authz
from src.citizen_service import AccessDenied
from src.schemes import load_scheme_config
from src.validation import PROJECT_ROOT

# Demo mode keeps its uploads apart from production ones, next to the demo database.
UPLOAD_ROOT = Path(os.environ.get("WELFARE_UPLOAD_DIR")
                   or (PROJECT_ROOT / "data" / "demo" / "uploads" if app_mode.is_demo() else PROJECT_ROOT / "data" / "uploads"))
MAX_PDF_PAGES = 30
MAX_IMAGE_PIXELS = 40_000_000
CITIZEN_ID = re.compile(r"CIT[0-9]{3,}")
SIGNATURES = {".pdf": (b"%PDF-",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",),
              ".png": (b"\x89PNG\r\n\x1a\n",)}
MIME = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


# Never accepted as evidence, whatever the configuration says: they can run code in a browser or on a computer.
BLOCKED_EXTENSIONS = {".html", ".htm", ".xhtml", ".shtml", ".svg", ".js", ".mjs", ".vbs", ".ps1", ".bat", ".cmd",
                      ".sh", ".exe", ".dll", ".msi", ".scr", ".com", ".jar", ".apk", ".py", ".php", ".hta"}
# Content that reveals what a file really is, whatever its name says.
FOREIGN_CONTENT = [(b"MZ", "a Windows program"), (b"\x7fELF", "a program"), (b"PK\x03\x04", "a ZIP archive or Office document"),
                   (b"#!", "a script"), (b"<?php", "a script"), (b"\xd0\xcf\x11\xe0", "an old Office document"),
                   (b"Rar!", "an archive"), (b"7z\xbc\xaf", "an archive"), (b"GIF8", "a GIF image")]
MARKUP = (b"<script", b"<html", b"<!doctype html", b"<iframe", b"<svg", b"javascript:", b"<?php", b"onerror=", b"onload=")
PDF_ACTIVE = {b"/JavaScript": "JavaScript", b"/JS": "JavaScript", b"/Launch": "a launch action",
              b"/EmbeddedFile": "an embedded file", b"/XFA": "an XFA form", b"/RichMedia": "rich media",
              b"/SubmitForm": "a form that sends data", b"/ImportData": "a data import action"}


class InvalidUpload(ValueError):
    """The file was refused. The message is safe to show to the citizen."""


def _what_it_really_is(data: bytes) -> str | None:
    head = data[:512].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html", b"<script", b"<svg", b"<?xml")) or b"<html" in head:
        return "a web page or script"
    return next((label for sig, label in FOREIGN_CONTENT if data.startswith(sig)), None)


def _pdf_active_content(data: bytes, reader) -> str | None:
    """Name the first kind of active content in a PDF, or None. Checks the raw bytes (names written
    in the file) and the parsed document catalogue (which also covers compressed object streams)."""
    for name, label in PDF_ACTIVE.items():
        # a PDF name ends at a delimiter, so /JS does not match /JSON-like text inside other names
        start = data.find(name)
        while start != -1:
            after = data[start + len(name):start + len(name) + 1]
            if not after or after in b" /<>[]()\r\n\t%":
                return label
            start = data.find(name, start + 1)
    try:
        root = reader.trailer["/Root"]
        names = root.get("/Names") or {}
        if "/JavaScript" in names or "/EmbeddedFiles" in names:
            return "JavaScript" if "/JavaScript" in names else "an embedded file"
        if "/AcroForm" in root and "/XFA" in root["/AcroForm"]:
            return "an XFA form"
        open_action = root.get("/OpenAction")
        if open_action is not None and hasattr(open_action, "get") and open_action.get("/S") in ("/JavaScript", "/Launch"):
            return "an automatic action"
        if "/AA" in root:
            return "an automatic action"
        for page in reader.pages[:MAX_PDF_PAGES]:
            if "/AA" in page:
                return "an automatic action"
            for annot in page.get("/Annots") or []:
                action = annot.get_object().get("/A") or {}
                if hasattr(action, "get") and action.get("/S") in ("/JavaScript", "/Launch", "/SubmitForm", "/ImportData"):
                    return "an active link"
    except (KeyError, AttributeError, TypeError, ValueError, PyPdfError, RecursionError):
        return None
    return None


def _rules() -> dict:
    return load_scheme_config().common.upload_rules


def _upload_root() -> Path:
    return Path(UPLOAD_ROOT)


def check_file(filename: str, data: bytes) -> dict:
    """Validate a file. Returns {"extension", "mime", "pages" or None, "width", "height"}."""
    rules = _rules()
    extension = Path(filename or "").suffix.lower()
    if extension in BLOCKED_EXTENSIONS:
        raise InvalidUpload("Web pages, scripts and programs cannot be uploaded as evidence. Please upload a "
                            "PDF, JPG or PNG of the document.")
    if extension not in rules["accepted_extensions"]:
        allowed = ", ".join(rules["accepted_extensions"])
        raise InvalidUpload(f"This file type is not accepted. Please upload one of: {allowed}.")
    if not data:
        raise InvalidUpload("The file is empty.")
    limit = int(rules["max_size_mb"] * 1024 * 1024)
    if len(data) > limit:
        raise InvalidUpload(f"The file is larger than {rules['max_size_mb']} MB.")
    if not any(data.startswith(sig) for sig in SIGNATURES[extension]):
        really = _what_it_really_is(data)
        if really:
            raise InvalidUpload(f"This file is named {extension} but it is really {really}. Only real PDF, "
                                "JPG or PNG documents are accepted.")
        raise InvalidUpload("The file's content does not match its type. It may be damaged "
                            "or renamed.")
    lowered = data.lower()
    if any(marker in lowered for marker in MARKUP):
        raise InvalidUpload("The file contains web page or script code, so it was refused for safety. Please "
                            "upload a plain scan or photo of the document.")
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
            active = _pdf_active_content(data, reader)
            if active:
                raise InvalidUpload(f"The PDF contains {active}, so it was refused for safety. Please upload a "
                                    "plain scan, or print the document to a new PDF.")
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


STORED_NAME = re.compile(r"[0-9a-f]{32}\.(pdf|jpg|jpeg|png)")


def _safe_path(citizen_id: str, stored_name: str) -> Path:
    if not CITIZEN_ID.fullmatch(citizen_id or "") or not STORED_NAME.fullmatch(stored_name or ""):
        raise AccessDenied("Invalid file location.")
    root = _upload_root().resolve()
    path = (root / citizen_id / stored_name).resolve()
    if root not in path.parents:  # never leave the uploads folder
        raise AccessDenied("Invalid file location.")
    return path


def write_private(path: Path, data: bytes) -> None:
    """Write a new upload so only the app's own user can read it (where the OS supports modes)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for folder in (_upload_root(), path.parent):
        try:
            os.chmod(folder, 0o700)
        except OSError:
            pass  # e.g. Windows: permissions come from the folder's ACL instead
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)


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
    label = re.sub(r"[^A-Za-z0-9._ \-]", "_", Path(filename).name)[:80] or "document"
    now = datetime.now().isoformat(timespec="seconds")
    write_private(path, data)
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


def earlier_files(db: sqlite3.Connection, user_id: int, draft_id: str, required_type: str) -> list[dict]:
    """Files this citizen replaced or removed for one document of a draft. They are kept, never deleted."""
    rows = db.execute("SELECT * FROM uploaded_files WHERE draft_id = ? AND owner_user_id = ? AND required_type = ? "
                      "AND status IN ('REPLACED', 'REMOVED') ORDER BY uploaded_at DESC, file_id DESC",
                      (draft_id, user_id, required_type)).fetchall()
    return [{"file_id": r["file_id"], "name": r["original_name"], "uploaded_at": r["uploaded_at"],
             "status": r["status"]} for r in rows]


def application_files(db: sqlite3.Connection, user_id: int, application_id: str) -> list[dict]:
    """Files attached to one of this citizen's submitted applications."""
    rows = db.execute("SELECT * FROM uploaded_files WHERE application_id = ? AND owner_user_id = ? "
                      "AND status = 'UPLOADED' ORDER BY file_id", (application_id, user_id)).fetchall()
    return [{"file_id": r["file_id"], "required_type": r["required_type"], "name": r["original_name"],
             "mime": r["mime_type"], "size_bytes": r["size_bytes"],
             "uploaded_at": r["uploaded_at"]} for r in rows]


def _read_checked(db: sqlite3.Connection, user_id: int, row) -> bytes:
    """Read a stored file that authz has already allowed, and check it was not changed on disk."""
    path = _safe_path(_citizen_id(db, row["owner_user_id"]), row["stored_name"])
    if not path.is_file():
        raise AccessDenied("The stored file is missing.")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        audit.record(db, user_id, audit.DOCUMENT_INTEGRITY_FAILED,
                     f"File {row['file_id']} ({row['required_type']}) no longer matches its recorded checksum.",
                     row["application_id"], dedupe=True)
        raise AccessDenied("The stored file failed an integrity check and cannot be shown. "
                           "Please tell an administrator.")
    return data


def read_file(db: sqlite3.Connection, user_id: int, file_id: int) -> tuple[bytes, dict]:
    """The bytes of a file, only if it belongs to this citizen. Anyone else gets AccessDenied."""
    row = db.execute("SELECT * FROM uploaded_files WHERE file_id = ? AND owner_user_id = ?",
                     (file_id, user_id)).fetchone()
    if row is None:
        raise authz.deny(db, user_id, "That file is not one of yours.", f"file {file_id} (citizen read)")
    return _read_checked(db, user_id, row), {"name": row["original_name"], "mime": row["mime_type"],
                                             "size_bytes": row["size_bytes"]}


def file_summary(data: bytes, info: dict) -> dict:
    """Small facts for the preview card: pages or pixel size."""
    try:
        return check_file(info["name"], data)
    except InvalidUpload:
        return {}


def read_file_for_staff(db: sqlite3.Connection, staff_user_id: int, file_id: int,
                        purpose: str = "VIEW") -> tuple[bytes, dict]:
    """The bytes of a SUBMITTED file for staff. Draft files stay private.

    Checked before the file is opened: a supervisor may read any submitted file; a case worker only
    files of applications assigned to them (not unassigned ones, not another worker's). The read is
    written to audit_log with its purpose (VIEW, CHECK, ANALYSE; downloads via record_download).
    """
    if authz.role_of(db, staff_user_id) not in authz.STAFF:
        raise authz.deny(db, staff_user_id, "Only case workers and supervisors can open submitted documents.",
                         f"file {file_id} ({purpose.lower()})")
    row = authz.require_document(db, staff_user_id, file_id, purpose)
    data = _read_checked(db, staff_user_id, row)
    authz.record_document_access(db, staff_user_id, row, purpose)
    return data, {"name": row["original_name"], "mime": row["mime_type"],
                  "size_bytes": row["size_bytes"], "application_id": row["application_id"],
                  "required_type": row["required_type"], "document_id": row["document_id"],
                  "file_id": row["file_id"]}


def record_download(db: sqlite3.Connection, user_id: int, file_id: int) -> None:
    """Log that staff downloaded the original (called by the download button). Checks access again."""
    row = authz.require_document(db, user_id, file_id, "DOWNLOAD")
    authz.record_document_access(db, user_id, row, "DOWNLOAD")
