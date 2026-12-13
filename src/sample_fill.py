"""One-click sample details for demonstrations (synthetic only).

"Fill with sample details" buttons on My Profile, Check Eligibility and the New Application form
steps use these values, so a demonstration never needs typing. Only empty boxes are filled: anything
the citizen already entered is kept. The values go through the normal validation and save functions,
so nothing is bypassed. The buttons follow the same switch as the sample documents
("sample_documents" in data/config/demo_settings.json).
"""

import sqlite3

from src import application_service as apps, eligibility, profile_service as ps
from src.demo_documents import enabled  # noqa: F401  (one switch for every demonstration helper)
from src.schemes import get_scheme

# A typical (fictional) Telangana rural address. Addresses are only checked for being filled in.
SAMPLE_PROFILE = {"date_of_birth": "1988-04-12",
                  "address_line": "H.No. 2-45/A, Gandhi Nagar, Near Hanuman Temple",
                  "city_village": "Kothapally", "district": "Demo South", "pin_code": "505001",
                  "occupation": "Farmer", "livelihood_sector": "AGRICULTURE",
                  "employment_details": "Cultivates paddy and cotton on family land",
                  "household_size": 4, "income_band": "B2"}

SAMPLE_ANSWERS = {"cultivates_land": "YES", "landholding_acres": 3.0, "months_in_operation": 24.0,
                  "workers_count": 2.0, "years_in_activity": 6.0}

SAMPLE_SCHEME_FIELDS = {"landholding_acres": "3", "land_tenure": "OWNED", "main_crop": "Paddy",
                        "business_activity": "RETAIL_SHOP", "business_name": "Sample Stores",
                        "months_in_operation": "24", "workers_count": "2",
                        "livelihood_activity": "Handloom weaving", "years_in_activity": "6", "work_location": "HOME"}


def _empty(value) -> bool:
    return value is None or str(value).strip() == ""


def fill_profile(db: sqlite3.Connection, user_id: int) -> dict:
    """Fill the empty profile fields with sample values and save (validated as usual)."""
    profile = ps.get_profile(db, user_id)
    keys = ["full_name", "date_of_birth", "mobile", "email", *SAMPLE_PROFILE]
    form = {k: profile.get(k) if not _empty(profile.get(k)) else SAMPLE_PROFILE.get(k, "") for k in keys}
    if _empty(form["full_name"]):
        form["full_name"] = "Sample Citizen"
    ps.save_profile(db, user_id, form)
    return ps.get_profile(db, user_id)


def sample_answers(scheme_id: str) -> dict:
    """Screening answers for a scheme: the sample value, or the question's minimum when unknown."""
    out = {}
    for q in eligibility.screening_questions(scheme_id):
        if q.answer_type == "yes_no_unsure":
            out[q.id] = SAMPLE_ANSWERS.get(q.id, "YES")
        else:
            value = SAMPLE_ANSWERS.get(q.id, q.min or 1.0)
            out[q.id] = min(max(value, q.min if q.min is not None else value), q.max if q.max is not None else value)
    return out


def fill_eligibility(db: sqlite3.Connection, user_id: int, scheme_id: str) -> dict:
    """Run the screening with sample answers, keeping any answer from the citizen's last check."""
    previous = (eligibility.latest_check(db, user_id, scheme_id) or {}).get("answers", {})
    answers = {**sample_answers(scheme_id), **{k: v for k, v in previous.items() if not _empty(v)}}
    return eligibility.run_check(db, user_id, scheme_id, answers)


def _income(profile: dict) -> str:
    band = next((b for b in ps.income_bands() if b["code"] == profile.get("income_band")), None)
    if not band:
        return "150000"
    top = band["max"] if band["max"] is not None else band["min"] + 100000
    return str((band["min"] + top) // 2)


def fill_draft(db: sqlite3.Connection, user_id: int, draft_id: str, step: int) -> None:
    """Fill the empty boxes of one form step (0 personal, 1 household, 2 scheme details) and save."""
    draft = apps.get_draft(db, user_id, draft_id)  # ownership is checked here
    scheme, config = get_scheme(draft["scheme_id"]), apps.load_scheme_config()
    profile = ps.get_profile(db, user_id)
    form = draft["form"]
    common, details = dict(form.get("common") or {}), dict(form.get("scheme") or {})
    fields = {f.key: f for f in config.common.applicant_fields}
    answers = (eligibility.latest_check(db, user_id, draft["scheme_id"]) or {}).get("answers", {})

    def choose(field, wanted):
        options = apps._field_choices(field, scheme, config, profile)
        return wanted if wanted in options else (options[0] if options else "")

    if step == 0:
        sample = {"mobile": profile.get("mobile") or "9000000000", "district": profile.get("district") or "Demo South",
                  "locality": profile.get("city_village") or "Kothapally"}
        for key, value in sample.items():
            if _empty(common.get(key)):
                common[key] = choose(fields[key], value) if fields[key].type == "choice" else value
    elif step == 1:
        if _empty(common.get("annual_household_income")):
            common["annual_household_income"] = _income(profile)
        if _empty(common.get("livelihood_sector")):
            common["livelihood_sector"] = choose(fields["livelihood_sector"], profile.get("livelihood_sector"))
    else:
        for field in scheme.form_fields:
            if not _empty(details.get(field.key)):
                continue
            wanted = answers.get(field.key, SAMPLE_SCHEME_FIELDS.get(field.key))
            if field.type == "choice":
                details[field.key] = choose(field, wanted)
            elif field.type == "number":
                number = float(wanted) if not _empty(wanted) else (field.min or 1.0)
                details[field.key] = f"{number:g}"
            else:
                details[field.key] = str(wanted) if not _empty(wanted) else "Sample"
    apps.save_draft(db, user_id, draft_id, {**form, "common": common, "scheme": details})
