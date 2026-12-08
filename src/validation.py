"""Field checks for one application.

Goes in:   an Application (src/models.py) and the scheme rules (JSON).
Comes out: a list of Findings. An empty list means these checks found nothing.

This file only reports facts. It never approves, rejects or decides eligibility,
and it does not use AI. Priority, owner and next action for each code are kept in
data/config/issue_catalog.json.
"""

import json
import math
import re
from pathlib import Path

from pydantic import BaseModel

from src.models import Application

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEME_RULES_PATH = PROJECT_ROOT / "data" / "processed" / "scheme_rules.json"
ISSUE_CATALOG_PATH = PROJECT_ROOT / "data" / "config" / "issue_catalog.json"

# Ten digits, starting with 6, 7, 8 or 9.
MOBILE_PATTERN = re.compile(r"[6-9][0-9]{9}")


class Finding(BaseModel):
    """One problem, with the evidence that proves it."""

    code: str      # matches a key in issue_catalog.json
    field: str     # the Application field that has the problem
    evidence: str  # what was recorded, in plain words


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_application(application: Application, rules: dict) -> list[Finding]:
    """Run every field check and return all the problems found."""
    findings: list[Finding] = []

    def add(code: str, field: str, evidence: str) -> None:
        findings.append(Finding(code=code, field=field, evidence=evidence))

    # The number itself is personal data, so it is left out of the evidence.
    if not MOBILE_PATTERN.fullmatch(application.mobile):
        add("FLD_MOBILE_INVALID", "mobile",
            "The recorded mobile number is not a valid 10-digit number.")

    # Only checks that the amount makes sense. It is not an eligibility check.
    income = application.annual_household_income
    if not math.isfinite(income) or income < 0:
        add("FLD_INCOME_INVALID", "annual_household_income",
            f"The recorded income is {income}.")

    if application.date_of_birth >= application.application_date:
        add("FLD_DOB_INVALID", "date_of_birth",
            "The date of birth is not before the application date.")

    if application.last_stage_update_date < application.application_date:
        add("WF_TIMESTAMP_CONFLICT", "last_stage_update_date",
            f"The last stage update ({application.last_stage_update_date}) is before "
            f"the application date ({application.application_date}).")

    stage_rules = rules["stages"].get(application.current_stage)
    if stage_rules is None:
        add("WF_STAGE_UNKNOWN", "current_stage",
            f"Stage '{application.current_stage}' is not in the scheme rules.")
    elif stage_rules["bank_details_required"]:
        for field in ("bank_reference", "ifsc_reference"):
            value = getattr(application, field)
            if value is None or not value.strip():
                add("FLD_BANK_DETAILS_MISSING", field,
                    f"{field} is empty at stage {application.current_stage}.")

    return findings
