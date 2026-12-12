"""Writes the synthetic dataset to data/synthetic/ as JSON.

Run "python -m src.generate_data" from the project folder.

Nothing is random: running it again writes exactly the same files. Every person,
number and district is made up. data/synthetic/cases.json records which use case
each application belongs to and which issues it was designed to show.
"""

import json
from datetime import date, timedelta

from src.validation import PROJECT_ROOT, SCHEME_RULES_PATH, load_json

SYNTHETIC_DIR = PROJECT_ROOT / "data" / "synthetic"
DEMO_SETTINGS_PATH = PROJECT_ROOT / "data" / "config" / "demo_settings.json"

RULES = load_json(SCHEME_RULES_PATH)
TODAY = date.fromisoformat(load_json(DEMO_SETTINGS_PATH)["demo_date"])

FIRST_NAMES = ["Aaravi", "Bhuvan", "Chaitra", "Devan", "Eshani", "Farhan", "Gowri",
               "Harsha", "Ishani", "Jatin", "Kavya", "Lokesh", "Meghana", "Naveen", "Oviya"]
LAST_NAMES = ["Demoraju", "Samplekar", "Testappa", "Mockreddy", "Fictala"]
DISTRICTS = ["Demo North", "Demo South", "Demo East", "Demo West", "Demo Central"]
SECTORS = ["AGRICULTURE", "LIVESTOCK_DAIRY", "ARTISAN_HANDICRAFT", "SMALL_BUSINESS",
           "STREET_VENDOR", "SELF_EMPLOYED", "SERVICE_WORKER", "HOME_BASED"]
STAGES = ["SUBMITTED", "DOC_VERIFICATION", "DEPT_SCRUTINY", "SANCTIONED",
          "BANK_PROCESSING", "SUBSIDY_RELEASE", "COMPLETED"]
DOC_TYPES = list(RULES["required_documents"])
WRONG_TYPES = ["RATION_CARD", "ELECTRICITY_BILL", "CASTE_CERTIFICATE"]
REASONS = ["AWAITING_BANK_CONFIRMATION", "BANK_ACCOUNT_VERIFICATION_PENDING",
           "BRANCH_DETAILS_CLARIFICATION", "BANK_BATCH_PENDING"]
USE_CASES = {
    1: "Expired documents",
    2: "Wrong document type or name mismatch",
    3: "Bank processing delays",
    4: "Unexplained delays",
    5: "Multiple issues",
}

CASE_WORKERS = [1, 2]  # user_id values
STAFF = [(1, "Case Worker One", "CASE_WORKER"), (2, "Case Worker Two", "CASE_WORKER"),
         (3, "Demo Supervisor", "SUPERVISOR"), (4, "Demo Admin", "DEMO_ADMIN")]


def day(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


class Case:
    """One application with its documents, history and expected issues."""

    def __init__(self, number: int, use_case: int, stage: str, days_in_stage: int,
                 scenario: str):
        self.number, self.use_case, self.scenario = number, use_case, scenario
        self.application_id = f"APP{number:03d}"
        self.applicant_id = f"CIT{number:03d}"
        self.name = f"{FIRST_NAMES[(number - 1) % 15]} {LAST_NAMES[(number - 1) // 15]}"
        self.mobile = f"9000000{number:03d}"
        self.bank = True
        self.expected_open: list[str] = []
        self.expected_resolved: list[str] = []
        self.checked_days_ago = None  # set when a problem was found and later fixed

        # One event per stage, two days apart, ending in the current stage.
        last = STAGES.index(stage)
        self.events = [
            self._event("STAGE_ENTERED", s, days_in_stage + 2 * (last - i))
            for i, s in enumerate(STAGES[: last + 1])
        ]
        self.applied_days_ago = days_in_stage + 2 * last
        self.documents = {t: self._document(t) for t in DOC_TYPES}
        self.replacements: list[dict] = []

    def _event(self, event_type, stage, days_ago, owner=None, reason=None):
        return {"event_type": event_type, "stage": stage, "owner": owner,
                "reason_code": reason, "occurred_at": f"{day(days_ago)}T10:00:00"}

    def _document(self, required_type, recorded_days_ago=None):
        recorded = self.applied_days_ago if recorded_days_ago is None else recorded_days_ago
        return {"required_type": required_type, "actual_type": required_type,
                "name_on_document": self.name, "issue_date": day(recorded + 30),
                "status": "VERIFIED", "recorded_at": f"{day(recorded)}T10:00:00"}

    # --- problems -------------------------------------------------------------

    def expired(self, doc_type):
        age = RULES["required_documents"][doc_type]["valid_for_days"] + 30 + self.number
        self.documents[doc_type].update(issue_date=day(age), status="RECEIVED")
        self.expected_open.append("DOC_EXPIRED")

    def wrong_type(self, doc_type):
        actual = WRONG_TYPES[self.number % 3]
        self.documents[doc_type].update(actual_type=actual, status="RECEIVED")
        self.expected_open.append("DOC_WRONG_TYPE")

    def name_mismatch(self, doc_type):
        first, last = self.name.split()
        other = [f"{first[0]}. {last}", f"{first} {last[0]}", f"{first}a {last}"][self.number % 3]
        self.documents[doc_type].update(name_on_document=other, status="RECEIVED")
        self.expected_open.append("DOC_NAME_MISMATCH")

    def missing(self, doc_type):
        del self.documents[doc_type]
        self.expected_open.append("DOC_MISSING")

    def invalid_mobile(self):
        self.mobile = "90000"
        self.expected_open.append("FLD_MOBILE_INVALID")

    def missing_bank_details(self):
        self.bank = False
        self.expected_open += ["FLD_BANK_DETAILS_MISSING"] * 2  # reference and IFSC

    def record_delay(self, owner, reason):
        """Record who holds the current stage and why, only if known."""
        entered = self.events[-1]
        entered["owner"] = owner
        if reason:
            days_ago = (TODAY - date.fromisoformat(entered["occurred_at"][:10])).days
            self.events.append(self._event(
                "STAGE_UPDATED", entered["stage"], days_ago - 2, owner, reason))

    # --- later fixes ----------------------------------------------------------

    def replace(self, doc_type, code):
        """The applicant provides a good document yesterday."""
        self.documents[doc_type]["status"] = "REPLACED"
        self.replacements.append(self._document(doc_type, recorded_days_ago=1))
        self.expected_open.remove(code)
        self.expected_resolved.append(code)
        self.checked_days_ago = 2

    def move_on(self):
        """The case reaches the next stage yesterday."""
        stage = STAGES[STAGES.index(self.events[-1]["stage"]) + 1]
        self.events.append(self._event("STAGE_ENTERED", stage, 1))
        self.expected_resolved += self.expected_open
        self.expected_open = []
        self.checked_days_ago = 2


def build_cases() -> list[Case]:
    cases: list[Case] = []

    def new(use_case, stage, days_in_stage, scenario):
        case = Case(len(cases) + 1, use_case, stage, days_in_stage, scenario)
        cases.append(case)
        return case

    # Use cases 1 and 2 spend 1-4 days in a stage, so no delay is reported.
    for i in range(15):
        doc_type = DOC_TYPES[i % 3]
        case = new(1, STAGES[i % 5], 1 + i % 4, f"Expired {doc_type}")
        case.expired(doc_type)
        if i >= 12:
            case.replace(doc_type, "DOC_EXPIRED")
            case.scenario += ", later replaced"

    for i in range(15):
        doc_type = DOC_TYPES[i % 3]
        wrong = i < 7
        case = new(2, STAGES[i % 5], 1 + i % 4,
                   f"{'Wrong type for' if wrong else 'Name mismatch on'} {doc_type}")
        (case.wrong_type if wrong else case.name_mismatch)(doc_type)
        if i in (6, 13, 14):
            case.replace(doc_type, case.expected_open[0])
            case.scenario += ", later corrected"

    # Use case 3: over the 8-day demo limit, with a recorded reason.
    for i in range(15):
        owner = None if i in (3, 7, 11) else "BANK"
        case = new(3, "BANK_PROCESSING", 9 + i if i < 12 else 14,
                   f"Bank delay, owner {owner or 'not recorded'}")
        case.record_delay(owner, REASONS[i % 4])
        case.expected_open.append("WF_STAGE_OVERDUE")
        if i >= 12:
            case.move_on()
            case.scenario += ", later moved on"

    # Use case 4: overdue with no reason. Only some have a recorded owner.
    holders = {"DOC_VERIFICATION": "CASE_WORKER", "DEPT_SCRUTINY": "DEPARTMENT",
               "SANCTIONED": "DEPARTMENT", "BANK_PROCESSING": "BANK",
               "SUBSIDY_RELEASE": "BANK"}
    delayed = list(holders)
    for i in range(15):
        stage = delayed[i % 5]
        resolved = i in (10, 11, 14)
        limit = RULES["stages"][stage]["max_days"]
        owner = holders[stage] if i % 3 == 0 else None
        case = new(4, stage, limit + (6 if resolved else 1 + i % 9),
                   f"Unexplained delay at {stage}, owner {owner or 'not recorded'}")
        case.record_delay(owner, None)
        case.expected_open += ["WF_STAGE_OVERDUE", "WF_STALL_UNEXPLAINED"]
        if resolved:
            case.move_on()
            case.scenario += ", later moved on"

    # Use case 5: two or more problems each.
    for i in range(3):
        case = new(5, STAGES[1 + i], 2, "Expired document and name mismatch")
        case.expired("INCOME_CERTIFICATE")
        # The first two have both problems on one document.
        case.name_mismatch("INCOME_CERTIFICATE" if i < 2 else "IDENTITY_PROOF")
        if i == 2:
            # Still has two problems after the fix, so it stays a multiple-issue case.
            case.invalid_mobile()
            case.replace("INCOME_CERTIFICATE", "DOC_EXPIRED")
            case.scenario += " and invalid mobile, one part fixed"
    for i in range(3):
        case = new(5, "DOC_VERIFICATION", 2 + i,
                   "Wrong document type awaiting verification and invalid mobile")
        case.wrong_type(DOC_TYPES[i])
        case.invalid_mobile()
    for i in range(3):
        case = new(5, "BANK_PROCESSING", 11 + i, "Bank delay and missing document")
        case.record_delay("BANK", REASONS[i])
        case.expected_open.append("WF_STAGE_OVERDUE")
        case.missing(DOC_TYPES[i])
    for i in range(3):
        case = new(5, STAGES[1 + i], 3, "Three document problems")
        case.wrong_type("BANK_PASSBOOK")
        case.expired("INCOME_CERTIFICATE")
        # The first two have a wrong type and a name mismatch on one document.
        case.name_mismatch("BANK_PASSBOOK" if i < 2 else "IDENTITY_PROOF")
        if i == 2:
            case.replace("BANK_PASSBOOK", "DOC_WRONG_TYPE")
            case.scenario += ", one part fixed"
    for i in range(3):
        case = new(5, "BANK_PROCESSING", 10 + i, "Unexplained delay and missing bank details")
        case.missing_bank_details()
        case.expected_open += ["WF_STAGE_OVERDUE", "WF_STALL_UNEXPLAINED"]

    return cases


def build_dataset() -> dict[str, list[dict]]:
    names = ["users", "applicants", "applications", "documents", "stage_events", "cases"]
    data: dict[str, list[dict]] = {name: [] for name in names}

    for user_id, display_name, role in STAFF:
        data["users"].append({"user_id": user_id, "applicant_id": None,
                              "display_name": display_name, "role": role})

    for case in build_cases():
        n = case.number
        stage = case.events[-1]["stage"]
        status = {"SUBMITTED": "SUBMITTED", "COMPLETED": "CLOSED"}.get(stage, "ACTIVE")
        data["applicants"].append({
            "applicant_id": case.applicant_id, "name": case.name,
            "date_of_birth": date(1965 + n % 35, 1 + n % 12, 1 + n % 28).isoformat(),
            "mobile": case.mobile, "district": DISTRICTS[n % 5],
            "locality": None if n % 4 == 0 else f"Sample Village {1 + n % 7}",
        })
        data["applications"].append({
            "application_id": case.application_id, "applicant_id": case.applicant_id,
            "scheme_id": RULES["scheme_id"], "livelihood_sector": SECTORS[n % 8],
            "annual_household_income": 60000 + 2500 * (n % 40),
            "application_date": day(case.applied_days_ago), "application_status": status,
            "bank_reference": f"DEMOBANK-{n:03d}" if case.bank else None,
            "ifsc_reference": f"DEMO000{n:04d}" if case.bank else None,
            "bank_account_status": "RECORDED" if case.bank else None,
        })
        # The first applicant of each use case also gets a citizen login.
        if (n - 1) % 15 == 0:
            data["users"].append({"user_id": 100 + n, "applicant_id": case.applicant_id,
                                  "display_name": case.name, "role": "CITIZEN"})
        for document in [*case.documents.values(), *case.replacements]:
            data["documents"].append({"document_id": len(data["documents"]) + 1,
                                      "application_id": case.application_id, **document})
        for event in sorted(case.events, key=lambda e: e["occurred_at"]):
            data["stage_events"].append({
                "event_id": len(data["stage_events"]) + 1,
                "application_id": case.application_id,
                "recorded_by_user_id": CASE_WORKERS[n % 2] if event["reason_code"] else None,
                **event,
            })
        data["cases"].append({
            "application_id": case.application_id, "use_case": case.use_case,
            "use_case_name": USE_CASES[case.use_case], "scenario": case.scenario,
            "case_worker_id": CASE_WORKERS[n % 2],
            "earlier_check_date": (day(case.checked_days_ago)
                                   if case.checked_days_ago else None),
            "expected_open": sorted(case.expected_open),
            "expected_resolved": sorted(case.expected_resolved),
        })
    return data


def write_dataset() -> None:
    SYNTHETIC_DIR.mkdir(parents=True, exist_ok=True)
    for name, rows in build_dataset().items():
        lines = ",\n".join("  " + json.dumps(row) for row in rows)
        (SYNTHETIC_DIR / f"{name}.json").write_text(f"[\n{lines}\n]\n", encoding="utf-8")
        print(f"data/synthetic/{name}.json: {len(rows)} rows")


if __name__ == "__main__":
    write_dataset()
