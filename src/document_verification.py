"""Immediate document scanning on upload, with three outcomes, and the case worker's review.

Goes in:  a citizen's uploaded file for one requirement of a scheme.
Comes out: one of three outcomes, saved in document_reviews:
  PASSED   automated checks found nothing wrong          -> status CHECKS_PASSED
  PROBLEM  a definite, explainable problem                -> status BLOCKED (replace before going on)
  REVIEW   the checks cannot tell (low confidence, unclear
           kind, partial match, missing date...)          -> status PENDING_CASE_WORKER_REVIEW

Who decides what
  * PYTHON decides the outcome from what it can read: the file checks, the text (PDF text layer
    or OCR), the kind of document (keywords from the configured accepted kinds), the holder's
    name and the land extent compared with the application.
  * AI (Gemini, or another configured provider) only explains the evidence. It can move a
    PASSED document to REVIEW (more caution), never the other way, and never decides.
  * A CASE WORKER makes the final call: ACCEPTED, REJECTED or REPLACEMENT_REQUESTED, with a
    reason, recorded in the audit log.
Nothing here checks a government database, proves ownership or decides eligibility. A
missing field is reported as missing, never filled in.

Draft files stay private to the citizen. A review item becomes visible to case workers when
the application is submitted (see link_to_application).
"""

import json
import re
import sqlite3
from datetime import date, datetime

from src import ai_service, citizen_documents as cd, document_intelligence as di, upload_service as up
from src.case_service import InvalidInput, MIN_TEXT
from src.citizen_service import AccessDenied
from src.dashboard_data import demo_date
from src.schemes import get_scheme

PASSED, PROBLEM, REVIEW = "PASSED", "PROBLEM", "REVIEW"
STATUS_FOR = {PASSED: "CHECKS_PASSED", PROBLEM: "BLOCKED", REVIEW: "PENDING_CASE_WORKER_REVIEW"}
OPEN_REVIEW = ("PENDING_CASE_WORKER_REVIEW",)
BLOCKING = ("BLOCKED", "REJECTED", "REPLACEMENT_REQUESTED")
DECISIONS = {"ACCEPT": "ACCEPTED", "REJECT": "REJECTED", "REQUEST_REPLACEMENT": "REPLACEMENT_REQUESTED"}
LOW_OCR_CONFIDENCE = 0.75
ACRE_TOLERANCE = 0.05

STATUS_TEXT = {
    "CHECKS_PASSED": "Automated checks passed",
    "BLOCKED": "Problem found: please replace this document",
    "PENDING_CASE_WORKER_REVIEW": "Pending case worker review",
    "ACCEPTED": "Accepted by a case worker",
    "REJECTED": "Rejected by a case worker",
    "REPLACEMENT_REQUESTED": "A case worker asked for a replacement",
    "SUPERSEDED": "Replaced by a newer upload",
}

# Kinds of document Python can recognise from their wording. Which kinds a requirement accepts
# comes from the scheme configuration (accepted_documents), never from this list.
KINDS = {
    "LAND_RECORD_EXTRACT": ("Land record extract", ["land record", "land holding", "landholding", "record of land",
                                                    "cultivation record", "land records"]),
    "RECORD_OF_RIGHTS": ("Record of Rights (ROR)", ["record of rights", "ror-1b", "ror 1b", "ror-1-b", "1-b register"]),
    "PATTADAR_PASSBOOK": ("Pattadar Passbook", ["pattadar passbook", "pattadar pass book", "pattadar", "passbook"]),
    "ADANGAL_PAHANI": ("Adangal / Pahani", ["adangal", "pahani"]),
    "LEASE_AGREEMENT": ("Land lease agreement", ["lease agreement", "lease deed", "lessor", "lessee", "leased land"]),
    "IDENTITY_CARD": ("Identity card", ["identity card", "id card", "identity proof", "voter", "elector",
                                        "card holder", "identification"]),
    "INCOME_CERTIFICATE": ("Income certificate", ["income certificate", "annual income", "income of the family",
                                                  "certificate of income"]),
    "BUSINESS_PROOF": ("Business registration", ["business registration", "shop", "trade licence", "trade license",
                                                 "vending", "establishment"]),
    "LIVELIHOOD_PROOF": ("Livelihood proof", ["artisan", "handicraft", "work certificate", "livelihood"]),
    # Kinds that never satisfy a requirement here, recognised so a wrong upload can be named.
    "ELECTRICITY_BILL": ("Electricity bill", ["electricity bill", "electricity", "units consumed", "meter no",
                                              "meter number", "kwh", "power distribution", "energy charges"]),
    "WATER_BILL": ("Water bill", ["water bill", "water charges", "water supply"]),
    "BANK_STATEMENT": ("Bank statement", ["bank statement", "account statement", "ifsc", "closing balance"]),
}

_HOLDER = re.compile(
    r"^\s*(?:name\s+of\s+(?:the\s+)?(?:pattadar|holder|owner|land\s*holder|cultivator|lessee|card\s*holder|applicant)"
    r"|(?:pattadar|holder|owner|landholder|land\s*holder|cultivator|lessee|card\s*holder|applicant)(?:'s)?\s*name"
    r"|pattadar|lessee|holder|owner|name)\s*[:\-]\s*(.+?)\s*$", re.I | re.M)
_LESSOR = re.compile(r"^\s*(?:name\s+of\s+(?:the\s+)?lessor|lessor(?:'s)?\s*(?:name)?)\s*[:\-]\s*(.+?)\s*$", re.I | re.M)
_SURVEY = re.compile(r"survey\s*(?:no\.?|number|#)\s*[:\-]?\s*([0-9][0-9A-Za-z/\-]*)", re.I)
_EXTENT = re.compile(r"(\d+(?:\.\d+)?)\s*(acres?|ac\b|hectares?|ha\b|guntas?)", re.I)
_EXTENT_LINE = re.compile(r"(?:extent|area|land\s+area|total\s+extent|leased\s+extent)", re.I)


# --- reading the document (Python) ------------------------------------------------------------


def _to_acres(value: float, unit: str) -> float:
    unit = unit.lower()
    if unit.startswith("h"):
        return round(value * 2.47105, 2)
    if unit.startswith("g"):
        return round(value / 40, 2)
    return value


def extract_land_fields(text: str) -> dict:
    """Fields Python can read from the text. Anything not found is None, never guessed."""
    holder = next((m.group(1).strip() for m in _HOLDER.finditer(text)
                   if not re.match(r"(?i)\s*(of\s+)?(the\s+)?lessor", m.group(0))), None)
    lessor = next((m.group(1).strip() for m in _LESSOR.finditer(text)), None)
    survey = next((m.group(1).strip() for m in _SURVEY.finditer(text)), None)
    extents = []
    for line in text.splitlines():
        for m in _EXTENT.finditer(line):
            extents.append((_EXTENT_LINE.search(line) is not None, _to_acres(float(m.group(1)), m.group(2))))
    labelled = [a for is_labelled, a in extents if is_labelled]
    extent = (labelled or [a for _, a in extents] or [None])[0]
    return {"holder_name": holder, "lessor_name": lessor, "survey_number": survey,
            "land_extent_acres": extent, "all_extents_acres": sorted({a for _, a in extents})}


_BIRTH_WORDS = ("date of birth", "birth date", "born on", "d.o.b", "dob")


def extract_date_of_birth(text: str) -> str | None:
    """The date printed after 'Date of birth' / 'DOB', as YYYY-MM-DD, or None. Never guessed."""
    for found, position in di.find_dates(text or ""):
        before = (text[max(0, position - 30):position]).lower()
        if any(w in before for w in _BIRTH_WORDS):
            return found.isoformat()
    return None


def _show_date(iso: str | None) -> str | None:
    try:
        return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else None
    except ValueError:
        return iso


# Field results shown to the citizen under each upload. Python only.
MATCH, MISMATCH, PARTIAL, UNABLE = "MATCH", "MISMATCH", "PARTIAL", "UNABLE"


def _field(label: str, on_application, on_document, result: str) -> dict:
    return {"field": label, "on_application": on_application, "on_document": on_document, "result": result}


def classify(text: str, accepted: list[str]) -> dict:
    """Which known kind the wording points to, and whether it is one the requirement accepts."""
    lowered = text.lower()
    scores = {kind: [k for k in words if k in lowered] for kind, (_, words) in KINDS.items()}
    best_expected = max(accepted, key=lambda k: len(scores.get(k, [])), default=None)
    expected_hits = len(scores.get(best_expected, [])) if best_expected else 0
    others = {k: v for k, v in scores.items() if k not in accepted and v}
    best_other = max(others, key=lambda k: len(others[k]), default=None)
    other_hits = len(others[best_other]) if best_other else 0
    return {"expected_kind": best_expected if expected_hits else None, "expected_hits": scores.get(best_expected, []) if best_expected else [],
            "other_kind": best_other, "other_hits": others.get(best_other, []) if best_other else []}


def _tokens(name: str) -> list[str]:
    return [t for t in re.sub(r"[^a-z ]", " ", (name or "").lower()).split() if t]


def name_match(found: str, expected: str) -> str:
    """MATCH only when every name part is the same. PARTIAL (initials, a missing or extra part)
    goes to a person. MISMATCH when no full name part is shared. Python only, no guessing."""
    a, b = _tokens(found), _tokens(expected)
    if not a or not b:
        return "PARTIAL"
    if sorted(a) == sorted(b):
        return "MATCH"
    if not ({t for t in a if len(t) > 1} & {t for t in b if len(t) > 1}):
        return "MISMATCH"
    return "PARTIAL"


# --- the decision (Python) ----------------------------------------------------------------------


def _article(label: str) -> str:
    """'an electricity bill', 'a lease agreement' (keeps abbreviations such as ROR in capitals)."""
    words = label.split()
    text = " ".join(w if w.isupper() else w.lower() for w in words)
    return ("an " if text[:1] in "aeiou" else "a ") + text


def _reason(code: str, message: str, definite: bool) -> dict:
    return {"code": code, "message": message, "definite": definite}


def decide(*, rule, kinds_allowed: list[str], tenure: str, ocr: dict, text: str, as_of: date,
           profile_name: str, declared_acres: float | None, issue_date: str | None,
           profile_dob: str | None = None) -> dict:
    """Python's outcome for one document. Returns outcome, reasons, detected kind and fields.
    fields["field_checks"] lists each compared field (application value, document value, result)."""
    result = _decide(rule=rule, kinds_allowed=kinds_allowed, tenure=tenure, ocr=ocr, text=text, as_of=as_of,
                     profile_name=profile_name, declared_acres=declared_acres, issue_date=issue_date,
                     profile_dob=profile_dob)
    result["fields"]["field_checks"] = _field_checks(rule, result, profile_name, declared_acres, profile_dob,
                                                     text_read=ocr["status"] == "DONE" and bool(text))
    return result


def _field_checks(rule, result: dict, profile_name: str, declared_acres, profile_dob, text_read: bool) -> list[dict]:
    """One line per field, for the citizen. Unable to verify is never shown as a mismatch."""
    f, codes = result["fields"], {r["code"] for r in result["reasons"]}
    out = []
    expected = ", ".join(KINDS[a.kind][0] for a in rule.accepted_documents if a.kind in KINDS) or rule.label
    kind = result["kind"]
    if "WRONG_DOCUMENT" in codes or "KIND_NOT_ALLOWED" in codes:
        out.append(_field("Document type", expected, KINDS[kind][0] if kind in KINDS else "Not recognised", MISMATCH))
    else:
        out.append(_field("Document type", expected, KINDS[kind][0] if kind in KINDS else None, MATCH if kind else UNABLE))
    if "holder_name" in rule.check_fields:
        holder = f.get("holder_name")
        verdict = UNABLE if not holder else name_match(holder, profile_name)
        out.append(_field("Name", profile_name, holder, verdict))
    if f.get("date_of_birth") or (kind == "IDENTITY_CARD"):
        dob = f.get("date_of_birth")
        verdict = UNABLE if not (dob and profile_dob) else (MATCH if dob == profile_dob else MISMATCH)
        out.append(_field("Date of birth", _show_date(profile_dob), _show_date(dob), verdict))
    if "land_extent" in rule.check_fields:
        extent = f.get("land_extent_acres")
        if extent is None or declared_acres is None:
            verdict = UNABLE
        else:
            verdict = MISMATCH if abs(extent - declared_acres) > ACRE_TOLERANCE else MATCH
        out.append(_field("Land extent (acres)", f"{declared_acres:g}" if declared_acres is not None else None,
                          f"{extent:g}" if extent is not None else None, verdict))
    if rule.valid_for_days is not None:
        issued = f.get("issue_date")
        verdict = UNABLE if not issued else (MISMATCH if codes & {"DOCUMENT_TOO_OLD", "DATE_IN_FUTURE"} else MATCH)
        out.append(_field("Issue date (validity)", f"within the last {rule.valid_for_days} days",
                          _show_date(issued), verdict))
    if not text_read:  # nothing could be read: every field is unable to verify, never a mismatch
        for item in out:
            item["result"], item["on_document"] = UNABLE, None
    return out


def _decide(*, rule, kinds_allowed: list[str], tenure: str, ocr: dict, text: str, as_of: date,
            profile_name: str, declared_acres: float | None, issue_date: str | None, profile_dob: str | None) -> dict:
    reasons: list[dict] = []
    fields = extract_land_fields(text) if text else {"holder_name": None, "lessor_name": None, "survey_number": None,
                                                     "land_extent_acres": None, "all_extents_acres": []}
    fields["issue_date"] = issue_date
    fields["date_of_birth"] = extract_date_of_birth(text) if text else None
    configured = [a.kind for a in rule.accepted_documents]
    if ocr["status"] == "NO_TEXT":
        # Not readable is not the same as invalid: a person reads it instead (the citizen may also replace it).
        reasons.append(_reason("UNREADABLE", "No text could be read from this file, so it could not be checked "
                                             "automatically. A case worker will read it. You can also upload a "
                                             "clearer scan, a better-lit photo, or the original PDF.", False))
        return {"outcome": REVIEW, "reasons": reasons, "kind": None, "fields": fields}
    if ocr["status"] in ("UNAVAILABLE", "FAILED"):
        reasons.append(_reason("SCAN_NOT_POSSIBLE", "The automatic reader could not process this file, so a case "
                                                    "worker will read it.", False))
        return {"outcome": REVIEW, "reasons": reasons, "kind": None, "fields": fields}

    low_confidence = ocr.get("confidence") is not None and ocr["confidence"] < LOW_OCR_CONFIDENCE
    if low_confidence:
        reasons.append(_reason("LOW_CONFIDENCE", f"The text was read with low confidence ({ocr['confidence']:.0%}), "
                                                 "so it may contain reading mistakes.", False))

    # 1. Is it the right kind of document?
    kind = None
    if configured:
        found = classify(text, configured)
        kind = found["expected_kind"]
        other = found["other_kind"]
        expected_n, other_n = len(found["expected_hits"]), len(found["other_hits"])
        if kind is None and other and other_n >= 2:
            reasons.append(_reason("WRONG_DOCUMENT", f"This looks like {_article(KINDS[other][0])}, not "
                                   f"{rule.label.lower()}. Accepted documents: {', '.join(KINDS[k][0] for k in kinds_allowed)}.",
                                   not low_confidence))
            return {"outcome": PROBLEM if not low_confidence else REVIEW, "reasons": reasons, "kind": other, "fields": fields}
        if kind is None:
            reasons.append(_reason("UNKNOWN_KIND", "Python could not tell what kind of document this is from its "
                                                   "wording, so a case worker will check it.", False))
        elif other and other_n > expected_n:
            reasons.append(_reason("MIXED_KIND", f"The wording fits {KINDS[kind][0]} but also {KINDS[other][0].lower()}.", False))
        elif kind not in kinds_allowed:
            reasons.append(_reason("KIND_NOT_ALLOWED", f"A {KINDS[kind][0].lower()} is accepted only when you "
                                   "declared leased land. Change your answer on the Scheme details step, or upload "
                                   f"one of: {', '.join(KINDS[k][0] for k in kinds_allowed)}.", True))
            return {"outcome": PROBLEM, "reasons": reasons, "kind": kind, "fields": fields}

    # 2. Holder's name
    if "holder_name" in rule.check_fields:
        holder = fields["holder_name"]
        if not holder:
            reasons.append(_reason("NAME_MISSING", "No holder name could be found on the document.", False))
        else:
            verdict = name_match(holder, profile_name)
            if verdict == "MISMATCH":
                reasons.append(_reason("NAME_MISMATCH", f"The name on the document is “{holder}”, but your "
                                       f"profile name is “{profile_name}”.", not low_confidence))
            elif verdict == "PARTIAL":
                reasons.append(_reason("NAME_PARTIAL", f"The name on the document (“{holder}”) only partly "
                                       f"matches your profile name (“{profile_name}”).", False))

    # 3. Land extent
    if "land_extent" in rule.check_fields:
        extent = fields["land_extent_acres"]
        if extent is None:
            reasons.append(_reason("EXTENT_MISSING", "The document does not show a land extent (acres) that "
                                                     "Python could read. Upload a record that shows the extent.",
                                   kind is not None and not low_confidence))
        elif declared_acres is None:
            reasons.append(_reason("EXTENT_NOT_DECLARED", "You have not entered the acres you cultivate, so the "
                                                          "extent could not be compared.", False))
        elif abs(extent - declared_acres) > ACRE_TOLERANCE:
            reasons.append(_reason("ACREAGE_MISMATCH", f"The document shows {extent:g} acres, but your application "
                                   f"says {declared_acres:g} acres.", not low_confidence))

    # 3b. Date of birth, when the document prints one and the profile has one
    if fields["date_of_birth"] and profile_dob and fields["date_of_birth"] != profile_dob:
        reasons.append(_reason("DOB_MISMATCH", "The date of birth on the uploaded document "
                               f"({_show_date(fields['date_of_birth'])}) does not match the date entered in your "
                               f"application ({_show_date(profile_dob)}). Please check the information and upload "
                               "the correct document.", not low_confidence))

    # 4. Date
    if rule.valid_for_days is not None:
        if not issue_date:
            reasons.append(_reason("DATE_MISSING", "No issue date could be read from the document.", False))
        else:
            age = (as_of - date.fromisoformat(issue_date)).days
            if age < 0:
                reasons.append(_reason("DATE_IN_FUTURE", f"The date on the document ({issue_date}) is after today.", False))
            elif age > rule.valid_for_days:
                reasons.append(_reason("DOCUMENT_TOO_OLD", f"The document is dated {issue_date}, {age} days ago. "
                                       f"This scheme needs one from the last {rule.valid_for_days} days.", True))

    if any(r["definite"] for r in reasons):
        outcome = PROBLEM
    elif reasons:
        outcome = REVIEW
    else:
        outcome = PASSED
    return {"outcome": outcome, "reasons": reasons, "kind": kind, "fields": fields}


# --- scanning an upload ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _audit(db, user_id, application_id, event, details, now) -> None:
    db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES (?, ?, ?, ?, ?)",
               (user_id, application_id, event, details, now))


def allowed_kinds(rule, tenure: str) -> list[str]:
    return [a.kind for a in rule.accepted_documents
            if a.allowed_when_land_tenure is None or (tenure or "") in a.allowed_when_land_tenure]


def _declared_acres(db, user_id: int, draft: dict) -> float | None:
    raw = cd._declared(db, user_id, draft, "LAND_RECORD")["landholding_acres"]
    return cd._num(raw)


def _ai_review(db, user_id, scheme, rule, rtype, draft, decision, ocr, data, mime, client) -> tuple[dict | None, str, int | None]:
    """Ask the AI to explain the evidence. It never changes Python's outcome, except to ask for a person."""
    facts = {"scheme": scheme.name,
             "expected_document": {"type": rtype, "label": rule.label,
                                   "accepted_kinds": [KINDS[k][0] for k in allowed_kinds(rule, draft["form"]["scheme"].get("land_tenure", ""))],
                                   "valid_for_days": rule.valid_for_days},
             "declared_by_citizen": {"name_in_profile": cd._declared(db, user_id, draft, rtype)["profile_name"],
                                     **({"land_cultivated_acres": _declared_acres(db, user_id, draft)}
                                        if "land_extent" in rule.check_fields else {}),
                                     "land_tenure": draft["form"]["scheme"].get("land_tenure")},
             "demo_date_today": demo_date(),
             "ocr_status": ocr["status"], "ocr_confidence": ocr["confidence"], "ocr_text": ocr["text"][:3500],
             "python_outcome": decision["outcome"],
             "python_fields": decision["fields"],
             "python_reasons": [r["message"] for r in decision["reasons"]],
             "instruction": "Explain the Python checks in plain words using only this evidence. Do not change the "
                            "outcome. Do not say anything is verified with government records."}
    result = ai_service.analyse_document_content(db, user_id, None, facts, data, mime, client=client)
    return (result["result"] if result["status"] == "OK" else {"message": result["message"]}), result["status"], result["call_id"]


def scan(db: sqlite3.Connection, user_id: int, file_id: int, use_ai: bool = True, client=None) -> dict:
    """Scan one of the citizen's own draft uploads straight after it is saved. Saves and returns the review.

    Never raises for a scanning failure: the file and the draft are kept, and the document is
    routed to a case worker instead.
    """
    row = cd._own_file(db, user_id, file_id)
    if row["status"] != "UPLOADED":
        raise AccessDenied("That file has been replaced or removed.")
    draft = cd._draft_for(db, user_id, row)
    scheme, rtype = get_scheme(draft["scheme_id"]), row["required_type"]
    rule = scheme.required_documents[rtype]
    tenure = (draft["form"].get("scheme") or {}).get("land_tenure", "")
    check_id, ai = None, None
    try:
        data, meta = up.read_file(db, user_id, file_id)
        up.check_file(meta["name"], data)  # extension, type, size, readability (again, on the stored bytes)
        ocr = di.run_ocr(data, ".pdf" if meta["mime"] == "application/pdf" else ".img")
        ocr["text"] = cd.mask_sensitive(ocr["text"])
        basic = di.extract_fields(ocr["text"], rtype) if ocr["text"] else {"issue_date": None}
        decision = decide(rule=rule, kinds_allowed=allowed_kinds(rule, tenure), tenure=tenure, ocr=ocr, text=ocr["text"],
                          as_of=date.fromisoformat(demo_date()),
                          profile_name=cd._declared(db, user_id, draft, rtype)["profile_name"],
                          declared_acres=_declared_acres(db, user_id, draft), issue_date=basic.get("issue_date"),
                          profile_dob=cd._declared(db, user_id, draft, rtype).get("profile_dob"))
        ai_status = "NOT_RUN"
        if use_ai and ocr["status"] == "DONE":
            ai, ai_status, ai_call_id = _ai_review(db, user_id, scheme, rule, rtype, draft, decision, ocr, data,
                                                   meta["mime"], client)
            if ai_status == "OK" and decision["outcome"] == PASSED and (
                    ai.get("category_assessment") == "APPEARS_DIFFERENT"
                    or any(c.get("assessment") == "POSSIBLE_MISMATCH" for c in ai.get("comparisons", []))):
                decision["outcome"] = REVIEW
                decision["reasons"].append(_reason("AI_SUGGESTS_CHECK", "The AI assistant noticed a possible "
                                                   "difference, so a case worker will look at it. This is a suggestion, "
                                                   "not a decision.", False))
        else:
            ai_call_id = None
        now = _now()
        with db:
            check_id = db.execute(
                "INSERT INTO citizen_document_checks (file_id, user_id, draft_id, scheme_id, required_type, python_json, "
                "ocr_status, ocr_engine, ocr_method, ocr_text, ocr_confidence, extracted_json, ai_status, ai_call_id, "
                "ai_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (file_id, user_id, row["draft_id"], draft["scheme_id"], rtype,
                 json.dumps([{"code": r["code"], "label": r["code"].replace("_", " ").title(),
                              "status": cd.FAIL if r["definite"] else cd.WARN, "detail": r["message"]}
                             for r in decision["reasons"]]),
                 ocr["status"], ocr["engine"], ocr["method"], ocr["text"] or None, ocr["confidence"],
                 json.dumps(decision["fields"]), ai_status, ai_call_id, json.dumps(ai) if ai else None, now)).lastrowid
    except up.InvalidUpload as problem:
        decision = {"outcome": PROBLEM, "kind": None, "fields": {},
                    "reasons": [_reason("UNSUPPORTED_FILE", str(problem), True)]}
    except Exception as problem:  # noqa: BLE001 - a scan failure must never lose the upload or the draft
        decision = {"outcome": REVIEW, "kind": None, "fields": {},
                    "reasons": [_reason("SCAN_FAILED", f"The automatic check could not finish ({type(problem).__name__}), "
                                                       "so a case worker will read this document.", False)]}
    return _save(db, user_id, row, draft, rtype, decision, check_id)


def _save(db, user_id, row, draft, rtype, decision, check_id) -> dict:
    now, status = _now(), STATUS_FOR[decision["outcome"]]
    with db:
        db.execute(
            "INSERT INTO document_reviews (file_id, owner_user_id, draft_id, application_id, scheme_id, required_type, "
            "check_id, auto_outcome, status, detected_kind, reasons_json, extracted_json, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(file_id) DO UPDATE SET check_id = excluded.check_id, "
            "auto_outcome = excluded.auto_outcome, status = excluded.status, detected_kind = excluded.detected_kind, "
            "reasons_json = excluded.reasons_json, extracted_json = excluded.extracted_json, updated_at = excluded.updated_at, "
            "decided_by_user_id = NULL, decision_reason = NULL, decided_at = NULL",
            (row["file_id"], user_id, row["draft_id"], row["application_id"], draft["scheme_id"], rtype, check_id,
             decision["outcome"], status, decision["kind"], json.dumps(decision["reasons"]),
             json.dumps(decision["fields"]), now, now))
        _audit(db, user_id, row["application_id"], "DOCUMENT_SCANNED",
               f"File {row['file_id']} ({rtype}): {decision['outcome']} -> {status}. "
               + "; ".join(r["code"] for r in decision["reasons"]), now)
    return review_for_file(db, row["file_id"])


def _view(row) -> dict | None:
    if row is None:
        return None
    out = dict(row)
    out["reasons"] = json.loads(row["reasons_json"])
    out["fields"] = json.loads(row["extracted_json"])
    out["status_text"] = STATUS_TEXT[row["status"]]
    out["kind_label"] = KINDS[row["detected_kind"]][0] if row["detected_kind"] in KINDS else None
    return out


def review_for_file(db: sqlite3.Connection, file_id: int) -> dict | None:
    return _view(db.execute("SELECT * FROM document_reviews WHERE file_id = ?", (file_id,)).fetchone())


def citizen_review(db: sqlite3.Connection, user_id: int, file_id: int) -> dict | None:
    cd._own_file(db, user_id, file_id)
    return review_for_file(db, file_id)


# --- progression rules ----------------------------------------------------------------------------


def draft_gate(db: sqlite3.Connection, user_id: int, draft_id: str) -> dict:
    """What stops a draft from moving on. blocked: definite problems; pending: waiting for a person."""
    from src import application_service as apps
    draft = apps.get_draft(db, user_id, draft_id)
    scheme = get_scheme(draft["scheme_id"])
    files = up.current_files(db, user_id, draft_id)
    blocked, pending, missing = [], [], []
    for rtype, rule in scheme.required_documents.items():
        if rtype not in files:
            missing.append(rule.label)
            continue
        review = review_for_file(db, files[rtype]["file_id"])
        if review is None:
            continue  # not scanned (older upload): it becomes a review item when submitted
        if review["status"] == "BLOCKED":
            problems = "; ".join(r["message"] for r in review["reasons"] if r["definite"])
            blocked.append(f"{rule.label}: {problems}")
        elif review["status"] in BLOCKING:
            blocked.append(f"{rule.label}: {review['status_text'].lower()}. {review['decision_reason'] or ''}".strip())
        elif review["status"] in OPEN_REVIEW:
            pending.append(rule.label)
    return {"missing": missing, "blocked": blocked, "pending": pending,
            "can_continue": not missing and not blocked}


def link_to_application(db: sqlite3.Connection, user_id: int, draft_id: str, application_id: str, now: str) -> None:
    """At submission: attach the reviews to the application (the caller commits).

    A file that was never scanned is not silently accepted: it becomes a pending review item.
    """
    for f in db.execute("SELECT * FROM uploaded_files WHERE draft_id = ? AND owner_user_id = ? AND status = 'UPLOADED' "
                        "AND application_id = ?", (draft_id, user_id, application_id)).fetchall():
        exists = db.execute("SELECT 1 FROM document_reviews WHERE file_id = ?", (f["file_id"],)).fetchone()
        if exists:
            db.execute("UPDATE document_reviews SET application_id = ?, updated_at = ? WHERE file_id = ?",
                       (application_id, now, f["file_id"]))
            continue
        scheme_id = db.execute("SELECT scheme_id FROM application_drafts WHERE draft_id = ?", (draft_id,)).fetchone()[0]
        db.execute("INSERT INTO document_reviews (file_id, owner_user_id, draft_id, application_id, scheme_id, required_type, "
                   "auto_outcome, status, reasons_json, extracted_json, created_at, updated_at) "
                   "VALUES (?, ?, ?, ?, ?, ?, 'REVIEW', 'PENDING_CASE_WORKER_REVIEW', ?, '{}', ?, ?)",
                   (f["file_id"], user_id, draft_id, application_id, scheme_id, f["required_type"],
                    json.dumps([_reason("NOT_SCANNED", "This document was not checked automatically, so a case "
                                                       "worker will read it.", False)]), now, now))
    pending = db.execute("SELECT COUNT(*) FROM document_reviews WHERE application_id = ? AND status = "
                         "'PENDING_CASE_WORKER_REVIEW'", (application_id,)).fetchone()[0]
    if pending:
        _audit(db, user_id, application_id, "DOCUMENTS_PENDING_CASE_WORKER_REVIEW",
               f"{pending} document(s) need a case worker's review before the application can be approved.", now)


def application_document_state(db: sqlite3.Connection, application_id: str) -> dict:
    rows = db.execute("SELECT status FROM document_reviews WHERE application_id = ? AND status <> 'SUPERSEDED'",
                      (application_id,)).fetchall()
    statuses = [r[0] for r in rows]
    return {"pending": statuses.count("PENDING_CASE_WORKER_REVIEW"),
            "blocking": sum(s in BLOCKING for s in statuses),
            "label": ("PENDING_CASE_WORKER_REVIEW" if "PENDING_CASE_WORKER_REVIEW" in statuses else
                      "DOCUMENT_PROBLEM" if any(s in BLOCKING for s in statuses) else "DOCUMENTS_OK")}


def require_documents_settled(db: sqlite3.Connection, application_id: str) -> None:
    """Approval is refused while any document is waiting for review or has an open problem."""
    state = application_document_state(db, application_id)
    if state["pending"]:
        raise InvalidInput(f"{state['pending']} document(s) are still pending case worker review. "
                           "Review them before proposing or approving this application.")
    if state["blocking"]:
        raise InvalidInput("A document was rejected or needs replacing. It must be resolved before approval.")


# --- case worker review -----------------------------------------------------------------------------


def _require_reviewer(db, user_id: int, review) -> None:
    from src import case_service
    if review is None:
        raise AccessDenied("No such review item.")
    if review["application_id"] is None:
        raise AccessDenied("This document belongs to an unsubmitted draft and is private to the citizen.")
    case_service.require_assigned(db, user_id, review["application_id"])


MASKED = "Hidden until you take the case"


def review_queue(db: sqlite3.Connection, user_id: int, include_decided: bool = False) -> list[dict]:
    """Submitted documents for the case worker: on their own cases, and on cases nobody has taken yet.

    Items on cases nobody has taken are masked (security phase 1): the citizen's file name and
    everything read from the document are hidden; only the document type, status and check codes show.
    """
    from src import case_service
    case_service.require_case_worker(db, user_id)
    where = "" if include_decided else "AND r.status = 'PENDING_CASE_WORKER_REVIEW'"
    out = []
    for row in db.execute(f"SELECT r.*, f.original_name FROM document_reviews r JOIN uploaded_files f USING (file_id) "
                          f"WHERE r.application_id IS NOT NULL AND r.status <> 'SUPERSEDED' {where} "
                          "ORDER BY CASE r.status WHEN 'PENDING_CASE_WORKER_REVIEW' THEN 0 ELSE 1 END, r.updated_at, r.review_id"):
        owner = case_service.assignee(db, row["application_id"])
        if owner not in (user_id, None):
            continue
        item = _view(row)
        item["assigned_to_me"] = owner == user_id
        item["file_name"] = row["original_name"]
        if not item["assigned_to_me"]:
            item["file_name"] = MASKED
            item["fields"] = {}
            item["reasons"] = [{"code": r.get("code", ""), "message": "", "definite": r.get("definite", False)}
                               for r in item["reasons"]]
            for key in ("extracted_json", "reasons_json", "original_name"):
                item.pop(key, None)
        out.append(item)
    return out


def review_detail(db: sqlite3.Connection, user_id: int, review_id: int) -> dict:
    """Everything a case worker needs: the original file, OCR output, reasons and history."""
    from src import case_service
    row = db.execute("SELECT * FROM document_reviews WHERE review_id = ?", (review_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such review item.")
    case_service.require_case_worker(db, user_id)
    if row["application_id"] is None:
        raise AccessDenied("This document is not on one of your cases.")
    owner = case_service.assignee(db, row["application_id"])
    # Checked before the file is read: only the assigned case worker opens the original (phase 1).
    data, meta = up.read_file_for_staff(db, user_id, row["file_id"], purpose="VIEW")
    check = db.execute("SELECT * FROM citizen_document_checks WHERE check_id = ?", (row["check_id"],)).fetchone() \
        if row["check_id"] else None
    history = [dict(h) for h in db.execute(
        "SELECT a.created_at, a.event_type, a.details, u.display_name FROM audit_log a LEFT JOIN users u USING (user_id) "
        "WHERE a.event_type IN ('DOCUMENT_SCANNED', 'DOCUMENT_REVIEW_DECIDED') AND a.details LIKE ? ORDER BY a.audit_id",
        (f"File {row['file_id']} %",))]
    return {**_view(row), "data": data, "meta": meta,
            "ocr": {"status": check["ocr_status"], "method": check["ocr_method"], "engine": check["ocr_engine"],
                    "confidence": check["ocr_confidence"], "text": check["ocr_text"] or ""} if check else None,
            "ai": json.loads(check["ai_json"]) if check and check["ai_json"] else None,
            "ai_status": check["ai_status"] if check else "NOT_RUN",
            "history": history, "assigned_to_me": owner == user_id}


def decide_review(db: sqlite3.Connection, user_id: int, review_id: int, decision: str, reason: str) -> str:
    """Case worker: ACCEPT, REJECT or REQUEST_REPLACEMENT, always with a reason. Returns the new status."""
    row = db.execute("SELECT * FROM document_reviews WHERE review_id = ?", (review_id,)).fetchone()
    _require_reviewer(db, user_id, row)
    if decision not in DECISIONS:
        raise InvalidInput("Choose accept, reject or request a replacement.")
    text = " ".join((reason or "").split())
    if len(text) < MIN_TEXT:
        raise InvalidInput(f"A reason of at least {MIN_TEXT} characters is required.")
    if row["status"] in ("SUPERSEDED",) or row["status"] in DECISIONS.values():
        raise InvalidInput("A decision has already been recorded for this document.")
    status, now = DECISIONS[decision], _now()
    with db:
        db.execute("UPDATE document_reviews SET status = ?, decided_by_user_id = ?, decision_reason = ?, decided_at = ?, "
                   "updated_at = ? WHERE review_id = ?", (status, user_id, text[:1000], now, now, review_id))
        document_id = db.execute("SELECT document_id FROM uploaded_files WHERE file_id = ?", (row["file_id"],)).fetchone()[0]
        if document_id is not None and status in ("ACCEPTED", "REJECTED"):
            db.execute("UPDATE documents SET status = ? WHERE document_id = ?",
                       ("VERIFIED" if status == "ACCEPTED" else "REJECTED", document_id))
        if status == "REPLACEMENT_REQUESTED":
            # The case worker's own words, so the message is already human-verified.
            message = f"Please upload a replacement for your {get_scheme(row['scheme_id']).required_documents[row['required_type']].label.lower()}. {text}"
            db.execute("INSERT INTO correction_requests (application_id, drafted_by_user_id, draft_text, status, final_text, "
                       "verified_by_user_id, verified_at, created_at) VALUES (?, ?, ?, 'VERIFIED', ?, ?, ?, ?)",
                       (row["application_id"], user_id, message, message, user_id, now, now))
        _audit(db, user_id, row["application_id"], "DOCUMENT_REVIEW_DECIDED",
               f"File {row['file_id']} ({row['required_type']}): {status}. Reason: {text[:300]}", now)
    return status


def supersede(db: sqlite3.Connection, application_id: str, required_type: str, new_file_id: int, user_id: int,
              note: str, now: str) -> None:
    """After a case worker accepts a replacement: old reviews are superseded, the new file is accepted."""
    db.execute("UPDATE document_reviews SET status = 'SUPERSEDED', updated_at = ? WHERE application_id = ? "
               "AND required_type = ? AND file_id <> ? AND status <> 'SUPERSEDED'", (now, application_id, required_type,
                                                                                   new_file_id, ))
    f = db.execute("SELECT * FROM uploaded_files WHERE file_id = ?", (new_file_id,)).fetchone()
    scheme_id = db.execute("SELECT scheme_id FROM applications WHERE application_id = ?", (application_id,)).fetchone()[0]
    db.execute("INSERT INTO document_reviews (file_id, owner_user_id, draft_id, application_id, scheme_id, required_type, "
               "auto_outcome, status, reasons_json, extracted_json, decided_by_user_id, decision_reason, decided_at, "
               "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'REVIEW', 'ACCEPTED', '[]', '{}', ?, ?, ?, ?, ?) "
               "ON CONFLICT(file_id) DO UPDATE SET status = 'ACCEPTED', decided_by_user_id = excluded.decided_by_user_id, "
               "decision_reason = excluded.decision_reason, decided_at = excluded.decided_at, updated_at = excluded.updated_at",
               (new_file_id, f["owner_user_id"], f["draft_id"], application_id, scheme_id, required_type, user_id,
                note[:1000], now, now, now))
    _audit(db, user_id, application_id, "DOCUMENT_REVIEW_DECIDED",
           f"File {new_file_id} ({required_type}): ACCEPTED as a replacement. Reason: {note[:300]}", now)


def citizen_application_reviews(db: sqlite3.Connection, user_id: int, application_id: str) -> list[dict]:
    """The citizen's own documents on a submitted application, with review status and explanation."""
    mine = db.execute("SELECT 1 FROM applications a JOIN users u ON u.applicant_id = a.applicant_id "
                      "WHERE a.application_id = ? AND u.user_id = ? AND u.role = 'CITIZEN'", (application_id, user_id)).fetchone()
    if mine is None:
        raise AccessDenied("That is not one of your applications.")
    out = []
    for row in db.execute("SELECT r.*, f.original_name FROM document_reviews r JOIN uploaded_files f USING (file_id) "
                          "WHERE r.application_id = ? AND r.status <> 'SUPERSEDED' ORDER BY r.required_type", (application_id,)):
        item = _view(row)
        item["file_name"] = row["original_name"]
        item["label"] = get_scheme(row["scheme_id"]).required_documents[row["required_type"]].label
        out.append(item)
    return out


def upload_and_scan(db: sqlite3.Connection, user_id: int, draft_id: str, required_type: str, filename: str,
                    data: bytes, use_ai: bool = True, client=None) -> dict:
    """Citizen upload followed straight away by the scan. A refused file is not stored at all.

    Returns {"saved": bool, "review": dict | None, "problem": str | None}.
    """
    try:
        saved = up.save_upload(db, user_id, draft_id, required_type, filename, data)
    except up.InvalidUpload as problem:
        return {"saved": False, "review": None, "problem": f"Unsupported or unreadable file. {problem}"}
    return {"saved": True, "review": scan(db, user_id, saved["file_id"], use_ai=use_ai, client=client), "problem": None}
