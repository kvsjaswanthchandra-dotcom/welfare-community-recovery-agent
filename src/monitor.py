"""Delay check for one application.

Goes in:   its stage events, the scheme rules and the date to check against.
Comes out: a list of (Finding, event_id, recorded_owner).

Days are counted from the latest STAGE_ENTERED event. An overdue stage with no
recorded reason also gives WF_STALL_UNEXPLAINED. Nothing is ever guessed.
The limits are demo values, not official deadlines.
"""

from datetime import date

from src.validation import Finding


def current_stage_events(events: list) -> list:
    """The latest STAGE_ENTERED event and every event recorded after it."""
    ordered = sorted(events, key=lambda e: (e["occurred_at"], e["event_id"]))
    entered = [i for i, e in enumerate(ordered) if e["event_type"] == "STAGE_ENTERED"]
    return ordered[entered[-1]:] if entered else []


def _last_recorded(events: list, column: str) -> str | None:
    values = [e[column] for e in events if e[column]]
    return values[-1] if values else None


def check_delay(events: list, rules: dict, as_of: date) -> list[tuple[Finding, int, str | None]]:
    current = current_stage_events(events)
    if not current:
        return []

    entered = current[0]
    stage = entered["stage"]
    limit = rules["stages"].get(stage, {}).get("max_days")
    if limit is None:
        return []

    entered_on = date.fromisoformat(entered["occurred_at"][:10])
    days = (as_of - entered_on).days
    if days <= limit:
        return []

    owner = _last_recorded(current, "owner")
    reason = _last_recorded(current, "reason_code")
    facts = (f"{stage} was entered on {entered_on}. {days} days have passed, "
             f"{days - limit} over the {limit}-day demo limit.")

    overdue = Finding(
        code="WF_STAGE_OVERDUE", field="current_stage",
        evidence=f"{facts} Recorded owner: {owner or 'UNKNOWN'}. "
                 f"Recorded reason: {reason or 'UNKNOWN'}.",
    )
    results = [(overdue, entered["event_id"], owner)]

    if reason is None:
        unexplained = Finding(
            code="WF_STALL_UNEXPLAINED", field="current_stage",
            evidence=f"{facts} No reason for the delay is recorded.",
        )
        results.append((unexplained, entered["event_id"], owner))

    return results
