"""Read-only figures for the redesigned staff dashboards: weekly trends and recent activity.

Goes in:   an open database connection and the signed-in staff member's user_id.
Comes out: plain lists and dictionaries, built only from stored records.

Every function checks the role first (dashboard_data._visible_applications), so a case worker sees
only the applications assigned to them and a supervisor sees every application. Nothing here
writes to the database, calls AI or invents a number: when nothing is recorded the lists are empty
and the screen says so.
"""

import sqlite3
from datetime import date, datetime, timedelta

from src import dashboard_data as data
from src.citizen_service import stage_label

WEEKS = 8


def _visible(db: sqlite3.Connection, user_id: int) -> set[str] | None:
    return data._visible_applications(db, user_id)[1]


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _today() -> date:
    """The project's demo date when one is set, so trends line up with the sample records."""
    try:
        return datetime.strptime(data.demo_date()[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return date.today()


def _weeks(count: int = WEEKS) -> list[date]:
    last = _week_start(_today())
    return [last - timedelta(weeks=i) for i in range(count - 1, -1, -1)]


def _bucket(when: str | None, weeks: list[date]) -> date | None:
    if not when:
        return None
    try:
        day = datetime.strptime(when[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    start = _week_start(day)
    return start if start in weeks else None


def stage_activity(db: sqlite3.Connection, user_id: int, weeks: int = WEEKS) -> list[dict]:
    """Recorded stage movements per week on the applications this person may see."""
    allowed, span = _visible(db, user_id), _weeks(weeks)
    counts = {w: 0 for w in span}
    for row in db.execute("SELECT application_id, occurred_at FROM stage_events"):
        if allowed is not None and row["application_id"] not in allowed:
            continue
        week = _bucket(row["occurred_at"], span)
        if week:
            counts[week] += 1
    return [{"week": w.strftime("%d %b"), "movements": counts[w]} for w in span]


def decision_trend(db: sqlite3.Connection, user_id: int, weeks: int = WEEKS) -> dict:
    """Supervisor decisions and recovery-action approvals per week (supervisors only)."""
    from src.staff_service import SUPERVISOR, require_role
    require_role(db, user_id, SUPERVISOR)
    span = _weeks(weeks)
    rows = {w: {"week": w.strftime("%d %b"), "Approved": 0, "Rejected": 0, "Returned": 0} for w in span}
    totals = {"Approved": 0, "Rejected": 0, "Returned": 0}
    word = {"APPROVE": "Approved", "REJECT": "Rejected", "RETURN": "Returned"}
    for d in db.execute("SELECT decision, decided_at FROM supervisor_decisions"):
        name = word.get(d["decision"])
        if not name:
            continue
        totals[name] += 1
        week = _bucket(d["decided_at"], span)
        if week:
            rows[week][name] += 1
    actions = {"APPROVED": 0, "REJECTED": 0, "PENDING": 0}
    for r in db.execute("SELECT approval_status, COUNT(*) AS n FROM recovery_actions GROUP BY approval_status"):
        actions[r["approval_status"]] = r["n"]
    return {"weeks": [rows[w] for w in span], "totals": totals, "actions": actions,
            "decided": sum(totals.values())}


def recent_activity(db: sqlite3.Connection, user_id: int, limit: int = 6) -> list[dict]:
    """The latest recorded stage movements on the applications this person may see."""
    allowed = _visible(db, user_id)
    out = []
    for row in db.execute("SELECT application_id, stage, owner, occurred_at FROM stage_events "
                          "ORDER BY occurred_at DESC, event_id DESC"):
        if allowed is not None and row["application_id"] not in allowed:
            continue
        out.append({"application_id": row["application_id"], "stage": stage_label(row["stage"]),
                    "owner": row["owner"] or data.NOT_RECORDED, "when": row["occurred_at"][:10]})
        if len(out) >= limit:
            break
    return out


def stage_pipeline(db: sqlite3.Connection, user_id: int) -> list[dict]:
    """How many visible applications sit in each stage right now, in workflow order."""
    from src.monitor import current_stage_events
    allowed = _visible(db, user_id)
    events = data._group(db.execute("SELECT * FROM stage_events").fetchall(), "application_id")
    counts: dict[str, int] = {}
    for row in db.execute("SELECT application_id FROM applications"):
        app_id = row["application_id"]
        if allowed is not None and app_id not in allowed:
            continue
        current = current_stage_events(events.get(app_id, []))
        stage = current[0]["stage"] if current else "UNKNOWN"
        counts[stage] = counts.get(stage, 0) + 1
    order = {name: i for i, name in enumerate(data.stage_options())}
    return [{"stage": stage_label(s), "applications": n}
            for s, n in sorted(counts.items(), key=lambda kv: order.get(kv[0], 99))]
