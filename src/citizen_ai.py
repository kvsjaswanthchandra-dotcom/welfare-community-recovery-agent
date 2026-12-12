"""AI help for citizens: explain document problems, summarise progress, say what to do next.

Only the citizen's own recorded facts are sent (never other people's data, never staff-only
evidence). The AI only explains. It cannot change anything or tell a citizen a decision.
"""

import sqlite3

from src import ai_service, application_service as apps, citizen_service as cs

DOCS, PROGRESS = "documents", "progress"


def _facts(db: sqlite3.Connection, user_id: int, application_id: str) -> dict:
    track = cs.track_application(db, user_id, application_id)  # raises AccessDenied for someone else's application
    checklist = cs.get_fix_checklist(db, user_id, application_id)
    return {
        "scheme": cs.scheme_name(db.execute("SELECT scheme_id FROM applications WHERE application_id = ?",
                                            (application_id,)).fetchone()["scheme_id"]),
        "current_stage": track["current_stage"], "application_status": track["application_status"],
        "history": [{k: h[k] for k in h if k in ("when", "event", "stage", "note", "text", "date")}
                    for h in track["history"]][:10],
        "problems_to_fix": [{"item": i["item"] or i["title"], "problem": i["problem"], "how_to_fix": i["how_to_fix"]}
                            for i in checklist["to_fix"]],
        "already_fixed": [i["title"] for i in checklist["fixed"]],
        "messages_from_case_worker": [m["message"] for m in apps.verified_corrections(db, user_id, application_id)][:4],
    }


def help_me(db: sqlite3.Connection, user_id: int, application_id: str, task: str, client=None):
    """task is DOCS (what is wrong with my documents and how to fix it) or PROGRESS (where am I, what next)."""
    purpose = {DOCS: ai_service.CITIZEN_DOCS, PROGRESS: ai_service.CITIZEN_PROGRESS}[task]
    return ai_service.draft_text(db, user_id, purpose, application_id, _facts(db, user_id, application_id), client=client)
