"""Deterministic eligibility screening. Python decides. AI may only explain the result.

Goes in:   a scheme ID, the citizen's saved profile and their screening answers.
Comes out: one result per configured criterion (satisfied, not satisfied or unknown) and
           one overall, PRELIMINARY outcome.

Every rule comes from data/config/schemes.json. Nothing about a scheme is written here.
A missing answer, or "Not sure", is UNKNOWN. This module never guesses.
The outcome is a preliminary screening. It is not an approval or a rejection: a person
reviews every submitted application.
All schemes and criteria are fictional demonstration assumptions.
"""

import json
import sqlite3
from datetime import date, datetime

from src import profile_service
from src.dashboard_data import demo_date
from src.schemes import Criterion, Scheme, SchemeConfig, get_scheme, load_scheme_config

SATISFIED, NOT_SATISFIED, UNKNOWN = "SATISFIED", "NOT_SATISFIED", "UNKNOWN"
PRELIMINARY_SATISFIED, NOT_MET, MORE_INFO = "PRELIMINARY_SATISFIED", "NOT_SATISFIED", "MORE_INFO"

OUTCOME_TEXT = {
    PRELIMINARY_SATISFIED: "Preliminary criteria appear satisfied",
    NOT_MET: "Some configured criteria are not satisfied",
    MORE_INFO: "More information required",
}
OUTCOME_NOTE = {
    PRELIMINARY_SATISFIED: "This is a screening result only. A person reviews every submitted application.",
    NOT_MET: "You may still continue to apply. This is not a rejection: it only shows which "
             "configured demonstration criteria were not met. A person reviews every submitted application.",
    MORE_INFO: "Some answers are missing, so the screening cannot be completed yet.",
}
YES_NO = {"YES": True, "NO": False}


class ProfileIncomplete(Exception):
    """Screening and applying need a complete profile."""


def _band(config: SchemeConfig, code: str | None):
    return next((b for b in config.common.income_bands if b.code == code), None)


def _compare(rule, value: float) -> bool:
    if rule.type == "at_most":
        return value <= rule.value
    if rule.type == "at_least":
        return value >= rule.value
    return rule.min <= value <= rule.max  # between


def _income_state(rule, band) -> str:
    """A band decides a limit only if the whole band is on one side of it."""
    if band is None:
        return UNKNOWN
    if rule.type == "at_most":
        if band.max is not None and band.max <= rule.value:
            return SATISFIED
        return NOT_SATISFIED if band.min > rule.value else UNKNOWN
    if rule.type == "at_least":
        if band.min >= rule.value:
            return SATISFIED
        return NOT_SATISFIED if band.max is not None and band.max < rule.value else UNKNOWN
    return UNKNOWN


def _describe_rule(c: Criterion) -> str:
    return c.summary


def _evaluate_one(c: Criterion, profile: dict, answers: dict, config: SchemeConfig,
                  today: date) -> dict:
    rule, shown, state, reason = c.rule, "Not provided", UNKNOWN, ""

    if c.id == "sector":
        value = profile.get("livelihood_sector") or None
        shown = profile_service.LIVELIHOOD_LABELS.get(value, "Not provided")
        if value:
            state = SATISFIED if value in (rule.values or []) else NOT_SATISFIED
    elif c.id == "age":
        age = profile_service.age_on(profile.get("date_of_birth"), today)
        if age is not None:
            shown = f"{age} years"
            state = SATISFIED if _compare(rule, age) else NOT_SATISFIED
    elif c.id == "annual_household_income":
        band = _band(config, profile.get("income_band"))
        if band:
            shown = band.label
        state = _income_state(rule, band)
    elif c.id == "district":
        value = profile.get("district") or None
        if value:
            shown = value
            state = SATISFIED if value in config.common.district_choices else NOT_SATISFIED
    elif c.answer_type == "yes_no_unsure":
        raw = (answers.get(c.id) or "").upper()
        shown = {"YES": "Yes", "NO": "No", "UNSURE": "Not sure"}.get(raw, "Not provided")
        if raw in YES_NO:
            state = SATISFIED if YES_NO[raw] == rule.value else NOT_SATISFIED
    else:  # a number asked at screening
        raw = answers.get(c.id)
        try:
            number = float(raw) if raw not in (None, "") else None
        except (TypeError, ValueError):
            number = None
        if number is not None and (c.min is None or number >= c.min) and (c.max is None or number <= c.max):
            shown = f"{number:g}"
            state = SATISFIED if _compare(rule, number) else NOT_SATISFIED
        elif raw not in (None, ""):
            reason = "The answer is outside the allowed range, so it was not used."

    if not reason:
        reason = {SATISFIED: "Meets the configured condition.",
                  NOT_SATISFIED: "Does not meet the configured condition.",
                  UNKNOWN: "No usable answer yet, so this cannot be decided."}[state]
    return {"id": c.id, "question": c.question, "condition": _describe_rule(c),
            "your_answer": shown, "state": state, "reason": reason, "source": c.source}


def evaluate(scheme_id: str, profile: dict, answers: dict | None = None,
             today: date | None = None, config: SchemeConfig | None = None) -> dict:
    """Pure function: same inputs, same result. Nothing is saved here."""
    config = config or load_scheme_config()
    scheme: Scheme = get_scheme(scheme_id, config)
    today = today or date.fromisoformat(demo_date())
    answers = answers or {}
    criteria = [_evaluate_one(c, profile, answers, config, today) for c in scheme.eligibility_criteria]
    states = {c["state"] for c in criteria}
    outcome = NOT_MET if NOT_SATISFIED in states else MORE_INFO if UNKNOWN in states else PRELIMINARY_SATISFIED
    return {
        "scheme_id": scheme_id, "scheme_name": scheme.name, "scheme_version": scheme.version,
        "outcome": outcome, "outcome_text": OUTCOME_TEXT[outcome], "note": OUTCOME_NOTE[outcome],
        "criteria": criteria,
        "unmet": [c["id"] for c in criteria if c["state"] == NOT_SATISFIED],
        "missing": [{"id": c["id"], "question": c["question"], "source": c["source"]}
                    for c in criteria if c["state"] == UNKNOWN],
        "notice": config.notice,
    }


def screening_questions(scheme_id: str) -> list[Criterion]:
    """The criteria that are asked at screening rather than read from the profile."""
    return [c for c in get_scheme(scheme_id).eligibility_criteria if c.source == "screening"]


def clean_answers(scheme_id: str, raw: dict) -> dict:
    """Keep only this scheme's screening answers, as plain strings or numbers."""
    answers = {}
    for c in screening_questions(scheme_id):
        value = raw.get(c.id)
        if value in (None, ""):
            continue
        answers[c.id] = value if c.answer_type == "yes_no_unsure" else value
    return answers


# --- saved checks -------------------------------------------------------------------


def run_check(db: sqlite3.Connection, user_id: int, scheme_id: str, raw_answers: dict) -> dict:
    """Screen the citizen's saved profile and save the result. Needs a complete profile."""
    profile = profile_service.get_profile(db, user_id)
    if not profile["complete"]:
        raise ProfileIncomplete("Complete your profile before checking eligibility.")
    answers = clean_answers(scheme_id, raw_answers)
    result = evaluate(scheme_id, profile, answers)
    now = datetime.now().isoformat(timespec="seconds")
    with db:
        check_id = db.execute(
            "INSERT INTO eligibility_checks (user_id, scheme_id, scheme_version, answers_json, "
            "result_json, outcome, checked_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, scheme_id, result["scheme_version"], json.dumps(answers),
             json.dumps(result), result["outcome"], now)).lastrowid
    return {**result, "check_id": check_id, "checked_at": now, "answers": answers}


def latest_check(db: sqlite3.Connection, user_id: int, scheme_id: str) -> dict | None:
    """The citizen's most recent saved screening for a scheme, or None."""
    row = db.execute("SELECT * FROM eligibility_checks WHERE user_id = ? AND scheme_id = ? "
                     "ORDER BY check_id DESC LIMIT 1", (user_id, scheme_id)).fetchone()
    if row is None:
        return None
    return {**json.loads(row["result_json"]), "check_id": row["check_id"],
            "checked_at": row["checked_at"], "answers": json.loads(row["answers_json"])}


def get_check(db: sqlite3.Connection, user_id: int, check_id: int) -> dict | None:
    """One saved check, only if it belongs to this citizen."""
    row = db.execute("SELECT * FROM eligibility_checks WHERE check_id = ? AND user_id = ?",
                     (check_id, user_id)).fetchone()
    if row is None:
        return None
    return {**json.loads(row["result_json"]), "check_id": row["check_id"],
            "checked_at": row["checked_at"], "answers": json.loads(row["answers_json"])}
