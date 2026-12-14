"""The reusable citizen profile (one per account), in the citizen_profiles table.

Goes in:   a user_id and the form values.
Comes out: the saved profile, its completion status, or a list of problems to fix.

Rules
  * Own data only: every function takes the signed-in user_id and touches only that row.
  * Editing the profile never changes a submitted application. Applications keep their own
    frozen copy (application_details), so this table is free to change.
  * No Aadhaar, PAN or bank numbers are collected.
  * Legacy demo citizens have no profile row yet. Their details are read from their old
    applicant record as suggestions. Nothing is saved until they press Save.
All schemes, districts and income bands are fictional demonstration data.
"""

import re
import sqlite3
from datetime import date, datetime

from src.dashboard_data import demo_date
from src.schemes import load_scheme_config
from src.validation import MOBILE_PATTERN

PIN_PATTERN = re.compile(r"[1-9][0-9]{5}")
OTHER_DISTRICT = "Other (outside the covered districts)"
LEGACY_OTHER_DISTRICTS = ("Other (outside the demo coverage)",)  # earlier wording, still valid in saved profiles

LIVELIHOOD_LABELS = {
    "AGRICULTURE": "Agriculture (farming)",
    "LIVESTOCK_DAIRY": "Livestock or dairy",
    "ARTISAN_HANDICRAFT": "Artisan or handicraft work",
    "SMALL_BUSINESS": "Small business",
    "STREET_VENDOR": "Street vending",
    "SELF_EMPLOYED": "Self-employed (own skill or labour)",
    "SERVICE_WORKER": "Service worker",
    "HOME_BASED": "Home-based work",
}

# (field, label) in the order a citizen fills them in. Completion counts these only.
REQUIRED_FIELDS = [
    ("full_name", "Full name"), ("date_of_birth", "Date of birth"), ("mobile", "Mobile number"),
    ("address_line", "Address"), ("city_village", "Village or city"), ("district", "District"),
    ("pin_code", "PIN code"), ("occupation", "Occupation"),
    ("livelihood_sector", "Livelihood category"), ("household_size", "Household size"),
    ("income_band", "Annual household income band"),
]
FIELDS = [f for f, _ in REQUIRED_FIELDS] + ["email", "employment_details"]


class InvalidProfile(ValueError):
    def __init__(self, errors: dict[str, str]):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


def income_bands() -> list[dict]:
    return [b.model_dump() for b in load_scheme_config().common.income_bands]


def band_label(code: str | None) -> str:
    return next((b["label"] for b in income_bands() if b["code"] == code), "Not set")


def districts() -> list[str]:
    return list(load_scheme_config().common.district_choices)


def state_name() -> str:
    return load_scheme_config().common.state


def age_on(date_of_birth: str | None, on: date | None = None) -> int | None:
    """Whole years on the given date (the demo date by default). None if unknown."""
    if not date_of_birth:
        return None
    try:
        born = date.fromisoformat(date_of_birth)
    except ValueError:
        return None
    on = on or date.fromisoformat(demo_date())
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def _stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _suggestions(db: sqlite3.Connection, user_id: int) -> dict:
    """Starting values for an account with no saved profile yet."""
    user = db.execute("SELECT display_name, applicant_id FROM users WHERE user_id = ? "
                      "AND role = 'CITIZEN'", (user_id,)).fetchone()
    if user is None:
        raise PermissionError("Not a citizen account.")
    values = {f: "" for f in FIELDS}
    values["full_name"] = user["display_name"]
    login = db.execute("SELECT login_id, login_kind FROM user_credentials WHERE user_id = ?",
                       (user_id,)).fetchone()
    if login:
        values["mobile" if login["login_kind"] == "MOBILE" else "email"] = login["login_id"]
    if user["applicant_id"]:
        old = db.execute("SELECT * FROM applicants WHERE applicant_id = ?",
                         (user["applicant_id"],)).fetchone()
        values.update(full_name=old["name"], date_of_birth=old["date_of_birth"],
                      mobile=old["mobile"], district=old["district"],
                      city_village=old["locality"] or "")
    return values


def get_profile(db: sqlite3.Connection, user_id: int) -> dict:
    """The citizen's profile as saved, or suggestions if none is saved yet.

    Keys: every field, plus saved (bool), complete (bool), state, completed_at.
    """
    row = db.execute("SELECT * FROM citizen_profiles WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        profile = _suggestions(db, user_id)
        saved, completed_at = False, None
    else:
        profile = {f: ("" if row[f] is None else row[f]) for f in FIELDS}
        saved, completed_at = True, row["completed_at"]
    profile.update(saved=saved, completed_at=completed_at, state=state_name(),
                   complete=saved and completed_at is not None)
    return profile


def missing_fields(profile: dict) -> list[str]:
    """Labels of required fields that are empty."""
    return [label for field, label in REQUIRED_FIELDS if profile.get(field) in ("", None)]


def completion(profile: dict) -> dict:
    """{"done": n, "total": n, "percent": n, "missing": [labels]}."""
    missing = missing_fields(profile)
    total = len(REQUIRED_FIELDS)
    return {"done": total - len(missing), "total": total,
            "percent": round(100 * (total - len(missing)) / total), "missing": missing}


def validate(form: dict) -> tuple[dict, dict[str, str]]:
    """Clean the form. Returns (clean values, errors keyed by field)."""
    errors: dict[str, str] = {}
    clean = {f: str(form.get(f) if form.get(f) is not None else "").strip() for f in FIELDS}
    clean["full_name"] = " ".join(clean["full_name"].split())

    if not re.fullmatch(r"[A-Za-z][A-Za-z .'\-]{1,79}", clean["full_name"]):
        errors["full_name"] = "Enter your full name (letters, spaces, . ' - only)."
    try:
        born = date.fromisoformat(clean["date_of_birth"])
        today = date.fromisoformat(demo_date())
        if born > today:
            errors["date_of_birth"] = "The date of birth cannot be in the future."
        elif age_on(clean["date_of_birth"]) > 110:
            errors["date_of_birth"] = "Check the date of birth."
    except ValueError:
        errors["date_of_birth"] = "Enter a valid date of birth."
    if not MOBILE_PATTERN.fullmatch(clean["mobile"]):
        errors["mobile"] = "Enter a 10-digit mobile number starting with 6, 7, 8 or 9."
    if clean["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", clean["email"]):
        errors["email"] = "Enter a valid email address, or leave it empty."
    for field, label, limit in (("address_line", "Address", 120), ("city_village", "Village or city", 60),
                                ("occupation", "Occupation", 60),
                                ("employment_details", "Employment details", 200)):
        if not clean[field] and field != "employment_details":
            errors[field] = f"{label} is required."
        elif len(clean[field]) > limit:
            errors[field] = f"{label} must be at most {limit} characters."
    if clean["district"] not in districts() + [OTHER_DISTRICT, *LEGACY_OTHER_DISTRICTS]:
        errors["district"] = "Choose a district from the list."
    if not PIN_PATTERN.fullmatch(clean["pin_code"]):
        errors["pin_code"] = "Enter a 6-digit PIN code."
    if clean["livelihood_sector"] not in LIVELIHOOD_LABELS:
        errors["livelihood_sector"] = "Choose a livelihood category."
    try:
        size = int(clean["household_size"])
        if not 1 <= size <= 30:
            raise ValueError
        clean["household_size"] = size
    except ValueError:
        errors["household_size"] = "Household size must be a whole number from 1 to 30."
    if clean["income_band"] not in {b["code"] for b in income_bands()}:
        errors["income_band"] = "Choose an income band."
    return clean, errors


def save_profile(db: sqlite3.Connection, user_id: int, form: dict) -> dict:
    """Validate and save (create or update) the citizen's one profile. Raises InvalidProfile."""
    _suggestions(db, user_id)  # confirms this is a citizen account
    clean, errors = validate(form)
    if errors:
        raise InvalidProfile(errors)
    now = _stamp()
    with db:
        existing = db.execute("SELECT created_at FROM citizen_profiles WHERE user_id = ?",
                              (user_id,)).fetchone()
        values = [clean[f] or None for f in FIELDS]
        if existing:
            sets = ", ".join(f"{f} = ?" for f in FIELDS)
            db.execute(f"UPDATE citizen_profiles SET {sets}, state = ?, completed_at = ?, "
                       "updated_at = ? WHERE user_id = ?",
                       (*values, state_name(), now, now, user_id))
        else:
            marks = ", ".join("?" for _ in FIELDS)
            db.execute(f"INSERT INTO citizen_profiles (user_id, {', '.join(FIELDS)}, state, "
                       f"completed_at, created_at, updated_at) VALUES (?, {marks}, ?, ?, ?, ?)",
                       (user_id, *values, state_name(), now, now, now))
        # Keep the sign-in display name in step with the profile name.
        db.execute("UPDATE users SET display_name = ? WHERE user_id = ? AND applicant_id IS NULL",
                   (clean["full_name"], user_id))
        db.execute("INSERT INTO audit_log (user_id, event_type, details, created_at) "
                   "VALUES (?, ?, 'Citizen profile saved. Submitted applications are not changed.', ?)",
                   (user_id, "CITIZEN_PROFILE_UPDATED" if existing else "CITIZEN_PROFILE_CREATED", now))
    return get_profile(db, user_id)
