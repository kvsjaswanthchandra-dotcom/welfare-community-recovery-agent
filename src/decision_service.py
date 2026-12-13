"""Supervisor backend: pending reviews, escalations, evidence packets and decisions.

A decision is made by a person. The supervisor must give a written reason (10+ characters).
Each decision is stored in supervisor_decisions, which the database refuses to change or delete,
and is audited. AI can brief the supervisor on the evidence, clearly labelled, but it never
decides and nothing here reads an AI output as an instruction.

What a decision does
  RECOVERY_PLAN        approve -> the case's recovery actions become APPROVED; reject -> REJECTED.
  ESCALATION           approve = acknowledged; reject = declined. No application data changes.
  APPLICATION_OUTCOME  approve -> stage COMPLETED and status CLOSED; reject -> stage REJECTED and CLOSED.
  RETURN (any kind)    goes back to the case worker with the reason. Nothing else changes.
"""

import sqlite3
from datetime import datetime

from src import ai_service, case_service, citizen_service
from src.case_service import InvalidInput, KIND_LABEL
from src.citizen_service import AccessDenied
from src.dashboard_data import demo_date

SUPERVISOR = "SUPERVISOR"
MIN_REASON = 10


def require_supervisor(db: sqlite3.Connection, user_id: int) -> None:
    if case_service._role(db, user_id) != SUPERVISOR:
        raise AccessDenied("This is only for the Supervisor role.")


def _rec(db, rec_id: int):
    row = db.execute("SELECT r.*, u.display_name AS author FROM recommendations r "
                     "JOIN users u ON u.user_id = r.created_by_user_id WHERE r.rec_id = ?", (rec_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such recommendation.")
    return row


def _summary_row(db, r) -> dict:
    stage, _ = citizen_service._stage_of(db, r["application_id"])
    top = db.execute("SELECT MIN(priority) FROM issues WHERE application_id = ? AND status IN "
                     "('OPEN', 'AWAITING_VERIFICATION')", (r["application_id"],)).fetchone()[0]
    return {"rec_id": r["rec_id"], "application_id": r["application_id"], "kind": r["kind"],
            "kind_label": KIND_LABEL[r["kind"]], "proposed_outcome": r["proposed_outcome"],
            "summary": r["summary"], "author": r["author"], "submitted": r["created_at"][:10],
            "stage": citizen_service.stage_label(stage), "top_priority": top, "status": r["status"],
            "ai_assisted": r["ai_call_id"] is not None}


def pending_reviews(db: sqlite3.Connection, user_id: int, kind: str | None = None) -> list[dict]:
    require_supervisor(db, user_id)
    sql = ("SELECT r.*, u.display_name AS author FROM recommendations r JOIN users u ON "
           "u.user_id = r.created_by_user_id WHERE r.status = 'SUBMITTED'")
    args: tuple = ()
    if kind:
        sql, args = sql + " AND r.kind = ?", (kind,)
    rows = [_summary_row(db, r) for r in db.execute(sql + " ORDER BY r.created_at, r.rec_id", args)]
    return sorted(rows, key=lambda r: (r["top_priority"] or "P9", r["rec_id"]))


def decided_reviews(db: sqlite3.Connection, user_id: int) -> list[dict]:
    require_supervisor(db, user_id)
    out = []
    for d in db.execute("SELECT d.*, u.display_name AS who FROM supervisor_decisions d JOIN users u ON "
                        "u.user_id = d.supervisor_user_id ORDER BY d.decision_id DESC"):
        r = _rec(db, d["rec_id"])
        out.append({**_summary_row(db, r), "decision": d["decision"], "reason": d["reason"],
                    "decided_by": d["who"], "decided_at": d["decided_at"].replace("T", " ")})
    return out


def review_packet(db: sqlite3.Connection, user_id: int, rec_id: int) -> dict:
    """The evidence the supervisor sees: the proposal, the case file, findings by source, history."""
    require_supervisor(db, user_id)
    rec = _rec(db, rec_id)
    file = case_service.case_file(db, user_id, rec["application_id"])
    by_source: dict[str, dict] = {}
    for f in file["findings"]:
        bucket = by_source.setdefault(f["source"], {"CONFIRMED": 0, "DISMISSED": 0, "PROPOSED": 0})
        bucket[f["review_status"]] += 1
    return {"recommendation": {**dict(rec), "kind_label": KIND_LABEL[rec["kind"]]}, "file": file,
            "finding_counts": by_source, "similar_cases": case_service.similar_cases(db, user_id, rec["application_id"]),
            "verified_corrections": [c for c in file["corrections"] if c["status"] == "VERIFIED"]}


def ai_briefing(db, user_id: int, rec_id: int, client=None):
    require_supervisor(db, user_id)
    rec = _rec(db, rec_id)
    packet = review_packet(db, user_id, rec_id)
    facts = {"recommendation": {"type": rec["kind"], "proposed_outcome": rec["proposed_outcome"],
                                "summary": rec["summary"], "reasons": rec["rationale"],
                                "partly_written_by_ai": rec["ai_call_id"] is not None},
             "case": case_service.case_facts(db, rec["application_id"]),
             "findings_by_source_and_human_review": packet["finding_counts"],
             "notes": [n["body"] for n in packet["file"]["notes"][:5]]}
    return ai_service.draft_text(db, user_id, ai_service.BRIEFING, rec["application_id"], facts, client=client)


def ai_evidence_review(db, user_id: int, rec_id: int, client=None):
    """Supporting and conflicting evidence, unresolved issues, risks and checks still needed. Suggests only."""
    require_supervisor(db, user_id)
    rec = _rec(db, rec_id)
    packet = review_packet(db, user_id, rec_id)
    app_id = rec["application_id"]
    facts = {"recommendation": {"type": rec["kind"], "proposed_outcome": rec["proposed_outcome"],
                                "summary": rec["summary"], "reasons": rec["rationale"]},
             "case": case_service.case_facts(db, app_id),
             "findings": [{"source": f["source"], "code": f["code"], "message": f["message"],
                           "human_review": f["review_status"]} for f in packet["file"]["findings"]],
             "verified_messages_to_citizen": [c["final_text"] for c in packet["verified_corrections"]][:5],
             "citizen_replies": [{"status": r["status"], "outcome_note": (r["outcome_note"] or "")[:200]} for r in db.execute(
                 "SELECT status, outcome_note FROM correction_responses WHERE application_id = ?", (app_id,))],
             "previous_resolved_cases": packet["similar_cases"],
             "notes": [n["body"][:400] for n in packet["file"]["notes"][:6]]}
    return ai_service.draft_text(db, user_id, ai_service.EVIDENCE, app_id, facts, client=client)


def decide(db: sqlite3.Connection, user_id: int, rec_id: int, decision: str, reason: str) -> None:
    """Record a supervisor's decision with its reason, apply its effect, and audit it. One transaction."""
    require_supervisor(db, user_id)
    if decision not in ("APPROVE", "REJECT", "RETURN"):
        raise InvalidInput("Choose approve, reject or return.")
    reason = " ".join((reason or "").split())
    if len(reason) < MIN_REASON:
        raise InvalidInput(f"A reason of at least {MIN_REASON} characters is required.")
    rec = _rec(db, rec_id)
    if rec["status"] != "SUBMITTED":
        raise InvalidInput("This recommendation has already been decided or withdrawn.")
    application_id, kind = rec["application_id"], rec["kind"]
    status = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "RETURN": "RETURNED"}[decision]
    if kind == "APPLICATION_OUTCOME" and decision == "APPROVE" and rec["proposed_outcome"] == "APPROVE":
        from src import document_verification  # no approval while evidence is unreviewed or rejected
        document_verification.require_documents_settled(db, application_id)
    now = datetime.now().isoformat(timespec="seconds")
    stamp = f"{demo_date()}T{datetime.now():%H:%M:%S}"
    with db:
        db.execute("INSERT INTO supervisor_decisions (rec_id, supervisor_user_id, decision, reason, decided_at) "
                   "VALUES (?, ?, ?, ?, ?)", (rec_id, user_id, decision, reason, now))
        db.execute("UPDATE recommendations SET status = ?, decided_at = ? WHERE rec_id = ?", (status, now, rec_id))
        effect = "No application data changed."
        if kind == "RECOVERY_PLAN" and decision in ("APPROVE", "REJECT"):
            cursor = db.execute(
                "UPDATE recovery_actions SET approval_status = ?, reviewed_by_user_id = ?, reviewed_at = ? "
                "WHERE approval_status = 'PENDING' AND issue_id IN (SELECT issue_id FROM issues WHERE "
                "application_id = ? AND status IN ('OPEN', 'AWAITING_VERIFICATION'))",
                (status, user_id, stamp, application_id))
            effect = f"{cursor.rowcount} recovery action(s) marked {status.lower()}."
        elif kind == "APPLICATION_OUTCOME" and decision in ("APPROVE", "REJECT"):
            outcome = rec["proposed_outcome"]
            if decision == "REJECT":  # rejecting the proposal leaves the application as it is
                effect = "The proposal was rejected, so the application was left as it was."
            else:
                stage = "COMPLETED" if outcome == "APPROVE" else "REJECTED"
                db.execute("INSERT INTO stage_events (application_id, recorded_by_user_id, event_type, stage, "
                           "reason_code, occurred_at) VALUES (?, ?, 'STAGE_ENTERED', ?, ?, ?)",
                           (application_id, user_id, stage, f"SUPERVISOR_{outcome}D", stamp))
                db.execute("UPDATE applications SET application_status = 'CLOSED' WHERE application_id = ?",
                           (application_id,))
                effect = f"Application moved to {stage} and closed."
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'SUPERVISOR_DECISION', ?, ?)",
                   (user_id, application_id, f"{decision} {KIND_LABEL[kind].lower()} #{rec_id}. Reason: {reason} "
                    f"Effect: {effect}", now))


def assign_case(db: sqlite3.Connection, user_id: int, application_id: str, case_worker_id: int) -> None:
    require_supervisor(db, user_id)
    case_service._application(db, application_id)
    if case_service._role(db, case_worker_id) != "CASE_WORKER":
        raise InvalidInput("Choose a case worker.")
    now = datetime.now().isoformat(timespec="seconds")
    with db:
        db.execute("INSERT INTO case_assignments (application_id, case_worker_id, assigned_by_user_id, assigned_at) "
                   "VALUES (?, ?, ?, ?) ON CONFLICT(application_id) DO UPDATE SET case_worker_id = excluded.case_worker_id, "
                   "assigned_by_user_id = excluded.assigned_by_user_id, assigned_at = excluded.assigned_at",
                   (application_id, case_worker_id, user_id, now))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'CASE_ASSIGNED', ?, ?)", (user_id, application_id, f"Assigned to user {case_worker_id}.", now))


def case_workers(db: sqlite3.Connection, user_id: int) -> list[dict]:
    require_supervisor(db, user_id)
    return [{"user_id": r["user_id"], "name": r["display_name"]} for r in
            db.execute("SELECT user_id, display_name FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id")]
