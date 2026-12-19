"""Builders shared by the security phase 1 tests. All data is synthetic."""

from src import application_service as apps, document_verification as dv
from tests import doc_samples as samples
from tests.portal_helpers import new_citizen, ready_farm_draft

INCOME = samples.text_pdf(["INCOME CERTIFICATE (SYNTHETIC)", "Name: Priya Test", "Annual income: INR 150000",
                           "Date of issue: 01/10/2026"])


def case_workers(db) -> list[int]:
    return [r[0] for r in db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id")]


def supervisor(db) -> int:
    return db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR' ORDER BY user_id").fetchone()[0]


def submitted_application(db, name="Priya Test", login="9111111111") -> dict:
    """A citizen with a submitted DEMO-FARM application and three scanned files. Nobody has taken it."""
    citizen = new_citizen(db, name=name, login=login)["user_id"]
    draft_id = ready_farm_draft(db, citizen, upload=False)
    for rtype, data in (("IDENTITY_PROOF", samples.identity_card(name)), ("INCOME_CERTIFICATE", INCOME),
                        ("LAND_RECORD", samples.land_record(name))):
        dv.upload_and_scan(db, citizen, draft_id, rtype, f"{rtype.lower()}.pdf", data, use_ai=False)
    application_id = apps.submit_draft(db, citizen, draft_id)
    files = [r[0] for r in db.execute("SELECT file_id FROM uploaded_files WHERE application_id = ? "
                                      "AND status = 'UPLOADED' ORDER BY file_id", (application_id,))]
    return {"citizen": citizen, "draft_id": draft_id, "application_id": application_id, "files": files}


def audit_events(db, event_type: str, user_id: int | None = None) -> list[str]:
    sql, args = "SELECT details FROM audit_log WHERE event_type = ?", [event_type]
    if user_id is not None:
        sql, args = sql + " AND user_id = ?", args + [user_id]
    return [r[0] for r in db.execute(sql + " ORDER BY audit_id", args)]
