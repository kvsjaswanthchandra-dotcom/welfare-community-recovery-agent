"""Scheme-specific document checks for a citizen, before and after submission.

Three separate layers, never mixed:
  1. PYTHON  deterministic validation: file type, size, readability, required documents,
             declared name/date, and comparisons of declared values with OCR text.
  2. OCR     text read from the file (PDF text layer or image OCR). A machine reading that can be wrong.
  3. AI      Claude's reading of the document and text. A SUGGESTION that needs verification.
Final verification is always a case worker: nothing here approves, rejects, authenticates a
record, proves ownership or decides eligibility. Reuses document_intelligence (OCR, field
reading, comparison) and ai_service (the only place that calls Claude).

Aadhaar, PAN and bank numbers are never collected. Long digit strings and PAN-like codes read
from a document are masked before the text is stored or sent to the AI.
"""

import json
import re
import sqlite3
from datetime import date, datetime

from src import ai_service, document_intelligence as di, upload_service as up
from src.citizen_service import AccessDenied
from src.dashboard_data import demo_date
from src.schemes import get_scheme
from src import profile_service

PASS, WARN, FAIL, INFO = "PASS", "WARN", "FAIL", "INFO"
SEVERITY_STATUS = {"PROBLEM": FAIL, "WARNING": WARN, "INFO": INFO}

# Plain help text per document type (a demonstration assumption, not an official list).
DOCUMENT_GUIDE = {
    "IDENTITY_PROOF": "A document that shows your name, for example the sample ID card. Do not upload a document showing a real Aadhaar, PAN or bank number.",
    "INCOME_CERTIFICATE": "A recent income certificate or statement that shows your name, the yearly income and the date it was issued.",
    "LAND_RECORD": "A land or cultivation record (for example a land-holding or cultivation extract) showing the holder's name, the land area and the date. It is used only to compare with what you declared; it does not prove ownership.",
    "BUSINESS_PROOF": "A shop, vending or trade registration or licence that shows your name and the business activity.",
    "LIVELIHOOD_PROOF": "An artisan card, work certificate or a photo of your work that shows your livelihood activity.",
}

_ACRES = re.compile(r"(\d+(?:\.\d+)?)\s*(?:acres?|ac\b)", re.I)
_INCOME = re.compile(r"income[^0-9\n]{0,40}?(?:rs\.?|inr|₹)?\s*([0-9][0-9,]{3,})", re.I)
_LONG_DIGITS = re.compile(r"(?<!\d)\d(?:[ -]?\d){8,17}(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")


def mask_sensitive(text: str) -> str:
    """Hide Aadhaar-, PAN- and account-like numbers. Dates, amounts and acres are left alone."""
    masked = _PAN.sub("[masked id]", text or "")
    return _LONG_DIGITS.sub("[masked number]", masked)


# --- requirements ---------------------------------------------------------------------------


def requirements(scheme_id: str) -> list[dict]:
    """The configured documents of this scheme only (never another scheme's)."""
    scheme = get_scheme(scheme_id)
    return [{"type": t, "label": r.label, "valid_for_days": r.valid_for_days,
             "name_must_match": r.name_must_match, "guide": DOCUMENT_GUIDE.get(t, "")}
            for t, r in scheme.required_documents.items()]


def _declared(db, user_id: int, draft: dict, rtype: str) -> dict:
    profile = profile_service.get_profile(db, user_id)
    doc = (draft["form"].get("documents") or {}).get(rtype, {})
    scheme_form = draft["form"].get("scheme") or {}
    acres = scheme_form.get("landholding_acres") or ""
    if not acres:
        from src import eligibility
        acres = str((eligibility.latest_check(db, user_id, draft["scheme_id"]) or {}).get("answers", {}).get("landholding_acres", ""))
    income = (draft["form"].get("common") or {}).get("annual_household_income") or ""
    return {"profile_name": profile["full_name"], "profile_dob": profile.get("date_of_birth") or None,
            "name_on_document": doc.get("name_on_document") or "",
            "issue_date": doc.get("issue_date") or "", "landholding_acres": acres,
            "annual_household_income": income}


def _num(value) -> float | None:
    try:
        return float(str(value).replace(",", "")) if str(value).strip() else None
    except ValueError:
        return None


# --- Python validation ------------------------------------------------------------------------


def _item(code, label, status, detail) -> dict:
    return {"code": code, "label": label, "status": status, "detail": detail}


def declared_checks(rule, declared: dict, as_of: date) -> list[dict]:
    """Checks on what the citizen typed for this document. No file reading involved."""
    out = []
    if rule.name_must_match:
        typed = declared["name_on_document"].strip()
        if not typed:
            out.append(_item("DECLARED_NAME", "Name printed on the document", WARN, "Enter the name printed on the document."))
        elif di._plain(typed) != di._plain(declared["profile_name"]):
            out.append(_item("DECLARED_NAME", "Name printed on the document", WARN,
                             "The name you typed differs from the name in your profile. A case worker will compare them."))
        else:
            out.append(_item("DECLARED_NAME", "Name printed on the document", PASS, "Matches your profile name."))
    if not declared["issue_date"]:
        out.append(_item("DECLARED_DATE", "Issue date", WARN, "Enter the issue date shown on the document."))
    else:
        try:
            issued = date.fromisoformat(declared["issue_date"])
        except ValueError:
            out.append(_item("DECLARED_DATE", "Issue date", FAIL, "The issue date is not a valid date."))
        else:
            age = (as_of - issued).days
            if age < 0:
                out.append(_item("DECLARED_DATE", "Issue date", FAIL, "The issue date is after today's date."))
            elif rule.valid_for_days is not None and age > rule.valid_for_days:
                out.append(_item("DECLARED_DATE", "Issue date", FAIL,
                                 f"The document is {age} days old. The accepted limit is {rule.valid_for_days} days. Consider a newer copy."))
            else:
                out.append(_item("DECLARED_DATE", "Issue date", PASS, "Within the accepted validity period."))
    return out


def ocr_checks(ocr: dict, fields: dict, rtype: str, rule, declared: dict, as_of: date) -> list[dict]:
    """Deterministic comparisons of the OCR text with declared values (reuses document_intelligence.compare)."""
    items = []
    for f in di.compare(ocr, fields, required_type=rtype, applicant_name=declared["profile_name"],
                        declared_name=declared["name_on_document"] or None,
                        declared_issue_date=declared["issue_date"] or None,
                        name_must_match=rule.name_must_match, valid_for_days=rule.valid_for_days, as_of=as_of):
        items.append(_item(f["code"], f["field"] or f["source"], SEVERITY_STATUS[f["severity"]], f["message"]))
    if ocr["status"] != "DONE":
        return items
    text = ocr["text"]
    if rtype == "LAND_RECORD":
        found = [float(m.group(1)) for m in _ACRES.finditer(text)]
        want = _num(declared["landholding_acres"])
        if want is None:
            items.append(_item("LAND_AREA", "Land area", INFO, "No land area was declared in your screening answers, so the area was not compared."))
        elif not found:
            items.append(_item("LAND_AREA", "Land area", WARN, "No land area in acres could be read from the document."))
        elif any(abs(a - want) < 0.01 for a in found):
            items.append(_item("LAND_AREA", "Land area", PASS, f"An area equal to the {want:g} acres you declared appears in the text."))
        else:
            items.append(_item("LAND_AREA", "Land area", WARN,
                               f"You declared {want:g} acres, but the text shows {', '.join(f'{a:g}' for a in found)}. A case worker will check."))
    if rtype == "INCOME_CERTIFICATE":
        found = [float(m.group(1).replace(",", "")) for m in _INCOME.finditer(text)]
        want = _num(declared["annual_household_income"])
        if want is None:
            items.append(_item("INCOME_AMOUNT", "Income amount", INFO, "No income was declared yet, so the amount was not compared."))
        elif not found:
            items.append(_item("INCOME_AMOUNT", "Income amount", WARN, "No income amount could be read from the document."))
        elif any(abs(a - want) <= 0.05 * max(want, 1) for a in found):
            items.append(_item("INCOME_AMOUNT", "Income amount", PASS, "An amount close to the income you declared appears in the text."))
        else:
            items.append(_item("INCOME_AMOUNT", "Income amount", WARN,
                               f"You declared INR {want:,.0f}, but the text shows {', '.join(f'{a:,.0f}' for a in found)}. A case worker will check."))
    return items


# --- ownership of files and drafts --------------------------------------------------------------


def _own_file(db, user_id: int, file_id: int):
    row = db.execute("SELECT * FROM uploaded_files WHERE file_id = ? AND owner_user_id = ?", (file_id, user_id)).fetchone()
    if row is None:
        raise AccessDenied("That file is not one of yours.")
    return row


def _draft_for(db, user_id: int, row) -> dict:
    from src import application_service as apps
    if row["draft_id"]:
        return apps.get_draft(db, user_id, row["draft_id"])
    raise AccessDenied("This file is not part of a draft.")


# --- the check ----------------------------------------------------------------------------------


def check_file(db: sqlite3.Connection, user_id: int, file_id: int, use_ai: bool = True, client=None) -> dict:
    """Validate, OCR and (if asked and connected) AI-read one of the citizen's own uploads. Saves and returns it."""
    row = _own_file(db, user_id, file_id)
    if row["status"] != "UPLOADED":
        raise AccessDenied("That file has been replaced or removed.")
    draft = _draft_for(db, user_id, row)
    scheme, rtype = get_scheme(draft["scheme_id"]), row["required_type"]
    rule = scheme.required_documents[rtype]
    as_of = date.fromisoformat(demo_date())
    data, meta = up.read_file(db, user_id, file_id)
    declared = _declared(db, user_id, draft, rtype)

    python_items = []
    try:
        info = up.check_file(meta["name"], data)
        size = f"{len(data) / 1024:.0f} KB"
        python_items.append(_item("FILE_FORMAT", "File type", PASS, f"{info['extension'].upper().lstrip('.')} file, content matches its type."))
        python_items.append(_item("FILE_SIZE", "File size", PASS, f"{size}, within the {up._rules()['max_size_mb']} MB limit."))
        python_items.append(_item("FILE_READABLE", "File can be opened", PASS,
                                  f"{info['pages']} page(s)." if info["pages"] else f"Image {info['width']}x{info['height']} pixels."))
    except up.InvalidUpload as problem:
        python_items.append(_item("FILE_READABLE", "File can be opened", FAIL, str(problem)))
    python_items += declared_checks(rule, declared, as_of)

    ocr = di.run_ocr(data, ".pdf" if meta["mime"] == "application/pdf" else ".img")
    ocr["text"] = mask_sensitive(ocr["text"])
    fields = di.extract_fields(ocr["text"], rtype) if ocr["text"] else {
        "name": None, "issue_date": None, "all_dates": [], "type_keywords_found": {}, "matches_required_type": False}
    python_items += ocr_checks(ocr, fields, rtype, rule, declared, as_of)

    ai_status, ai_call_id, ai_json = "NOT_RUN", None, None
    if use_ai:
        facts = {"scheme": scheme.name,
                 "expected_document": {"type": rtype, "label": rule.label, "valid_for_days": rule.valid_for_days,
                                       "name_must_match": rule.name_must_match, "guide": DOCUMENT_GUIDE.get(rtype, "")},
                 "declared_by_citizen": {"name_in_profile": declared["profile_name"],
                                         "name_on_document": declared["name_on_document"] or None,
                                         "issue_date": declared["issue_date"] or None,
                                         **({"land_cultivated_acres": declared["landholding_acres"] or None} if rtype == "LAND_RECORD" else {}),
                                         **({"annual_household_income_inr": declared["annual_household_income"] or None} if rtype == "INCOME_CERTIFICATE" else {})},
                 "demo_date_today": as_of.isoformat(),
                 "ocr_status": ocr["status"], "ocr_confidence": ocr["confidence"], "ocr_text": ocr["text"][:3500],
                 "python_checks": [{"code": i["code"], "status": i["status"], "detail": i["detail"]} for i in python_items]}
        result = ai_service.analyse_document_content(db, user_id, None, facts, data, meta["mime"], client=client)
        ai_status, ai_call_id = result["status"], result["call_id"]
        if result["status"] == "OK":
            ai_json = result["result"]
        else:
            ai_json = {"message": result["message"]}

    now = datetime.now().isoformat(timespec="seconds")
    with db:
        check_id = db.execute(
            "INSERT INTO citizen_document_checks (file_id, user_id, draft_id, scheme_id, required_type, python_json, "
            "ocr_status, ocr_engine, ocr_method, ocr_text, ocr_confidence, extracted_json, ai_status, ai_call_id, ai_json, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (file_id, user_id, row["draft_id"], draft["scheme_id"], rtype, json.dumps(python_items), ocr["status"],
             ocr["engine"], ocr["method"], ocr["text"] or None, ocr["confidence"], json.dumps(fields),
             ai_status, ai_call_id, json.dumps(ai_json) if ai_json else None, now)).lastrowid
        db.execute("INSERT INTO audit_log (user_id, event_type, details, created_at) VALUES (?, 'CITIZEN_DOCUMENT_CHECKED', ?, ?)",
                   (user_id, f"File {file_id} ({rtype}): OCR {ocr['status']}, AI {ai_status}.", now))
    return _view(db.execute("SELECT * FROM citizen_document_checks WHERE check_id = ?", (check_id,)).fetchone(), ocr["note"])


def _view(row, ocr_note: str = "") -> dict:
    return {"check_id": row["check_id"], "file_id": row["file_id"], "required_type": row["required_type"],
            "python": json.loads(row["python_json"]),
            "ocr": {"status": row["ocr_status"], "engine": row["ocr_engine"], "method": row["ocr_method"],
                    "text": row["ocr_text"] or "", "confidence": row["ocr_confidence"], "note": ocr_note},
            "fields": json.loads(row["extracted_json"]), "ai_status": row["ai_status"], "ai_call_id": row["ai_call_id"],
            "ai": json.loads(row["ai_json"]) if row["ai_json"] else None, "created_at": row["created_at"]}


def latest_check(db: sqlite3.Connection, user_id: int, file_id: int) -> dict | None:
    _own_file(db, user_id, file_id)
    row = db.execute("SELECT * FROM citizen_document_checks WHERE file_id = ? AND user_id = ? ORDER BY check_id DESC LIMIT 1",
                     (file_id, user_id)).fetchone()
    return _view(row) if row else None


def staff_check_for_file(db: sqlite3.Connection, staff_user_id: int, file_id: int) -> dict | None:
    """The citizen's pre-submission check of a SUBMITTED file, for the assigned case worker or a supervisor."""
    from src import authz  # access is checked before anything about the file is read (phase 1)
    if authz.role_of(db, staff_user_id) not in authz.STAFF:
        raise authz.deny(db, staff_user_id, "Only case workers and supervisors can open submitted documents.",
                         f"file {file_id} (check)")
    file_row = authz.require_document(db, staff_user_id, file_id, "CHECK")
    authz.record_document_access(db, staff_user_id, file_row, "CHECK")
    row = db.execute("SELECT * FROM citizen_document_checks WHERE file_id = ? ORDER BY check_id DESC LIMIT 1", (file_id,)).fetchone()
    return _view(row) if row else None


# --- overview and human verification ------------------------------------------------------------


def human_status(db: sqlite3.Connection, file_row) -> dict:
    """Where the final human verification stands for a file. Only people change this."""
    if file_row["application_id"] is None:
        return {"code": "NOT_SUBMITTED", "text": "Not yet submitted. A case worker verifies every document after you submit."}
    doc = db.execute("SELECT status FROM documents WHERE document_id = ?", (file_row["document_id"],)).fetchone()
    findings = db.execute("SELECT review_status, COUNT(*) AS n FROM document_findings WHERE file_id = ? GROUP BY review_status",
                          (file_row["file_id"],)).fetchall()
    counts = {r["review_status"]: r["n"] for r in findings}
    if doc and doc["status"] == "VERIFIED":
        return {"code": "VERIFIED", "text": "Verified by a case worker."}
    if doc and doc["status"] == "REJECTED":
        return {"code": "REJECTED", "text": "A case worker asked for a different document. Check My Messages."}
    if counts and not counts.get("PROPOSED"):
        return {"code": "REVIEWED", "text": f"A case worker reviewed the findings ({counts.get('CONFIRMED', 0)} confirmed, {counts.get('DISMISSED', 0)} dismissed)."}
    return {"code": "AWAITING", "text": "Waiting for a case worker to review this document."}


def overview(db: sqlite3.Connection, user_id: int, draft_id: str) -> dict:
    """Required documents of the draft's scheme: uploaded or missing, with the latest check of each."""
    from src import application_service as apps
    draft = apps.get_draft(db, user_id, draft_id)
    files = up.current_files(db, user_id, draft_id)
    rows = []
    for req in requirements(draft["scheme_id"]):
        f = files.get(req["type"])
        entry = {**req, "uploaded": f is not None, "file": f, "check": None, "human": None}
        if f:
            entry["check"] = latest_check(db, user_id, f["file_id"])
            entry["human"] = human_status(db, _own_file(db, user_id, f["file_id"]))
        rows.append(entry)
    missing = [r["label"] for r in rows if not r["uploaded"]]
    return {"draft_id": draft_id, "scheme_id": draft["scheme_id"], "documents": rows, "missing": missing,
            "complete": not missing}


def ensure_draft(db: sqlite3.Connection, user_id: int, scheme_id: str) -> dict:
    """The citizen's open draft for a scheme (created if needed) so documents can be saved before applying."""
    from src import application_service as apps
    return apps.start_draft(db, user_id, scheme_id)
