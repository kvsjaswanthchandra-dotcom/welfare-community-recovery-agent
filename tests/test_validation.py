"""Tests for src/validation.py. All people and numbers here are made up."""

from datetime import date

import pytest

from src.models import Application
from src.validation import (
    ISSUE_CATALOG_PATH,
    SCHEME_RULES_PATH,
    load_json,
    validate_application,
)

RULES = load_json(SCHEME_RULES_PATH)
CATALOG = load_json(ISSUE_CATALOG_PATH)


def make_application(**changes) -> Application:
    """Build a correct application, then change only what a test needs."""
    values = {
        "application_id": "APP-TEST-1",
        "applicant_id": "CIT-TEST-1",
        "name": "Test Applicant",
        "date_of_birth": date(1990, 1, 1),
        "livelihood_sector": "SMALL_BUSINESS",
        "annual_household_income": 120000,
        "mobile": "9000000000",
        "district": "Demo District",
        "application_date": date(2026, 11, 1),
        "current_stage": "BANK_PROCESSING",
        "last_stage_update_date": date(2026, 11, 20),
        "application_status": "ACTIVE",
        "scheme_id": "AP-CLSS",
        "bank_reference": "BANK-TEST-1",
        "ifsc_reference": "IFSC-TEST-1",
    }
    return Application(**(values | changes))


def test_correct_application_has_no_findings():
    assert validate_application(make_application(), RULES) == []


@pytest.mark.parametrize(
    "changes, code, field",
    [
        ({"mobile": "12345"}, "FLD_MOBILE_INVALID", "mobile"),
        ({"annual_household_income": -1}, "FLD_INCOME_INVALID", "annual_household_income"),
        ({"annual_household_income": float("nan")}, "FLD_INCOME_INVALID", "annual_household_income"),
        ({"date_of_birth": date(2026, 11, 1)}, "FLD_DOB_INVALID", "date_of_birth"),
        ({"last_stage_update_date": date(2026, 10, 31)}, "WF_TIMESTAMP_CONFLICT", "last_stage_update_date"),
        ({"current_stage": "NOT_A_STAGE"}, "WF_STAGE_UNKNOWN", "current_stage"),
        ({"bank_reference": None}, "FLD_BANK_DETAILS_MISSING", "bank_reference"),
        ({"ifsc_reference": "  "}, "FLD_BANK_DETAILS_MISSING", "ifsc_reference"),
    ],
)
def test_each_problem_gives_exactly_one_finding(changes, code, field):
    findings = validate_application(make_application(**changes), RULES)

    assert [(f.code, f.field) for f in findings] == [(code, field)]
    assert code in CATALOG  # every reported code must be explained in the catalogue


def test_all_problems_are_reported_together():
    application = make_application(mobile="12345", bank_reference=None)
    codes = {f.code for f in validate_application(application, RULES)}
    assert codes == {"FLD_MOBILE_INVALID", "FLD_BANK_DETAILS_MISSING"}


def test_bank_details_are_not_needed_before_the_bank_stage():
    application = make_application(
        current_stage="DOC_VERIFICATION", bank_reference=None, ifsc_reference=None
    )
    assert validate_application(application, RULES) == []


def test_evidence_does_not_show_the_mobile_number():
    finding = validate_application(make_application(mobile="12345"), RULES)[0]
    assert "12345" not in finding.evidence
