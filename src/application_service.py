"""Scheme application drafts, submission, withdrawal and tracking for citizens.

Goes in:   the signed-in user_id and what the citizen typed.
Comes out: drafts, a submitted application with a frozen copy of its details, or a list
           of problems to fix.

Rules this file enforces in the backend (not only on screen)
  * A citizen reaches only their own drafts, applications and files.
  * Only published schemes can be applied to. AP-CLSS (legacy data) cannot.
  * One open application or draft per citizen per scheme (also enforced by database triggers).
  * A complete profile is needed to start a draft. The draft starts from profile values
    but is stored separately. Editing the profile later never changes a draft that has
    already been filled in, and never changes a submitted application.
  * Submission is one transaction. It writes the application, its first stage event, the
    document records, a frozen copy of the details (application_details, which the
    database refuses to update or delete), and an audit entry.
  * Submitted details cannot be edited by the citizen. Withdrawal is the only action.
  * An applicants row is created once for a new citizen and is never updated afterwards.
Document names and issue dates are typed by the citizen. They are not read from the file.
"""

import json
import sqlite3
from datetime import date, datetime

from src import citizen_service, profile_service
from src.citizen_service import AccessDenied
from src.dashboard_data import demo_date
from src.eligibility import ProfileIncomplete, latest_check
from src.issue_service import sync_issues
from src.monitor import current_stage_events
from src.schemes import UnknownScheme, get_scheme, get_scheme_rules, load_scheme_config
from src.upload_service import current_files

OPEN_STATUSES = ("SUBMITTED", "ACTIVE")
TERMINAL_STAGES = ("COMPLETED", "REJECTED")


class OpenApplicationExists(Exception):
    def __init__(self, application_id: str, scheme_name: str):
        super().__init__(f"You already have an open application for {scheme_name} ({application_id}).")
        self.application_id = application_id


class InvalidApplication(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _business_stamp() -> str:
    """The demo date with the real time, as the existing application code records it."""
    return f"{demo_date()}T{datetime.now():%H:%M:%S}"


def _applicant_id(db: sqlite3.Connection, user_id: int) -> str | None:
    row = db.execute("SELECT applicant_id FROM users WHERE user_id = ? AND role = 'CITIZEN'",
                     (user_id,)).fetchone()
    if row is None:
        raise AccessDenied("Only citizens can use applications.")
    return row["applicant_id"]


# --- open applications and drafts ---------------------------------------------------


def open_application_for(db: sqlite3.Connection, user_id: int, scheme_id: str) -> dict | None:
    applicant_id = _applicant_id(db, user_id)
    if applicant_id is None:
        return None
    row = db.execute("SELECT application_id, application_status FROM applications "
                     "WHERE applicant_id = ? AND scheme_id = ? AND application_status IN (?, ?) "
                     "ORDER BY application_id DESC LIMIT 1", (applicant_id, scheme_id, *OPEN_STATUSES)).fetchone()
    return dict(row) if row else None


def _draft_view(row) -> dict:
    scheme = load_scheme_config().schemes.get(row["scheme_id"])
    return {"draft_id": row["draft_id"], "scheme_id": row["scheme_id"],
            "scheme_name": scheme.name if scheme else row["scheme_id"],
            "scheme_version": row["scheme_version"], "status": row["status"],
            "form": json.loads(row["form_json"]), "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "submitted_application_id": row["submitted_application_id"]}


def list_drafts(db: sqlite3.Connection, user_id: int) -> list[dict]:
    _applicant_id(db, user_id)
    return [_draft_view(r) for r in db.execute(
        "SELECT * FROM application_drafts WHERE user_id = ? AND status = 'OPEN' "
        "ORDER BY updated_at DESC", (user_id,))]


def get_draft(db: sqlite3.Connection, user_id: int, draft_id: str) -> dict:
    row = db.execute("SELECT * FROM application_drafts WHERE draft_id = ? AND user_id = ?",
                     (draft_id, user_id)).fetchone()
    if row is None:
        raise AccessDenied("That draft is not one of yours.")
    return _draft_view(row)


def _next_draft_id(db: sqlite3.Connection) -> str:
    numbers = [int(r[0][4:]) for r in db.execute(
        "SELECT draft_id FROM application_drafts WHERE draft_id GLOB 'DRF-[0-9]*'")]
    return f"DRF-{max(numbers, default=0) + 1:04d}"


def _initial_form(scheme_id: str, profile: dict, check: dict | None) -> dict:
    scheme = get_scheme(scheme_id)
    answers = (check or {}).get("answers", {})
    form = {"common": {"mobile": profile["mobile"], "district": profile["district"],
                       "locality": profile["city_village"], "annual_household_income": "",
                       "livelihood_sector": profile["livelihood_sector"]},
            "scheme": {}, "documents": {}}
    for field in scheme.form_fields:
        source = (field.prefill_from or "").removeprefix("eligibility.")
        if field.prefill_from and source in answers:
            form["scheme"][field.key] = answers[source]
    return form


def start_draft(db: sqlite3.Connection, user_id: int, scheme_id: str) -> dict:
    """Begin an application, or return the open draft to resume. Needs a complete profile."""
    scheme = get_scheme(scheme_id)  # raises UnknownScheme for AP-CLSS and unknown IDs
    applicant_id = _applicant_id(db, user_id)
    profile = profile_service.get_profile(db, user_id)
    if not profile["complete"]:
        raise ProfileIncomplete("Complete your profile before applying.")
    existing = open_application_for(db, user_id, scheme_id)
    if existing:
        raise OpenApplicationExists(existing["application_id"], scheme.name)
    row = db.execute("SELECT * FROM application_drafts WHERE user_id = ? AND scheme_id = ? "
                     "AND status = 'OPEN'", (user_id, scheme_id)).fetchone()
    if row:
        return {**_draft_view(row), "resumed": True}
    now = _stamp()
    form = _initial_form(scheme_id, profile, latest_check(db, user_id, scheme_id))
    with db:
        draft_id = _next_draft_id(db)
        db.execute("INSERT INTO application_drafts (draft_id, user_id, scheme_id, scheme_version, "
                   "form_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (draft_id, user_id, scheme_id, scheme.version, json.dumps(form), now, now))
        db.execute("INSERT INTO audit_log (user_id, event_type, details, created_at) VALUES "
                   "(?, 'CITIZEN_DRAFT_STARTED', ?, ?)", (user_id, f"Draft {draft_id} for {scheme_id} started.", now))
    return {**get_draft(db, user_id, draft_id), "resumed": False}


def _clean_text(value, limit: int = 200) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def save_draft(db: sqlite3.Connection, user_id: int, draft_id: str, form: dict) -> dict:
    """Save whatever has been typed so far. No validation, so a draft can be incomplete.
    Only known fields are kept."""
    draft = get_draft(db, user_id, draft_id)
    if draft["status"] != "OPEN":
        raise AccessDenied("This application has already been submitted and cannot be edited.")
    scheme = get_scheme(draft["scheme_id"])
    config = load_scheme_config()
    common_keys = [f.key for f in config.common.applicant_fields if f.key != "name"]
    clean = {"common": {k: _clean_text((form.get("common") or {}).get(k), 120) for k in common_keys},
             "scheme": {f.key: _clean_text((form.get("scheme") or {}).get(f.key), 120) for f in scheme.form_fields},
             "documents": {}}
    for rtype in scheme.required_documents:
        doc = (form.get("documents") or {}).get(rtype) or {}
        clean["documents"][rtype] = {"name_on_document": _clean_text(doc.get("name_on_document"), 80),
                                     "issue_date": _clean_text(doc.get("issue_date"), 10)}
    with db:
        db.execute("UPDATE application_drafts SET form_json = ?, updated_at = ? "
                   "WHERE draft_id = ? AND user_id = ? AND status = 'OPEN'",
                   (json.dumps(clean), _stamp(), draft_id, user_id))
    return get_draft(db, user_id, draft_id)


def discard_draft(db: sqlite3.Connection, user_id: int, draft_id: str) -> None:
    draft = get_draft(db, user_id, draft_id)
    if draft["status"] != "OPEN":
        raise AccessDenied("Only a draft can be discarded.")
    now = _stamp()
    with db:
        db.execute("UPDATE application_drafts SET status = 'DISCARDED', updated_at = ? "
                   "WHERE draft_id = ? AND user_id = ?", (now, draft_id, user_id))
        db.execute("UPDATE uploaded_files SET status = 'REMOVED' WHERE draft_id = ? "
                   "AND owner_user_id = ? AND status = 'UPLOADED'", (draft_id, user_id))
        db.execute("INSERT INTO audit_log (user_id, event_type, details, created_at) VALUES "
                   "(?, 'CITIZEN_DRAFT_DISCARDED', ?, ?)", (user_id, f"Draft {draft_id} discarded.", now))


# --- validation ---------------------------------------------------------------------


def _field_choices(field, scheme, config, profile) -> list[str]:
    if field.choices:
        return list(field.choices)
    if field.choices_from == "common.district_choices":
        return (list(config.common.district_choices) + [profile_service.OTHER_DISTRICT]
                + [d for d in profile_service.LEGACY_OTHER_DISTRICTS if profile.get("district") == d])
    sectors = [s.value for s in scheme.allowed_sectors]
    # A citizen whose own livelihood is outside the scheme may still continue, with a warning.
    return sectors + ([profile["livelihood_sector"]] if profile["livelihood_sector"] not in sectors else [])


def _check_field(field, value: str, scheme, config, profile) -> str | None:
    label = field.label.rstrip("?")
    if value == "":
        return f"{label} is required." if field.required else None
    if field.type == "mobile":
        from src.validation import MOBILE_PATTERN
        return None if MOBILE_PATTERN.fullmatch(value) else f"{label} must be a 10-digit mobile number."
    if field.type == "number":
        try:
            number = float(value)
        except ValueError:
            return f"{label} must be a number."
        if field.min is not None and number < field.min or field.max is not None and number > field.max:
            return f"{label} must be between {field.min:g} and {field.max:g}."
    elif field.type == "choice":
        if value not in _field_choices(field, scheme, config, profile):
            return f"Choose a valid option for {label}."
    elif field.max_length and len(value) > field.max_length:
        return f"{label} must be at most {field.max_length} characters."
    return None


def validate_draft(db: sqlite3.Connection, user_id: int, draft_id: str) -> dict:
    """Everything that must be true before submitting.

    Returns {"errors": [...], "warnings": [...], "missing_documents": [labels]}.
    """
    draft = get_draft(db, user_id, draft_id)
    scheme, config = get_scheme(draft["scheme_id"]), load_scheme_config()
    profile = profile_service.get_profile(db, user_id)
    form, errors, warnings = draft["form"], [], []

    for field in config.common.applicant_fields:
        if field.key == "name":
            continue
        problem = _check_field(field, _clean_text(form["common"].get(field.key)), scheme, config, profile)
        if problem:
            errors.append(problem)
    for field in scheme.form_fields:
        problem = _check_field(field, _clean_text(form["scheme"].get(field.key)), scheme, config, profile)
        if problem:
            errors.append(problem)

    files, today, missing = current_files(db, user_id, draft_id), date.fromisoformat(demo_date()), []
    for rtype, rule in scheme.required_documents.items():
        doc = form["documents"].get(rtype, {})
        if rtype not in files:
            missing.append(rule.label)
            continue
        if rule.name_must_match and not _clean_text(doc.get("name_on_document")):
            errors.append(f"{rule.label}: enter the name printed on the document.")
        try:
            issued = date.fromisoformat(_clean_text(doc.get("issue_date")))
            if issued > today or (today - issued).days > 365 * 60:
                errors.append(f"{rule.label}: check the issue date.")
        except ValueError:
            errors.append(f"{rule.label}: enter the issue date.")
    if missing:
        errors.append("Upload all required documents: " + ", ".join(missing) + ".")
    # The immediate document scan: definite problems block, uncertain ones go to a case worker.
    from src import document_verification
    gate = document_verification.draft_gate(db, user_id, draft_id)
    errors += [f"Document problem. {b}" for b in gate["blocked"]]
    if gate["pending"]:
        warnings.append("These documents need a case worker's manual review: " + ", ".join(gate["pending"])
                        + ". You can submit; the application cannot be approved until they are reviewed.")

    # Application details may differ from the profile. Say so, but do not block or edit.
    try:
        income = float(form["common"].get("annual_household_income") or "")
        band = next((b for b in config.common.income_bands if b.code == profile["income_band"]), None)
        if band and (income < band.min or (band.max is not None and income > band.max)):
            warnings.append("The income you entered is outside the income band saved in your profile. "
                            "The application keeps what you entered here. Your profile is not changed.")
    except ValueError:
        pass
    if form["common"].get("livelihood_sector") != profile["livelihood_sector"]:
        warnings.append("The livelihood you chose here differs from your profile. Your profile is not changed.")
    return {"errors": errors, "warnings": warnings, "missing_documents": missing}


# --- submission ---------------------------------------------------------------------


def submit_draft(db: sqlite3.Connection, user_id: int, draft_id: str) -> str:
    """Validate, then save everything in one transaction. Returns the new application ID."""
    draft = get_draft(db, user_id, draft_id)
    if draft["status"] != "OPEN":
        raise AccessDenied("This application has already been submitted.")
    scheme_id = draft["scheme_id"]
    scheme = get_scheme(scheme_id)
    existing = open_application_for(db, user_id, scheme_id)
    if existing:
        raise OpenApplicationExists(existing["application_id"], scheme.name)
    result = validate_draft(db, user_id, draft_id)
    if result["errors"]:
        raise InvalidApplication(result["errors"])

    profile = profile_service.get_profile(db, user_id)
    if not profile["complete"]:
        raise ProfileIncomplete("Complete your profile before applying.")
    form, files, today = draft["form"], current_files(db, user_id, draft_id), date.fromisoformat(demo_date())
    common, stamp, now = form["common"], _business_stamp(), _stamp()
    check = latest_check(db, user_id, scheme_id)
    citizen_id = db.execute("SELECT citizen_id FROM user_credentials WHERE user_id = ?",
                            (user_id,)).fetchone()["citizen_id"]

    with db:
        applicant_id = _applicant_id(db, user_id)
        if applicant_id is None:  # first application: create the applicant record once
            applicant_id = citizen_id
            db.execute("INSERT INTO applicants (applicant_id, name, date_of_birth, mobile, district, locality) "
                       "VALUES (?, ?, ?, ?, ?, ?)",
                       (applicant_id, profile["full_name"], profile["date_of_birth"], common["mobile"],
                        common["district"], common["locality"] or None))
            db.execute("UPDATE users SET applicant_id = ? WHERE user_id = ?", (applicant_id, user_id))
        application_id = citizen_service._next_application_id(db)
        db.execute("INSERT INTO applications (application_id, applicant_id, scheme_id, livelihood_sector, "
                   "annual_household_income, application_date, application_status) "
                   "VALUES (?, ?, ?, ?, ?, ?, 'SUBMITTED')",
                   (application_id, applicant_id, scheme_id, common["livelihood_sector"],
                    float(common["annual_household_income"]), today.isoformat()))
        db.execute("INSERT INTO stage_events (application_id, recorded_by_user_id, event_type, stage, "
                   "occurred_at) VALUES (?, ?, 'STAGE_ENTERED', 'SUBMITTED', ?)",
                   (application_id, user_id, stamp))
        attached = []
        for rtype, rule in scheme.required_documents.items():
            doc, file = form["documents"][rtype], files[rtype]
            name = _clean_text(doc["name_on_document"]) if rule.name_must_match else ""
            document_id = db.execute(
                "INSERT INTO documents (application_id, required_type, actual_type, name_on_document, "
                "issue_date, status, recorded_at) VALUES (?, ?, ?, ?, ?, 'RECEIVED', ?)",
                (application_id, rtype, rtype, name, doc["issue_date"], stamp)).lastrowid
            db.execute("UPDATE uploaded_files SET application_id = ?, document_id = ? WHERE file_id = ?",
                       (application_id, document_id, file["file_id"]))
            attached.append({"required_type": rtype, "file_id": file["file_id"],
                             "file_name": file["name"], "name_typed_by_citizen": name,
                             "issue_date_typed_by_citizen": doc["issue_date"]})
        snapshot = {
            "scheme": {"id": scheme_id, "name": scheme.name, "version": scheme.version},
            "profile_at_submission": {k: profile[k] for k in profile_service.FIELDS},
            "application_form": {"common": common, "scheme_specific": form["scheme"]},
            "documents": attached,
            "eligibility_screening": ({"check_id": check["check_id"], "outcome": check["outcome"],
                                       "outcome_text": check["outcome_text"],
                                       "checked_at": check["checked_at"]} if check else None),
            "note": "Document names and issue dates were typed by the citizen. They were not read from the files.",
        }
        db.execute("INSERT INTO application_details (application_id, user_id, scheme_id, scheme_version, "
                   "snapshot_json, eligibility_check_id, submitted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (application_id, user_id, scheme_id, scheme.version, json.dumps(snapshot),
                    check["check_id"] if check else None, now))
        from src import document_verification
        document_verification.link_to_application(db, user_id, draft_id, application_id, now)
        db.execute("UPDATE application_drafts SET status = 'SUBMITTED', submitted_application_id = ?, "
                   "updated_at = ? WHERE draft_id = ?", (application_id, now, draft_id))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) "
                   "VALUES (?, ?, 'CITIZEN_APPLICATION_SUBMITTED', ?, ?)",
                   (user_id, application_id, f"Submitted from draft {draft_id} for {scheme_id}.", stamp))
        sync_issues(db, application_id, today)
    return application_id


def submitted_details(db: sqlite3.Connection, user_id: int, application_id: str) -> dict | None:
    """The frozen copy of what the citizen submitted. None for older applications that have none."""
    row = db.execute("SELECT * FROM application_details WHERE application_id = ? AND user_id = ?",
                     (application_id, user_id)).fetchone()
    return None if row is None else {**json.loads(row["snapshot_json"]), "submitted_at": row["submitted_at"]}


# --- withdrawal ---------------------------------------------------------------------


def withdraw_application(db: sqlite3.Connection, user_id: int, application_id: str,
                         reason: str = "") -> None:
    """The citizen withdraws their own open application. Recorded as a stage event and an audit entry."""
    applicant_id = _applicant_id(db, user_id)
    app = db.execute("SELECT * FROM applications WHERE application_id = ? AND applicant_id = ?",
                     (application_id, applicant_id)).fetchone() if applicant_id else None
    if app is None:
        raise AccessDenied("That application is not one of yours.")
    if app["application_status"] not in OPEN_STATUSES:
        raise InvalidApplication(["Only an open application can be withdrawn."])
    stage, _ = citizen_service._stage_of(db, application_id)
    if stage in TERMINAL_STAGES:
        raise InvalidApplication(["This application has already reached its final stage."])
    reason = _clean_text(reason, 200)
    stamp = _business_stamp()
    with db:
        db.execute("UPDATE applications SET application_status = 'WITHDRAWN_BY_APPLICANT' "
                   "WHERE application_id = ?", (application_id,))
        db.execute("INSERT INTO stage_events (application_id, recorded_by_user_id, event_type, stage, "
                   "owner, reason_code, occurred_at) VALUES (?, ?, 'STAGE_UPDATED', ?, 'APPLICANT', "
                   "'APPLICANT_WITHDREW', ?)", (application_id, user_id, stage, stamp))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) "
                   "VALUES (?, ?, 'CITIZEN_APPLICATION_WITHDRAWN', ?, ?)",
                   (user_id, application_id, "Withdrawn by the applicant." + (f" Reason: {reason}" if reason else ""), stamp))


# --- lists and tracking (safe for citizens with no applications yet) -----------------


def list_my_applications(db: sqlite3.Connection, user_id: int) -> list[dict]:
    if _applicant_id(db, user_id) is None:
        return []
    return citizen_service.list_applications(db, user_id)


def verified_corrections(db: sqlite3.Connection, user_id: int, application_id: str | None = None) -> list[dict]:
    """Messages a case worker has VERIFIED, for this citizen's own applications. Drafts never appear."""
    applicant_id = _applicant_id(db, user_id)
    if applicant_id is None:
        return []
    sql = ("SELECT c.* FROM correction_requests c JOIN applications a USING (application_id) "
           "WHERE a.applicant_id = ? AND c.status = 'VERIFIED'")
    args: list = [applicant_id]
    if application_id:
        sql, args = sql + " AND c.application_id = ?", args + [application_id]
    return [{"correction_id": r["correction_id"], "application_id": r["application_id"],
             "message": r["final_text"], "verified_on": (r["verified_at"] or "")[:10]}
            for r in db.execute(sql + " ORDER BY c.verified_at DESC, c.correction_id DESC", args)]


def my_messages(db: sqlite3.Connection, user_id: int) -> list[dict]:
    if _applicant_id(db, user_id) is None:
        return []
    messages = citizen_service.list_messages(db, user_id)
    messages += [{"message_id": f"C{c['correction_id']}", "application_id": c["application_id"],
                  "about": "Please correct something", "message": c["message"], "approved_on": c["verified_on"]}
                 for c in verified_corrections(db, user_id)]
    return sorted(messages, key=lambda m: m["approved_on"], reverse=True)


def pending_actions(db: sqlite3.Connection, user_id: int) -> list[dict]:
    """What the citizen still has to do: fixes asked for on submitted applications, and
    drafts that are not yet submitted."""
    actions = []
    for app in list_my_applications(db, user_id):
        if app["application_status"] not in OPEN_STATUSES:
            continue
        for item in citizen_service.get_fix_checklist(db, user_id, app["application_id"])["to_fix"]:
            actions.append({"kind": "fix", "application_id": app["application_id"],
                            "title": item["title"], "detail": item["how_to_fix"] or item["problem"]})
    for c in verified_corrections(db, user_id):
        if any(a["application_id"] == c["application_id"] and a["application_status"] in OPEN_STATUSES
               for a in list_my_applications(db, user_id)):
            actions.append({"kind": "fix", "application_id": c["application_id"],
                            "title": "A case worker asked for a correction", "detail": c["message"]})
    for draft in list_drafts(db, user_id):
        actions.append({"kind": "draft", "draft_id": draft["draft_id"],
                        "title": f"Finish your {draft['scheme_name']} application",
                        "detail": "Saved as a draft. Continue where you stopped."})
    return actions


def application_timeline(db: sqlite3.Connection, user_id: int, application_id: str) -> dict:
    """The tracking view: real stage events as a timeline, plus the configured stages not
    yet reached (labelled as such), pending fixes and the withdraw option."""
    track = citizen_service.track_application(db, user_id, application_id)  # checks ownership
    app = db.execute("SELECT * FROM applications WHERE application_id = ?", (application_id,)).fetchone()
    events = db.execute("SELECT * FROM stage_events WHERE application_id = ? ORDER BY occurred_at, event_id",
                        (application_id,)).fetchall()
    current = {e["event_id"] for e in current_stage_events(events)}
    items = []
    for e in events:
        withdrawn = e["reason_code"] == "APPLICANT_WITHDREW"
        title = ("Withdrawn by you" if withdrawn else
                 f"Moved to {citizen_service.stage_label(e['stage'])}" if e["event_type"] == "STAGE_ENTERED"
                 else f"Update recorded in {citizen_service.stage_label(e['stage'])}")
        items.append({"when": e["occurred_at"][:10], "title": title, "detail": "",
                      "state": "current" if (e["event_id"] in current and e["event_type"] == "STAGE_ENTERED") else "done"})
    reached = {e["stage"] for e in events}
    if app["application_status"] in OPEN_STATUSES:
        for stage in get_scheme_rules(app["scheme_id"])["stages"]:
            if stage not in reached and stage != "REJECTED":
                items.append({"when": "Not reached yet", "title": citizen_service.stage_label(stage),
                              "detail": "A configured stage. Timing is not promised.", "state": ""})
    stage_name, _ = citizen_service._stage_of(db, application_id)
    return {**track, "timeline": items, "scheme_name": citizen_service.scheme_name(app["scheme_id"]),
            "can_withdraw": app["application_status"] in OPEN_STATUSES and stage_name not in TERMINAL_STAGES,
            "to_fix": citizen_service.get_fix_checklist(db, user_id, application_id)["to_fix"],
            "corrections": verified_corrections(db, user_id, application_id)}


# --- the My Applications dashboard ------------------------------------------------------

DRAFT_STEP_FIELDS = (("common", ("mobile", "district", "locality")),
                     ("common", ("annual_household_income", "livelihood_sector")))


def draft_progress(db: sqlite3.Connection, user_id: int, draft: dict) -> dict:
    """How far a draft has got: percent of boxes filled and documents uploaded, and the first
    step that still needs something (so "Continue" opens the right step). Reads only."""
    scheme, form = get_scheme(draft["scheme_id"]), draft["form"]
    steps = [[bool(_clean_text(form[part].get(key))) for key in keys] for part, keys in DRAFT_STEP_FIELDS]
    steps.append([bool(_clean_text(form["scheme"].get(f.key))) for f in scheme.form_fields])
    files = current_files(db, user_id, draft["draft_id"])
    steps.append([rtype in files for rtype in scheme.required_documents])
    filled = sum(sum(s) for s in steps)
    total = sum(len(s) for s in steps) or 1
    first_open = next((i for i, s in enumerate(steps) if not all(s)), len(steps))
    return {"percent": round(100 * filled / total), "resume_step": first_open,
            "documents_uploaded": sum(steps[-1]), "documents_required": len(steps[-1])}


def _open_corrections(db: sqlite3.Connection, user_id: int, application_id: str) -> int:
    """Verified correction requests the citizen has not yet answered (or whose answer was not accepted)."""
    count = 0
    for c in verified_corrections(db, user_id, application_id):
        answered = db.execute("SELECT 1 FROM correction_responses WHERE correction_id = ? AND status IN "
                              "('SUBMITTED', 'ACCEPTED')", (c["correction_id"],)).fetchone()
        count += answered is None
    return count


def _stage_progress(scheme_id: str, stage: str | None) -> int:
    stages = [s for s in get_scheme_rules(scheme_id)["stages"] if s != "REJECTED"]
    if stage in TERMINAL_STAGES:
        return 100
    if stage not in stages:
        return 0
    return round(100 * (stages.index(stage) + 1) / len(stages))


def application_overview(db: sqlite3.Connection, user_id: int) -> list[dict]:
    """One row per draft and per submitted application of this citizen, for the dashboard.

    state is one of DRAFT, CORRECTION_REQUIRED, PENDING_REVIEW, IN_PROGRESS, CLOSED, WITHDRAWN.
    Everything comes from stored records and the Python rules; nothing is inferred by AI.
    """
    from src import document_verification  # imported here: it imports this module
    rows = []
    for d in list_drafts(db, user_id):
        progress = draft_progress(db, user_id, d)
        gate = document_verification.draft_gate(db, user_id, d["draft_id"])
        if gate["blocked"]:
            action = "Replace the document with a problem, then submit."
        elif progress["percent"] < 100:
            action = "Continue where you stopped."
        else:
            action = "Everything is filled in. Review and submit."
        rows.append({"kind": "draft", "id": d["draft_id"], "scheme_name": d["scheme_name"],
                     "state": "DRAFT", "percent": progress["percent"],
                     "resume_step": progress["resume_step"] if progress["percent"] < 100 else 4,
                     "detail": f"Last saved {d['updated_at'][:16].replace('T', ' ')} · "
                               f"{progress['documents_uploaded']} of {progress['documents_required']} documents uploaded",
                     "next_action": action, "blocked_documents": len(gate["blocked"]),
                     "documents_uploaded": progress["documents_uploaded"],
                     "documents_required": progress["documents_required"]})
    for a in list_my_applications(db, user_id):
        app_id, status = a["application_id"], a["application_status"]
        stage, _ = citizen_service._stage_of(db, app_id)
        docs = document_verification.application_document_state(db, app_id)
        corrections = _open_corrections(db, user_id, app_id) if status in OPEN_STATUSES else 0
        fixes = a["open_fixes"] if status in OPEN_STATUSES else 0
        if status == "WITHDRAWN_BY_APPLICANT":
            state, action = "WITHDRAWN", "No action needed. You can apply again for this scheme."
        elif status not in OPEN_STATUSES or stage in TERMINAL_STAGES:
            state, action = "CLOSED", "No action needed. See the tracking page for the outcome."
        elif corrections or fixes:
            state = "CORRECTION_REQUIRED"
            action = (f"{corrections + fixes} thing(s) to correct. Open the application to see what to fix.")
        elif docs["pending"]:
            state = "PENDING_REVIEW"
            action = f"Nothing to do. A case worker is checking {docs['pending']} document(s) by hand."
        else:
            state, action = "IN_PROGRESS", "Nothing to do right now. We will message you if anything is needed."
        rows.append({"kind": "application", "id": app_id, "scheme_name": a["scheme_name"], "state": state,
                     "percent": _stage_progress(a["scheme_id"], stage),
                     "detail": f"Submitted {a['application_date']} · stage: {a['current_stage']}",
                     "next_action": action, "corrections": corrections + fixes,
                     "pending_reviews": docs["pending"]})
    return rows
