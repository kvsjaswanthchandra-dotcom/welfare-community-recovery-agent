"""Case Worker backend: assigned queue, case file, notes, previous cases, corrections, recommendations.

Every function takes the signed-in user_id and checks the role in the database first.
A case worker may read and change only applications assigned to them. Claiming an
unassigned application assigns it to the claimant (one assignee at a time).
Security phase 1: before a case is claimed or assigned, a case worker sees only the masked
summary from unassigned_summary() (the same facts as the queue). The full case file, the
citizen's submitted details and the original documents open only after assignment. The rules
live in src/authz.py; opening a case file and every refusal are written to audit_log.

Who decides what in this file
  * Python: the queue, the case file, the retrieval of previous resolved cases.
  * AI (optional, labelled): a case summary, a similar-case summary, a recommendation draft and
    a correction draft. They are stored only after a person has edited and saved them.
  * Human: notes, verifying a correction message, and submitting a recommendation. Nothing is
    sent to a citizen until a case worker has verified the exact wording.
"""

import json
import sqlite3
from datetime import datetime

from src import ai_service, authz, citizen_service, dashboard_data as data
from src.citizen_service import AccessDenied
from src.dashboard_data import OPEN_STATUSES, issue_title
from src.schemes import get_scheme_rules

CASE_WORKER, SUPERVISOR = "CASE_WORKER", "SUPERVISOR"
MIN_TEXT = 10
REC_KINDS = ("RECOVERY_PLAN", "ESCALATION", "APPLICATION_OUTCOME")
KIND_LABEL = {"RECOVERY_PLAN": "Recovery plan", "ESCALATION": "Escalation",
              "APPLICATION_OUTCOME": "Application outcome"}


class InvalidInput(ValueError):
    pass


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _role(db: sqlite3.Connection, user_id: int) -> str | None:
    row = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return row["role"] if row else None


def require_case_worker(db: sqlite3.Connection, user_id: int) -> None:
    if _role(db, user_id) != CASE_WORKER:
        raise AccessDenied("This is only for the Case Worker role.")


def _application(db: sqlite3.Connection, application_id: str):
    row = db.execute("SELECT * FROM applications WHERE application_id = ?", (application_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such application.")
    return row


def assignee(db: sqlite3.Connection, application_id: str) -> int | None:
    """The case worker responsible: an explicit assignment, else the one holding its recovery actions."""
    row = db.execute("SELECT case_worker_id FROM case_assignments WHERE application_id = ?",
                     (application_id,)).fetchone()
    if row:
        return row["case_worker_id"]
    row = db.execute(
        "SELECT r.assigned_to_user_id FROM recovery_actions r JOIN issues i USING (issue_id) "
        "JOIN users u ON u.user_id = r.assigned_to_user_id AND u.role = 'CASE_WORKER' "
        "WHERE i.application_id = ? "
        "ORDER BY r.action_id LIMIT 1", (application_id,)).fetchone()
    return row[0] if row else None


def require_assigned(db: sqlite3.Connection, user_id: int, application_id: str) -> None:
    require_case_worker(db, user_id)
    _application(db, application_id)
    if assignee(db, application_id) != user_id:
        raise AccessDenied("This application is not assigned to you.")


# --- queue ----------------------------------------------------------------------------


def _row(db, app) -> dict:
    stage, entered = citizen_service._stage_of(db, app["application_id"])
    issues = db.execute("SELECT priority FROM issues WHERE application_id = ? AND status IN ('OPEN', "
                        "'AWAITING_VERIFICATION') ORDER BY priority", (app["application_id"],)).fetchall()
    waiting = db.execute("SELECT kind FROM recommendations WHERE application_id = ? AND status = 'SUBMITTED'",
                         (app["application_id"],)).fetchall()
    return {"application_id": app["application_id"], "scheme": citizen_service.scheme_name(app["scheme_id"]),
            "stage": citizen_service.stage_label(stage), "stage_entered": entered,
            "open_issues": len(issues), "top_priority": issues[0]["priority"] if issues else None,
            "status": app["application_status"], "applicant": data.mask_name(db.execute(
                "SELECT name FROM applicants WHERE applicant_id = ?", (app["applicant_id"],)).fetchone()[0]),
            "waiting_for_supervisor": [KIND_LABEL[r["kind"]] for r in waiting]}


def queue(db: sqlite3.Connection, user_id: int) -> dict:
    """{"mine": [...], "unassigned": [...]}: open applications only, most urgent first."""
    require_case_worker(db, user_id)
    mine, unassigned = [], []
    for app in db.execute("SELECT * FROM applications WHERE application_status IN ('SUBMITTED', 'ACTIVE') "
                          "ORDER BY application_id"):
        owner = assignee(db, app["application_id"])
        if owner == user_id:
            mine.append(_row(db, app))
        elif owner is None:
            row = _row(db, app)
            has_submission = db.execute("SELECT 1 FROM application_details WHERE application_id = ?",
                                        (app["application_id"],)).fetchone()
            row["new_submission"] = bool(has_submission)
            if row["open_issues"] or has_submission:
                unassigned.append(row)
    key = lambda r: (r["top_priority"] or "P9", r["application_id"])  # noqa: E731
    # Applications freshly submitted through the portal come first: nobody has looked at them yet.
    fresh = lambda r: (not r.get("new_submission"), *key(r))  # noqa: E731
    return {"mine": sorted(mine, key=key), "unassigned": sorted(unassigned, key=fresh)}


def claim(db: sqlite3.Connection, user_id: int, application_id: str) -> None:
    require_case_worker(db, user_id)
    _application(db, application_id)
    if assignee(db, application_id) is not None:
        raise AccessDenied("This application already has a case worker.")
    now = _now()
    try:
        with db:
            db.execute("INSERT INTO case_assignments (application_id, case_worker_id, assigned_by_user_id, "
                       "assigned_at) VALUES (?, ?, ?, ?)", (application_id, user_id, user_id, now))
            db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                       "(?, ?, 'CASE_CLAIMED', 'Case worker took this application.', ?)", (user_id, application_id, now))
    except sqlite3.IntegrityError:  # another case worker took it at the same moment
        raise AccessDenied("This application already has a case worker.")


def unassigned_summary(db: sqlite3.Connection, user_id: int, application_id: str) -> dict:
    """The masked summary a case worker may see BEFORE taking a case: the same facts as the queue
    (masked applicant name, scheme, stage, issue count and priority). No contact details, profile,
    submitted form or documents."""
    require_case_worker(db, user_id)
    app = _application(db, application_id)
    owner = assignee(db, application_id)
    if owner is not None and owner != user_id:
        raise authz.deny(db, user_id, "This application is assigned to another case worker.",
                         f"summary of {application_id} assigned to another case worker", application_id)
    row = _row(db, app)
    row["new_submission"] = db.execute("SELECT 1 FROM application_details WHERE application_id = ?",
                                       (application_id,)).fetchone() is not None
    row["files_submitted"] = db.execute("SELECT COUNT(*) FROM uploaded_files WHERE application_id = ? "
                                        "AND status = 'UPLOADED'", (application_id,)).fetchone()[0]
    row["assigned_to_me"] = owner == user_id
    return row


# --- the case file ---------------------------------------------------------------------


def _staff_read_check(db, user_id, application_id) -> str:
    """Full case-file access: a supervisor, or the case worker the application is assigned to.
    An unassigned application is refused for case workers (they get unassigned_summary instead)."""
    return authz.require_case_file(db, user_id, application_id)


def case_file(db: sqlite3.Connection, user_id: int, application_id: str) -> dict:
    """Everything a case worker or supervisor needs, with each part labelled by its source."""
    _staff_read_check(db, user_id, application_id)
    authz.record_case_file_opened(db, user_id, application_id)
    case = data._load_case(db, application_id)
    files = [dict(r) for r in db.execute(
        "SELECT f.file_id, f.required_type, f.original_name, f.mime_type, f.size_bytes, f.uploaded_at, "
        "f.document_id FROM uploaded_files f WHERE f.application_id = ? AND f.status = 'UPLOADED' "
        "ORDER BY f.file_id", (application_id,))]
    findings = [dict(r) for r in db.execute(
        "SELECT * FROM document_findings WHERE application_id = ? ORDER BY finding_id", (application_id,))]
    details = db.execute("SELECT snapshot_json, submitted_at FROM application_details WHERE application_id = ?",
                         (application_id,)).fetchone()
    return {
        "case": case, "owner_id": assignee(db, application_id), "files": files, "findings": findings,
        "submitted": ({**json.loads(details["snapshot_json"]), "submitted_at": details["submitted_at"]}
                      if details else None),
        "notes": notes(db, user_id, application_id),
        "corrections": corrections(db, user_id, application_id),
        "recommendations": recommendations(db, user_id, application_id),
    }


# --- notes -----------------------------------------------------------------------------


def _text(value: str, what: str, limit: int = 2000) -> str:
    text = " ".join((value or "").split())
    if len(text) < MIN_TEXT:
        raise InvalidInput(f"{what} needs at least {MIN_TEXT} characters.")
    return text[:limit]


def add_note(db: sqlite3.Connection, user_id: int, application_id: str, body: str,
             kind: str = "INVESTIGATION", ai_call_id: int | None = None) -> int:
    require_assigned(db, user_id, application_id)
    if kind not in ("INVESTIGATION", "NOTE"):
        raise InvalidInput("Unknown note type.")
    text = _text(body, "A note")
    now = _now()
    with db:
        note_id = db.execute("INSERT INTO case_notes (application_id, author_user_id, kind, body, ai_call_id, "
                             "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                             (application_id, user_id, kind, text, ai_call_id, now)).lastrowid
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'CASE_NOTE_ADDED', ?, ?)", (user_id, application_id, f"{kind.title()} note {note_id}.", now))
    return note_id


def notes(db: sqlite3.Connection, user_id: int, application_id: str) -> list[dict]:
    _staff_read_check(db, user_id, application_id)
    return [{"note_id": r["note_id"], "kind": r["kind"], "body": r["body"], "author": r["display_name"],
             "created_at": r["created_at"], "started_as_ai_draft": r["ai_call_id"] is not None}
            for r in db.execute("SELECT n.*, u.display_name FROM case_notes n JOIN users u ON u.user_id = n.author_user_id "
                                "WHERE n.application_id = ? ORDER BY n.note_id DESC", (application_id,))]


# --- issue verification (human) ------------------------------------------------------------

ISSUE_OUTCOMES = {"RESOLVE": "RESOLVED", "WAIVE": "WAIVED", "REOPEN": "OPEN"}
ISSUE_EVENTS = ("ISSUE_AWAITING_VERIFICATION", "ISSUE_VERIFIED_RESOLVED", "ISSUE_WAIVED",
                "ISSUE_REOPENED", "ISSUE_RESOLVED")


def _still_detected(db: sqlite3.Connection, issue) -> bool:
    """True if the Python checks still find this exact problem today."""
    from src.issue_service import detect  # local import: issue_service is the rule engine
    today = datetime.fromisoformat(data.demo_date()).date()
    key = (issue["issue_code"], issue["field"], issue["document_id"], issue["event_id"])
    return any((p["issue_code"], p["field"], p["document_id"], p["event_id"]) == key
               for p in detect(db, issue["application_id"], today))


def verify_issue(db: sqlite3.Connection, user_id: int, issue_id: int, outcome: str, note: str) -> str:
    """Case worker records what happened to one issue. Returns the new status.

    RESOLVE  the fix is checked and correct. Refused while Python still finds the problem.
    WAIVE    the issue does not need fixing, with a reason. A P1 issue cannot be waived by a
             case worker: it must go to the supervisor as an escalation.
    REOPEN   a fix waiting for verification is not good enough; the issue is open again.
    """
    row = db.execute("SELECT * FROM issues WHERE issue_id = ?", (issue_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such issue.")
    require_assigned(db, user_id, row["application_id"])
    if outcome not in ISSUE_OUTCOMES:
        raise InvalidInput("Choose resolve, waive or reopen.")
    text = _text(note, "The reason", 1000)
    status = row["status"]
    if outcome == "REOPEN" and status != "AWAITING_VERIFICATION":
        raise InvalidInput("Only an issue waiting for verification can be reopened.")
    if outcome in ("RESOLVE", "WAIVE") and status not in OPEN_STATUSES:
        raise InvalidInput("This issue is already closed.")
    if outcome == "RESOLVE" and _still_detected(db, row):
        raise InvalidInput("The Python checks still find this problem, so it cannot be marked resolved. "
                           "Ask the citizen for a correction, or waive it with a reason.")
    if outcome == "WAIVE" and row["priority"] == "P1":
        raise InvalidInput("A P1 issue cannot be waived by a case worker. Send an escalation to the supervisor.")
    new_status = ISSUE_OUTCOMES[outcome]
    event = {"RESOLVE": "ISSUE_VERIFIED_RESOLVED", "WAIVE": "ISSUE_WAIVED", "REOPEN": "ISSUE_REOPENED"}[outcome]
    now = _now()
    with db:
        if new_status == "OPEN":
            db.execute("UPDATE issues SET status = 'OPEN', resolved_at = NULL WHERE issue_id = ?", (issue_id,))
        else:
            db.execute("UPDATE issues SET status = ?, resolved_at = ? WHERE issue_id = ?", (new_status, now, issue_id))
            db.execute("UPDATE recovery_actions SET completed_at = ? WHERE issue_id = ? AND completed_at IS NULL",
                       (now, issue_id))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, ?, ?, ?)",
                   (user_id, row["application_id"], event,
                    f"Issue {issue_id} ({row['issue_code']}) moved from {status} to {new_status}. Reason: {text}", now))
    return new_status


def issue_history(db: sqlite3.Connection, user_id: int, application_id: str) -> list[dict]:
    """Every recorded change of an issue's status on this application, newest first."""
    _staff_read_check(db, user_id, application_id)
    marks = ",".join("?" for _ in ISSUE_EVENTS)
    return [{"when": r["created_at"].replace("T", " ")[:16], "by": r["display_name"] or "System (Python checks)",
             "event": r["event_type"], "details": r["details"]}
            for r in db.execute(
                "SELECT a.*, u.display_name FROM audit_log a LEFT JOIN users u ON u.user_id = a.user_id "
                f"WHERE a.application_id = ? AND a.event_type IN ({marks}) ORDER BY a.audit_id DESC",
                (application_id, *ISSUE_EVENTS))]


# --- previous resolved cases (Python retrieval) -----------------------------------------


def similar_cases(db: sqlite3.Connection, user_id: int, application_id: str, limit: int = 5) -> list[dict]:
    """Resolved issues with the same code on OTHER applications, with how they were fixed.

    A plain database lookup. Nothing is generated. If no earlier case exists, the list is empty.
    """
    _staff_read_check(db, user_id, application_id)
    codes = [r[0] for r in db.execute("SELECT DISTINCT issue_code FROM issues WHERE application_id = ? "
                                      "AND status IN ('OPEN', 'AWAITING_VERIFICATION', 'RESOLVED')",
                                      (application_id,))]
    found: list[dict] = []
    for code in codes:
        for r in db.execute(
                "SELECT i.application_id, i.issue_code, i.detected_at, i.resolved_at, a.scheme_id, "
                "(SELECT r.action_type || ': ' || r.description FROM recovery_actions r WHERE r.issue_id = i.issue_id "
                " ORDER BY r.action_id LIMIT 1) AS action "
                "FROM issues i JOIN applications a USING (application_id) "
                "WHERE i.issue_code = ? AND i.status = 'RESOLVED' AND i.application_id <> ? "
                "ORDER BY i.resolved_at DESC LIMIT ?", (code, application_id, limit)):
            days = (datetime.fromisoformat(r["resolved_at"]) - datetime.fromisoformat(r["detected_at"])).days \
                if r["resolved_at"] else None
            found.append({"application_id": r["application_id"], "issue_code": code,
                          "issue": issue_title(code), "resolved_on": (r["resolved_at"] or "")[:10],
                          "days_to_resolve": days, "how_it_was_handled": r["action"] or "Not recorded",
                          "scheme": citizen_service.scheme_name(r["scheme_id"])})
    return found


# --- AI help (labelled, optional) ---------------------------------------------------------


def case_facts(db: sqlite3.Connection, application_id: str) -> dict:
    """Recorded facts only, with no names or contact details. This is all the AI sees."""
    case = data._load_case(db, application_id)
    app = case["application"]
    stage, entered = citizen_service._stage_of(db, application_id)
    return {
        "scheme": citizen_service.scheme_name(app["scheme_id"]), "stage": stage, "in_stage_since": entered,
        "status": app["application_status"],
        "issues": [{"code": i["code"], "title": i["title"], "priority": i["priority"], "owner": i["owner"],
                    "status": i["status"], "evidence": i["evidence"]} for i in case["issues"]],
        "stage_events": [{"stage": e["stage"], "owner": e["owner"], "reason": e["reason"], "when": e["when"]}
                         for e in case["events"]],
        "documents": [{"required": d["required_type"], "provided": d["provided_type"], "status": d["status"],
                       "result": d["validation"]} for d in case["documents"]],
        "document_findings": [{"source": f["source"], "code": f["code"], "message": f["message"],
                               "human_review": f["review_status"]} for f in db.execute(
            "SELECT source, code, message, review_status FROM document_findings WHERE application_id = ?",
            (application_id,))],
        "notes_count": db.execute("SELECT COUNT(*) FROM case_notes WHERE application_id = ?",
                                  (application_id,)).fetchone()[0],
    }


def ai_case_summary(db, user_id: int, application_id: str, client=None):
    require_assigned(db, user_id, application_id)
    return ai_service.draft_text(db, user_id, ai_service.CASE_SUMMARY, application_id,
                                 case_facts(db, application_id), client=client)


def ai_similar_summary(db, user_id: int, application_id: str, client=None):
    """Summarise previously resolved cases. With none found, no AI call is made."""
    require_assigned(db, user_id, application_id)
    cases = similar_cases(db, user_id, application_id)
    if not cases:
        return None
    return ai_service.draft_text(db, user_id, ai_service.SIMILAR, application_id,
                                 {"current_issues": case_facts(db, application_id)["issues"],
                                  "previous_cases": cases},
                                 allowed_case_ids=tuple(c["application_id"] for c in cases), client=client)


def ai_recommendation_draft(db, user_id: int, application_id: str, client=None):
    require_assigned(db, user_id, application_id)
    return ai_service.draft_text(db, user_id, ai_service.RECOMMEND, application_id,
                                 {**case_facts(db, application_id), "previous_cases": similar_cases(db, user_id, application_id)},
                                 client=client)


def ai_ocr_review(db, user_id: int, application_id: str, file_id: int, client=None):
    """Ask the AI to compare one file's OCR text with the application details. Needs an analysis first."""
    from src import document_intelligence as di
    require_assigned(db, user_id, application_id)
    row = db.execute("SELECT application_id, required_type FROM uploaded_files WHERE file_id = ?", (file_id,)).fetchone()
    if row is None or row["application_id"] != application_id:
        raise AccessDenied("That file belongs to another application.")
    analysis = di.latest_analysis(db, user_id, file_id)
    if analysis is None or not analysis["ocr"]["text"]:
        raise InvalidInput("Run 'Analyse this document' first. There is no OCR text to review yet.")
    applicant = db.execute("SELECT p.name FROM applications a JOIN applicants p USING (applicant_id) "
                           "WHERE a.application_id = ?", (application_id,)).fetchone()["name"]
    facts = {"document_type_required": row["required_type"],
             "applicant_name_on_application": applicant,
             "declared_by_citizen": analysis["declared"],
             "ocr_status": analysis["ocr"]["status"], "ocr_confidence": analysis["ocr"]["confidence"],
             "ocr_text": analysis["ocr"]["text"][:3000],
             "python_read_from_text": analysis["fields"],
             "python_and_ocr_findings": [{"code": f["code"], "message": f["message"]} for f in analysis["findings"]
                                         if f["source"] in ("PYTHON", "OCR")]}
    logged = {"file_id": file_id, "ocr_text_characters": len(analysis["ocr"]["text"]),
              "note": "OCR text and names are sent to the model but not stored in this log."}
    return ai_service.draft_text(db, user_id, ai_service.OCR_REVIEW, application_id, facts, client=client, log_facts=logged)


def _history_facts(db, user_id: int, application_id: str) -> dict:
    return {**case_facts(db, application_id),
            "notes": [{"when": n["created_at"][:10], "text": n["body"][:400]} for n in notes(db, user_id, application_id)][:10],
            "messages_to_citizen": [{"status": c["status"], "text": (c["final_text"] or c["draft_text"])[:300]}
                                    for c in corrections(db, user_id, application_id)][:6],
            "citizen_replies": [{"document": r["required_type"], "status": r["status"], "outcome_note": (r["outcome_note"] or "")[:200]}
                                for r in db.execute("SELECT f.required_type, r.status, r.outcome_note FROM correction_responses r "
                                                    "JOIN uploaded_files f USING (file_id) WHERE r.application_id = ?",
                                                    (application_id,))],
            "recent_audit": [{"event": r["event_type"], "when": r["created_at"][:10]} for r in db.execute(
                "SELECT event_type, created_at FROM audit_log WHERE application_id = ? ORDER BY audit_id DESC LIMIT 12",
                (application_id,))]}


def ai_history_summary(db, user_id: int, application_id: str, client=None):
    require_assigned(db, user_id, application_id)
    return ai_service.draft_text(db, user_id, ai_service.HISTORY, application_id,
                                 _history_facts(db, user_id, application_id), client=client)


def ai_escalation_summary(db, user_id: int, application_id: str, client=None):
    require_assigned(db, user_id, application_id)
    facts = {**_history_facts(db, user_id, application_id),
             "previous_cases": similar_cases(db, user_id, application_id)}
    return ai_service.draft_text(db, user_id, ai_service.ESCALATION, application_id, facts, client=client)


# --- correction messages to the citizen --------------------------------------------------


def corrections(db: sqlite3.Connection, user_id: int, application_id: str) -> list[dict]:
    _staff_read_check(db, user_id, application_id)
    return [dict(r) for r in db.execute(
        "SELECT * FROM correction_requests WHERE application_id = ? ORDER BY correction_id DESC", (application_id,))]


def draft_correction(db: sqlite3.Connection, user_id: int, application_id: str, text: str,
                     finding_id: int | None = None, ai_call_id: int | None = None) -> int:
    """Save a draft message for the citizen. It is NOT visible to the citizen until verified."""
    require_assigned(db, user_id, application_id)
    body = _text(text, "The message", 1500)
    if finding_id is not None and not db.execute("SELECT 1 FROM document_findings WHERE finding_id = ? "
                                                  "AND application_id = ?", (finding_id, application_id)).fetchone():
        raise AccessDenied("That finding belongs to another application.")
    now = _now()
    with db:
        return db.execute("INSERT INTO correction_requests (application_id, finding_id, drafted_by_user_id, "
                          "draft_text, ai_call_id, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                          (application_id, finding_id, user_id, body, ai_call_id, now)).lastrowid


def _own_correction(db, user_id, correction_id):
    row = db.execute("SELECT * FROM correction_requests WHERE correction_id = ?", (correction_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such message.")
    require_assigned(db, user_id, row["application_id"])
    return row


def edit_correction(db, user_id: int, correction_id: int, text: str) -> None:
    row = _own_correction(db, user_id, correction_id)
    if row["status"] != "DRAFT":
        raise InvalidInput("Only a draft can be edited.")
    with db:
        db.execute("UPDATE correction_requests SET draft_text = ? WHERE correction_id = ?",
                   (_text(text, "The message", 1500), correction_id))


def verify_correction(db, user_id: int, correction_id: int, final_text: str) -> None:
    """The human verification step. After this the citizen can see the message."""
    row = _own_correction(db, user_id, correction_id)
    if row["status"] != "DRAFT":
        raise InvalidInput("Only a draft can be verified.")
    text = _text(final_text, "The message", 1500)
    now = _now()
    with db:
        db.execute("UPDATE correction_requests SET status = 'VERIFIED', final_text = ?, verified_by_user_id = ?, "
                   "verified_at = ? WHERE correction_id = ?", (text, user_id, now, correction_id))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'CORRECTION_VERIFIED', ?, ?)",
                   (user_id, row["application_id"], f"Correction message {correction_id} verified and shown to the citizen.", now))


def withdraw_correction(db, user_id: int, correction_id: int) -> None:
    row = _own_correction(db, user_id, correction_id)
    if row["status"] == "WITHDRAWN":
        return
    with db:
        db.execute("UPDATE correction_requests SET status = 'WITHDRAWN' WHERE correction_id = ?", (correction_id,))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'CORRECTION_WITHDRAWN', ?, ?)", (user_id, row["application_id"], f"Message {correction_id} withdrawn.", _now()))


# --- recommendations for the supervisor ----------------------------------------------------


def recommendations(db: sqlite3.Connection, user_id: int, application_id: str) -> list[dict]:
    _staff_read_check(db, user_id, application_id)
    out = []
    for r in db.execute("SELECT * FROM recommendations WHERE application_id = ? ORDER BY rec_id DESC", (application_id,)):
        decision = db.execute("SELECT d.*, u.display_name FROM supervisor_decisions d JOIN users u ON "
                              "u.user_id = d.supervisor_user_id WHERE d.rec_id = ?", (r["rec_id"],)).fetchone()
        out.append({**dict(r), "kind_label": KIND_LABEL[r["kind"]],
                    "decision": dict(decision) if decision else None})
    return out


def submit_recommendation(db: sqlite3.Connection, user_id: int, application_id: str, kind: str,
                          summary: str, rationale: str, proposed_outcome: str | None = None,
                          ai_call_id: int | None = None) -> int:
    """Send a proposal to the supervisor. It decides nothing by itself."""
    require_assigned(db, user_id, application_id)
    if kind not in REC_KINDS:
        raise InvalidInput("Unknown recommendation type.")
    if kind == "APPLICATION_OUTCOME" and proposed_outcome not in ("APPROVE", "REJECT"):
        raise InvalidInput("Choose the outcome you propose: approve or reject.")
    if kind != "APPLICATION_OUTCOME":
        proposed_outcome = None
    summary, rationale = _text(summary, "The summary", 400), _text(rationale, "The reasons", 3000)
    if kind == "APPLICATION_OUTCOME" and _application(db, application_id)["application_status"] not in ("SUBMITTED", "ACTIVE"):
        raise InvalidInput("Only an open application can have an outcome proposed.")
    if kind == "APPLICATION_OUTCOME" and proposed_outcome == "APPROVE":
        from src import document_verification  # uncertain evidence is never silently accepted
        document_verification.require_documents_settled(db, application_id)
    now = _now()
    try:
        with db:
            rec_id = db.execute("INSERT INTO recommendations (application_id, kind, proposed_outcome, summary, "
                                "rationale, created_by_user_id, ai_call_id, created_at) VALUES (?,?,?,?,?,?,?,?)",
                                (application_id, kind, proposed_outcome, summary, rationale, user_id, ai_call_id, now)).lastrowid
            db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                       "(?, ?, 'RECOMMENDATION_SUBMITTED', ?, ?)",
                       (user_id, application_id, f"{KIND_LABEL[kind]} sent to the supervisor (#{rec_id}).", now))
    except sqlite3.IntegrityError:
        raise InvalidInput(f"A {KIND_LABEL[kind].lower()} is already waiting for the supervisor.")
    return rec_id


def withdraw_recommendation(db, user_id: int, rec_id: int) -> None:
    row = db.execute("SELECT * FROM recommendations WHERE rec_id = ?", (rec_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such recommendation.")
    require_assigned(db, user_id, row["application_id"])
    if row["status"] != "SUBMITTED":
        raise InvalidInput("Only a waiting recommendation can be withdrawn.")
    with db:
        db.execute("UPDATE recommendations SET status = 'WITHDRAWN', decided_at = ? WHERE rec_id = ?", (_now(), rec_id))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'RECOMMENDATION_WITHDRAWN', ?, ?)", (user_id, row["application_id"], f"#{rec_id} withdrawn.", _now()))
