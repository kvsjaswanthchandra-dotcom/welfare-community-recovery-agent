"""Sample documents for demonstrations (synthetic only).

On the New Application documents step a citizen can pick a ready-made sample instead of choosing a
file. Each sample is built for that citizen's own application (their name, the acres they declared)
so the outcome is predictable: a correct document passes, a wrong one is a problem, an unclear one
goes to a case worker. The sample is then uploaded and checked exactly like a real file: nothing is
skipped or pre-decided.

Every sample says "SYNTHETIC SAMPLE" and describes fictional records. Switch the option off with
"sample_documents": false in data/config/demo_settings.json.
"""

import json
import sqlite3
from datetime import date, timedelta

from src import application_service as apps, citizen_documents as cd
from src.dashboard_data import demo_date
from src.schemes import get_scheme
from src.validation import PROJECT_ROOT

SETTINGS_FILE = PROJECT_ROOT / "data" / "config" / "demo_settings.json"
LAND_KINDS = ("LAND_RECORD_EXTRACT", "RECORD_OF_RIGHTS", "PATTADAR_PASSBOOK", "ADANGAL_PAHANI")


def enabled() -> bool:
    """Sample documents and "fill with sample data" helpers: demo mode only, and only if the setting allows."""
    from src import app_mode
    if not app_mode.is_demo():
        return False
    try:
        return bool(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("sample_documents", True))
    except (OSError, ValueError):
        return True


# --- building PDFs ------------------------------------------------------------------------------


def text_pdf(lines: list[str]) -> bytes:
    """A small, valid one-page PDF with a real text layer (no external library)."""
    def esc(t: str) -> str:
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = "BT /F1 12 Tf 50 780 Td 16 TL\n" + "\n".join(f"({esc(line)}) '" for line in lines) + "\nET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def _recent(days: int = 60) -> str:
    """An issue date a little before the demo date, so a sample is never too old."""
    return (date.fromisoformat(demo_date()) - timedelta(days=days)).strftime("%d/%m/%Y")


def land_record(name: str, acres: str, issued: str | None = None) -> bytes:
    return text_pdf(["DEMO STATE REVENUE DEPARTMENT (SYNTHETIC SAMPLE)", "PATTADAR PASSBOOK - LAND RECORD EXTRACT",
                     f"Name of Pattadar: {name}", "Village: Sample Village 1", "Survey No: 123/4A",
                     f"Extent: {acres} Acres", f"Date of issue: {issued or _recent()}",
                     "This is a fictional document for demonstration."])


def lease_agreement(lessee: str, acres: str, issued: str | None = None) -> bytes:
    return text_pdf(["LAND LEASE AGREEMENT (SYNTHETIC SAMPLE)", "Name of the Lessor: Ravi Owner",
                     f"Name of the Lessee: {lessee}", "Survey No: 88/2", f"Leased extent: {acres} acres",
                     "Period: 3 years", f"Date of issue: {issued or _recent()}",
                     "This is a fictional document for demonstration."])


def identity_card(name: str, dob: str | None = None) -> bytes:
    """dob as YYYY-MM-DD (the citizen's profile date in the correct sample)."""
    birth = [f"Date of birth: {date.fromisoformat(dob).strftime('%d/%m/%Y')}"] if dob else []
    return text_pdf(["DEMO STATE IDENTITY CARD (SYNTHETIC SAMPLE)", f"Name: {name}", *birth,
                     "Card holder address: Sample Village 1", f"Date of issue: {_recent(400)}"])


def income_certificate(name: str) -> bytes:
    return text_pdf(["INCOME CERTIFICATE (SYNTHETIC SAMPLE)", f"Name: {name}", "Annual income: INR 150000",
                     f"Date of issue: {_recent()}", "This is a fictional document for demonstration."])


def business_registration(name: str) -> bytes:
    return text_pdf(["TRADE LICENCE - BUSINESS REGISTRATION (SYNTHETIC SAMPLE)", f"Name of the holder: {name}",
                     "Shop / vending establishment: Sample Stores", f"Date of issue: {_recent()}",
                     "This is a fictional document for demonstration."])


def livelihood_certificate(name: str) -> bytes:
    return text_pdf(["ARTISAN / LIVELIHOOD WORK CERTIFICATE (SYNTHETIC SAMPLE)", f"Name: {name}",
                     "Trade: handicraft", f"Date of issue: {_recent()}", "This is a fictional document for demonstration."])


def electricity_bill(name: str) -> bytes:
    return text_pdf(["DEMO POWER DISTRIBUTION COMPANY (SYNTHETIC SAMPLE)", "ELECTRICITY BILL",
                     f"Consumer Name: {name}", "Meter No: 55555", "Units consumed: 120 kWh",
                     "Energy charges: INR 640", f"Bill date: {_recent(30)}"])


CORRECT = {"IDENTITY_CARD": identity_card, "INCOME_CERTIFICATE": income_certificate,
           "BUSINESS_PROOF": business_registration, "LIVELIHOOD_PROOF": livelihood_certificate}


# --- the choices for one requirement -------------------------------------------------------------


def _facts(db: sqlite3.Connection, user_id: int, draft_id: str, required_type: str) -> dict:
    draft = apps.get_draft(db, user_id, draft_id)  # ownership is checked here
    rule = get_scheme(draft["scheme_id"]).required_documents[required_type]
    declared = cd._declared(db, user_id, draft, required_type)
    acres = cd._num(declared.get("landholding_acres"))
    tenure = (draft["form"].get("scheme") or {}).get("land_tenure", "")
    kinds = [a.kind for a in rule.accepted_documents
             if not a.allowed_when_land_tenure or tenure in a.allowed_when_land_tenure]
    return {"name": declared.get("profile_name") or "Sample Citizen", "dob": declared.get("profile_dob"),
            "acres": acres, "tenure": tenure,
            "kinds": kinds, "rule": rule}


def _acres_text(value: float | None) -> str:
    return f"{value:.2f}" if value is not None else "3.00"


def _initials(name: str) -> str:
    parts = name.split()
    return " ".join([p[0] + "." for p in parts[:-1]] + parts[-1:]) if len(parts) > 1 else name[:1] + "."


def choices(db: sqlite3.Connection, user_id: int, draft_id: str, required_type: str) -> list[dict]:
    """[{key, label, expect}] for this requirement. `expect` says which outcome the sample shows."""
    f = _facts(db, user_id, draft_id, required_type)
    land = any(k in LAND_KINDS or k == "LEASE_AGREEMENT" for k in f["kinds"])
    out = []
    if land:
        out.append({"key": "land_ok", "label": "Correct land record (Pattadar Passbook)", "expect": "Checks passed"})
        if "LEASE_AGREEMENT" in f["kinds"]:
            out.append({"key": "lease_ok", "label": "Correct lease agreement", "expect": "Checks passed"})
        out.append({"key": "land_acres", "label": "Land record with a different acreage", "expect": "Document problem"})
        out.append({"key": "land_initials", "label": "Land record with initials only in the name", "expect": "Manual review"})
    elif f["kinds"] and f["kinds"][0] in CORRECT:
        out.append({"key": "correct", "label": f"Correct {_label(f['kinds'][0]).lower()}", "expect": "Checks passed"})
    if "IDENTITY_CARD" in f["kinds"] and f["dob"]:
        out.append({"key": "wrong_dob", "label": "Identity card with a different date of birth", "expect": "Document problem"})
    if "holder_name" in f["rule"].check_fields:
        out.append({"key": "other_name", "label": "Same document in someone else's name", "expect": "Document problem"})
    out.append({"key": "wrong_bill", "label": "Wrong document (an electricity bill)", "expect": "Document problem"})
    out.append({"key": "blank", "label": "Unreadable scan (blank page)", "expect": "Unable to verify"})
    return out


def _label(kind: str) -> str:
    from src.document_verification import KINDS
    return KINDS[kind][0]


def build(db: sqlite3.Connection, user_id: int, draft_id: str, required_type: str, key: str) -> tuple[str, bytes]:
    """(file name, PDF bytes) for one of the choices above."""
    f = _facts(db, user_id, draft_id, required_type)
    if key not in {c["key"] for c in choices(db, user_id, draft_id, required_type)}:
        raise ValueError("Unknown sample.")
    name, acres = f["name"], _acres_text(f["acres"])
    correct = CORRECT.get(f["kinds"][0]) if f["kinds"] else None
    if key == "land_ok":
        return "sample_land_record.pdf", land_record(name, acres)
    if key == "lease_ok":
        return "sample_lease_agreement.pdf", lease_agreement(name, acres)
    if key == "land_acres":
        return "sample_land_record_wrong_acreage.pdf", land_record(name, _acres_text((f["acres"] or 3.0) + 4.5))
    if key == "land_initials":
        return "sample_land_record_initials.pdf", land_record(_initials(name), acres)
    if key == "correct":
        if correct is identity_card:
            return f"sample_{required_type.lower()}.pdf", identity_card(name, f["dob"])
        return f"sample_{required_type.lower()}.pdf", correct(name)
    if key == "wrong_dob":
        born = date.fromisoformat(f["dob"])
        other = born.replace(year=born.year - 1) if not (born.month == 2 and born.day == 29) else born.replace(day=28, year=born.year - 1)
        return "sample_identity_card_wrong_dob.pdf", identity_card(name, other.isoformat())
    if key == "other_name":
        other = "Ravi Kumar" if "ravi" not in name.lower() else "Meena Rao"
        if correct:
            return f"sample_{required_type.lower()}_other_name.pdf", correct(other)
        return "sample_land_record_other_name.pdf", land_record(other, acres)
    if key == "wrong_bill":
        return "sample_electricity_bill.pdf", electricity_bill(name)
    return "sample_blank_scan.pdf", text_pdf([])
