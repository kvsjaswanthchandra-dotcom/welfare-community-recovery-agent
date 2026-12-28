"""Document intelligence for submitted documents: OCR, Python comparison, AI reading.

Goes in:   a case worker's user_id and the ID of a file a citizen submitted.
Comes out: one saved analysis with structured findings, each labelled by where it came from:

  OCR      text read from the file by an OCR engine (or taken from a PDF's text layer).
           This is a machine reading with a confidence score. It can be wrong.
  PYTHON   deterministic comparisons of that text with the application record. Rules, not AI.
  AI       what Claude can see in the image or PDF. A suggestion, never treated as fact.
  (human)  a case worker confirms or dismisses each finding. Only a person's confirmation
           makes a finding count.

Never claimed here: that a document is genuine, that a signature is authentic, or that
anything proves identity. The AI reading is rejected if it says so.
OCR engine: RapidOCR (PP-OCR models on ONNX Runtime). If it is missing, OCR is reported as
UNAVAILABLE. Nothing is faked. A PDF with no text layer is rasterised with pypdfium2 and OCRed,
up to a safe page limit; the page count and any truncation are reported in the note.
"""

import io
import json
import re
import sqlite3
from datetime import date, datetime

from pypdf import PdfReader

from src import ai_service
from src.citizen_service import AccessDenied
from src.dashboard_data import demo_date
from src.document_checks import _plain
from src.schemes import get_scheme
from src.upload_service import read_file_for_staff

LOW_CONFIDENCE = 0.6
OCR_ENGINE_NAME = "RapidOCR (PP-OCR, ONNX Runtime)"
PDF_OCR_PAGE_LIMIT = 5
PDF_RENDER_SCALE = 2.0

# Words that suggest a document type. A demonstration assumption, not an official list.
TYPE_KEYWORDS = {
    "IDENTITY_PROOF": ["identity", "identification", "id card", "voter", "citizen"],
    "INCOME_CERTIFICATE": ["income"],
    "LAND_RECORD": ["land", "patta", "survey", "cultivation", "khata"],
    "BUSINESS_PROOF": ["business", "shop", "trade", "vending", "establishment"],
    "LIVELIHOOD_PROOF": ["livelihood", "artisan", "handicraft", "work certificate"],
}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
                                      "oct", "nov", "dec"], start=1)}
DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b"), "dmy"),
    (re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})\b"), "d_mon_y"),
]
NAME_LINE = re.compile(r"(?:^|\b)(?:name(?:\s+of\s+[a-z ]+?)?|holder|applicant)\s*[:\-]\s*(.+)$", re.I)

_engine = None


# --- OCR ------------------------------------------------------------------------------


def ocr_available() -> bool:
    try:
        import rapidocr  # noqa: F401
        return True
    except ImportError:
        return False


def _ocr_engine():
    global _engine
    if _engine is None:
        from rapidocr import RapidOCR
        _engine = RapidOCR()
    return _engine


def _ocr_scanned_pdf(data: bytes) -> dict:
    """Rasterise an image-only PDF and OCR a bounded number of pages."""
    if not ocr_available():
        return {"status": "UNAVAILABLE", "method": "IMAGE_OCR", "engine": None, "text": "",
                "confidence": None,
                "note": "The PDF has no text layer and no OCR engine is installed "
                        "(pip install rapidocr onnxruntime)."}
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return {"status": "NO_TEXT", "method": "PDF_TEXT_LAYER", "engine": "pypdf", "text": "",
                "confidence": None,
                "note": "The PDF has no text layer. pypdfium2 is not installed, so the scan was not OCRed."}

    document = None
    try:
        document = pdfium.PdfDocument(data)
        total = len(document)
        count = min(total, PDF_OCR_PAGE_LIMIT)
        lines: list[str] = []
        scores: list[float] = []
        for index in range(count):
            page = document[index]
            bitmap = None
            try:
                bitmap = page.render(scale=PDF_RENDER_SCALE)
                image = bitmap.to_pil()
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
            finally:
                if bitmap is not None:
                    bitmap.close()
                page.close()
            result = _ocr_engine()(buffer.getvalue())
            page_lines = list(result.txts or []) if result is not None and result.txts is not None else []
            if page_lines:
                lines.extend(page_lines)
                scores.extend(float(s) for s in (result.scores or []))
    except Exception as problem:  # noqa: BLE001 - report the failure, do not hide it
        return {"status": "FAILED", "method": "IMAGE_OCR", "engine": OCR_ENGINE_NAME, "text": "",
                "confidence": None, "note": f"The scanned PDF could not be OCRed ({type(problem).__name__})."}
    finally:
        if document is not None:
            document.close()

    truncated = count < total
    if not lines:
        note = f"No text layer and OCR read no text from {count} of {total} page(s)."
        if truncated:
            note += f" Only the first {count} pages were processed."
        return {"status": "NO_TEXT", "method": "IMAGE_OCR", "engine": OCR_ENGINE_NAME, "text": "",
                "confidence": None, "note": note}
    note = f"Text OCRed from {count} of {total} scanned page(s)."
    if truncated:
        note += f" Only the first {count} pages were processed."
    return {"status": "DONE", "method": "IMAGE_OCR", "engine": OCR_ENGINE_NAME,
            "text": "\n".join(lines), "confidence": round(sum(scores) / len(scores), 3) if scores else None,
            "note": note}


def run_ocr(data: bytes, extension: str) -> dict:
    """{"status", "method", "engine", "text", "confidence", "note"}. Never invents text."""
    if extension == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
        except Exception as problem:  # noqa: BLE001 - any parser failure is reported, not hidden
            return {"status": "FAILED", "method": "PDF_TEXT_LAYER", "engine": "pypdf", "text": "",
                    "confidence": None, "note": f"The PDF text could not be read ({type(problem).__name__})."}
        if text:
            return {"status": "DONE", "method": "PDF_TEXT_LAYER", "engine": "pypdf", "text": text,
                    "confidence": None, "note": "Text taken from the PDF's own text layer (no OCR needed)."}
        return _ocr_scanned_pdf(data)
    if not ocr_available():
        return {"status": "UNAVAILABLE", "method": "IMAGE_OCR", "engine": None, "text": "",
                "confidence": None, "note": "No OCR engine is installed (pip install rapidocr onnxruntime)."}
    try:
        result = _ocr_engine()(data)
    except Exception as problem:  # noqa: BLE001
        return {"status": "FAILED", "method": "IMAGE_OCR", "engine": OCR_ENGINE_NAME, "text": "",
                "confidence": None, "note": f"OCR failed ({type(problem).__name__})."}
    lines = list(result.txts or []) if result is not None and result.txts is not None else []
    scores = [float(s) for s in (result.scores or [])] if lines else []
    if not lines:
        return {"status": "NO_TEXT", "method": "IMAGE_OCR", "engine": OCR_ENGINE_NAME, "text": "",
                "confidence": None, "note": "No text could be read from the image."}
    return {"status": "DONE", "method": "IMAGE_OCR", "engine": OCR_ENGINE_NAME, "text": "\n".join(lines),
            "confidence": round(sum(scores) / len(scores), 3) if scores else None, "note": ""}


# --- reading fields out of the text (Python) ----------------------------------------------


def _to_date(match: re.Match, style: str) -> date | None:
    try:
        a, b, c = match.groups()
        if style == "ymd":
            return date(int(a), int(b), int(c))
        if style == "dmy":
            return date(int(c), int(b), int(a))
        return date(int(c), MONTHS[b.lower()[:3]], int(a))
    except (ValueError, KeyError):
        return None


def find_dates(text: str) -> list[tuple[date, int]]:
    """Every date written in the text, with its character position."""
    found = []
    for pattern, style in DATE_PATTERNS:
        for m in pattern.finditer(text):
            d = _to_date(m, style)
            if d:
                found.append((d, m.start()))
    return sorted(found, key=lambda item: item[1])


def extract_fields(text: str, required_type: str) -> dict:
    """What Python can read from the OCR text: a name, dates, and document type hints."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    name = next((m.group(1).strip() for l in lines if (m := NAME_LINE.search(l))), None)
    dates = find_dates(text)
    issue = None
    for d, position in dates:  # prefer the date that follows the word "issue"
        before = text[max(0, position - 40):position].lower()
        if "issue" in before:
            issue = d
            break
    if issue is None:  # otherwise the first date that is not a date of birth
        for d, position in dates:
            before = text[max(0, position - 30):position].lower()
            if not any(w in before for w in ("birth", "dob", "d.o.b", "born")):
                issue = d
                break
    lowered = text.lower()
    hits = {t: [k for k in words if k in lowered] for t, words in TYPE_KEYWORDS.items()}
    return {"name": name, "issue_date": issue.isoformat() if issue else None,
            "all_dates": [d.isoformat() for d, _ in dates],
            "type_keywords_found": {t: k for t, k in hits.items() if k},
            "matches_required_type": bool(hits.get(required_type))}


# --- comparing with the record (Python) -----------------------------------------------------


def _finding(source, code, severity, message, field=None, expected=None, observed=None) -> dict:
    return {"source": source, "code": code, "severity": severity, "message": message, "field": field,
            "expected": expected, "observed": observed}


def compare(ocr: dict, fields: dict, *, required_type: str, applicant_name: str,
            declared_name: str | None, declared_issue_date: str | None, name_must_match: bool,
            valid_for_days: int | None, as_of: date) -> list[dict]:
    """Deterministic comparisons. Source is PYTHON (rules) or OCR (reading quality)."""
    found: list[dict] = []
    if ocr["status"] == "UNAVAILABLE":
        return [_finding("OCR", "OCR_UNAVAILABLE", "WARNING", ocr["note"])]
    if ocr["status"] in ("NO_TEXT", "FAILED"):
        return [_finding("OCR", "OCR_NO_TEXT", "WARNING",
                         ocr["note"] + " Read the document yourself.")]
    if ocr["confidence"] is not None and ocr["confidence"] < LOW_CONFIDENCE:
        found.append(_finding("OCR", "OCR_LOW_CONFIDENCE", "WARNING",
                              f"The OCR is not confident ({ocr['confidence']:.0%}). The document may be "
                              "blurred or hard to read. Check it by eye.", observed=f"{ocr['confidence']:.2f}"))

    if name_must_match:
        read_name = fields["name"]
        if not read_name:
            found.append(_finding("PYTHON", "NAME_NOT_FOUND", "WARNING",
                                  "No name could be read from the text, so the name was not compared.",
                                  "name", applicant_name))
        else:
            if _plain(read_name) != _plain(applicant_name):
                found.append(_finding("PYTHON", "NAME_MISMATCH_RECORD", "PROBLEM",
                                      "The name read from the document differs from the applicant's name "
                                      "on the application.", "name", applicant_name, read_name))
            if declared_name and _plain(read_name) != _plain(declared_name):
                found.append(_finding("PYTHON", "NAME_MISMATCH_DECLARED", "WARNING",
                                      "The name read from the document differs from the name the citizen "
                                      "typed for this document.", "name", declared_name, read_name))

    read_date = fields["issue_date"]
    if not read_date:
        found.append(_finding("PYTHON", "DATE_NOT_FOUND", "WARNING",
                              "No date could be read from the text.", "issue_date", declared_issue_date))
    else:
        if declared_issue_date and read_date != declared_issue_date:
            found.append(_finding("PYTHON", "DATE_MISMATCH_DECLARED", "WARNING",
                                  "The date read from the document differs from the issue date the citizen "
                                  "typed.", "issue_date", declared_issue_date, read_date))
        issued = date.fromisoformat(read_date)
        if issued > as_of:
            found.append(_finding("PYTHON", "DATE_IN_FUTURE", "PROBLEM",
                                  "The date read from the document is after today's date.",
                                  "issue_date", f"on or before {as_of}", read_date))
        elif valid_for_days is not None and (as_of - issued).days > valid_for_days:
            found.append(_finding("PYTHON", "DOCUMENT_EXPIRED", "PROBLEM",
                                  f"The document is {(as_of - issued).days} days old. The accepted "
                                  f"limit is {valid_for_days} days.", "issue_date",
                                  f"within {valid_for_days} days", read_date))

    if not fields["matches_required_type"]:
        other = [t for t in fields["type_keywords_found"] if t != required_type]
        found.append(_finding(
            "PYTHON", "TYPE_UNCLEAR" if not other else "TYPE_MAYBE_WRONG", "WARNING",
            "No word on the document suggests it is the required type." if not other else
            "Words on the document suggest a different type: " + ", ".join(other) + ".",
            "document_type", required_type, ", ".join(other) or None))
    return found


# --- AI findings (suggestions) --------------------------------------------------------------


def ai_findings(reading: dict, fields: dict, applicant_name: str) -> list[dict]:
    """Turn the validated AI reading into findings. Each is only a suggestion for a person."""
    out = []
    if reading["legibility"] != "CLEAR":
        out.append(_finding("AI", "AI_LEGIBILITY", "WARNING" if reading["legibility"] == "PARTLY_LEGIBLE"
                            else "PROBLEM", f"The AI reports the document is {reading['legibility'].lower().replace('_', ' ')}.",
                            "legibility", "CLEAR", reading["legibility"]))
    if reading.get("signature_visible") is False:
        out.append(_finding("AI", "AI_NO_SIGNATURE", "INFO", "The AI did not see a signature.", "signature",
                            "visible", "not visible"))
    if reading.get("stamp_or_seal_visible") is False:
        out.append(_finding("AI", "AI_NO_STAMP", "INFO", "The AI did not see a stamp or seal.", "stamp",
                            "visible", "not visible"))
    seen = reading.get("visible_name")
    if seen and _plain(seen) != _plain(applicant_name):
        out.append(_finding("AI", "AI_NAME_DIFFERS", "WARNING",
                            "The name the AI read differs from the applicant's name.", "name", applicant_name, seen))
    ocr_name = fields.get("name")
    if seen and ocr_name and _plain(seen) != _plain(ocr_name):
        out.append(_finding("AI", "AI_OCR_DISAGREE", "INFO",
                            "The AI and the OCR read different names. Check by eye.", "name", ocr_name, seen))
    for o in reading.get("observations", []):
        if o["concern"]:
            out.append(_finding("AI", "AI_OBSERVATION", "WARNING", f"{o['topic']}: {o['note']}"))
    return out


# --- the workflow ---------------------------------------------------------------------------


def _require_case_worker(db: sqlite3.Connection, user_id: int) -> None:
    row = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row is None or row["role"] != "CASE_WORKER":
        raise AccessDenied("Only a case worker can analyse documents.")


def analyse_file(db: sqlite3.Connection, user_id: int, file_id: int, client=None, use_ai: bool = True) -> dict:
    """OCR, compare and (if connected) have Claude look at one submitted file. Saves and returns it.

    The case worker must be assigned to the application.
    """
    from src import case_service  # local import: case_service imports this module's results
    _require_case_worker(db, user_id)
    # read_file_for_staff checks the assignment BEFORE the file is opened, and logs the read.
    data, meta = read_file_for_staff(db, user_id, file_id, purpose="ANALYSE")
    application_id = meta["application_id"]
    case_service.require_assigned(db, user_id, application_id)
    app = db.execute("SELECT a.scheme_id, p.name FROM applications a JOIN applicants p USING (applicant_id) "
                     "WHERE a.application_id = ?", (application_id,)).fetchone()
    doc = db.execute("SELECT * FROM documents WHERE document_id = ?", (meta["document_id"],)).fetchone()
    scheme = get_scheme(app["scheme_id"])
    rule = scheme.required_documents.get(meta["required_type"])
    as_of = date.fromisoformat(demo_date())

    ocr = run_ocr(data, ".pdf" if meta["mime"] == "application/pdf" else ".img")
    fields = extract_fields(ocr["text"], meta["required_type"]) if ocr["text"] else {
        "name": None, "issue_date": None, "all_dates": [], "type_keywords_found": {}, "matches_required_type": False}
    findings = compare(ocr, fields, required_type=meta["required_type"], applicant_name=app["name"],
                       declared_name=(doc["name_on_document"] if doc else None) or None,
                       declared_issue_date=doc["issue_date"] if doc else None,
                       name_must_match=rule.name_must_match if rule else True,
                       valid_for_days=rule.valid_for_days if rule else None, as_of=as_of)

    ai_status, ai_call_id, ai_json = "NOT_RUN", None, None
    if use_ai:
        mime = meta["mime"]
        result = ai_service.inspect_document(db, user_id, application_id, data, mime,
                                             meta["required_type"], client=client)
        ai_status, ai_call_id = result["status"], result["call_id"]
        if result["status"] == "OK":
            ai_json = result["result"]
            findings += ai_findings(ai_json, fields, app["name"])

    now = datetime.now().isoformat(timespec="seconds")
    with db:
        analysis_id = db.execute(
            "INSERT INTO document_analyses (file_id, application_id, document_id, requested_by_user_id, "
            "ocr_status, ocr_engine, ocr_method, ocr_text, ocr_confidence, extracted_json, comparison_json, "
            "ai_status, ai_call_id, ai_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (file_id, application_id, meta["document_id"], user_id, ocr["status"], ocr["engine"], ocr["method"],
             ocr["text"] or None, ocr["confidence"], json.dumps(fields),
             json.dumps({"ocr_note": ocr["note"], "declared_name": doc["name_on_document"] if doc else None,
                         "declared_issue_date": doc["issue_date"] if doc else None}),
             ai_status, ai_call_id, json.dumps(ai_json) if ai_json else None, now)).lastrowid
        for f in findings:
            db.execute("INSERT INTO document_findings (analysis_id, application_id, file_id, source, code, field, "
                       "severity, expected, observed, message) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (analysis_id, application_id, file_id, f["source"], f["code"], f["field"], f["severity"],
                        f["expected"], f["observed"], f["message"]))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'DOCUMENT_ANALYSED', ?, ?)",
                   (user_id, application_id, f"File {file_id}: OCR {ocr['status']}, AI {ai_status}, "
                    f"{len(findings)} finding(s).", now))
    return get_analysis(db, user_id, analysis_id)


def _view(db, row) -> dict:
    findings = [dict(r) for r in db.execute(
        "SELECT * FROM document_findings WHERE analysis_id = ? ORDER BY finding_id", (row["analysis_id"],))]
    return {"analysis_id": row["analysis_id"], "file_id": row["file_id"], "application_id": row["application_id"],
            "created_at": row["created_at"], "ocr": {"status": row["ocr_status"], "engine": row["ocr_engine"],
            "method": row["ocr_method"], "text": row["ocr_text"] or "", "confidence": row["ocr_confidence"],
            "note": json.loads(row["comparison_json"]).get("ocr_note", "")},
            "fields": json.loads(row["extracted_json"]), "declared": json.loads(row["comparison_json"]),
            "ai_status": row["ai_status"], "ai_call_id": row["ai_call_id"],
            "ai": json.loads(row["ai_json"]) if row["ai_json"] else None, "findings": findings}


def get_analysis(db: sqlite3.Connection, user_id: int, analysis_id: int) -> dict:
    role = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if role is None or role["role"] not in ("CASE_WORKER", "SUPERVISOR"):
        raise AccessDenied("Only staff can read document analyses.")
    row = db.execute("SELECT * FROM document_analyses WHERE analysis_id = ?", (analysis_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such analysis.")
    return _view(db, row)


def latest_analysis(db: sqlite3.Connection, user_id: int, file_id: int) -> dict | None:
    role = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if role is None or role["role"] not in ("CASE_WORKER", "SUPERVISOR"):
        raise AccessDenied("Only staff can read document analyses.")
    row = db.execute("SELECT * FROM document_analyses WHERE file_id = ? ORDER BY analysis_id DESC LIMIT 1",
                     (file_id,)).fetchone()
    return _view(db, row) if row else None


def review_finding(db: sqlite3.Connection, user_id: int, finding_id: int, decision: str, note: str = "") -> None:
    """A case worker confirms or dismisses a finding. This is the human verification step."""
    from src import case_service
    _require_case_worker(db, user_id)
    if decision not in ("CONFIRMED", "DISMISSED"):
        raise ValueError("decision must be CONFIRMED or DISMISSED")
    row = db.execute("SELECT * FROM document_findings WHERE finding_id = ?", (finding_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such finding.")
    case_service.require_assigned(db, user_id, row["application_id"])
    note = " ".join((note or "").split())[:300]
    now = datetime.now().isoformat(timespec="seconds")
    with db:
        db.execute("UPDATE document_findings SET review_status = ?, reviewed_by_user_id = ?, reviewed_at = ?, "
                   "review_note = ? WHERE finding_id = ?", (decision, user_id, now, note or None, finding_id))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'FINDING_REVIEWED', ?, ?)",
                   (user_id, row["application_id"], f"Finding {finding_id} ({row['source']} {row['code']}) {decision}.", now))
