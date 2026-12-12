"""Shared builders for the citizen portal tests. All data is synthetic."""

import io

from PIL import Image
from pypdf import PdfWriter

from src import auth, profile_service

GOOD_PROFILE = dict(
    full_name="Priya Test", date_of_birth="1990-05-10", mobile="9111111111", email="",
    address_line="12 Sample Street", city_village="Sample Village 1", district="Demo North",
    pin_code="500001", occupation="Farmer", livelihood_sector="AGRICULTURE",
    household_size="4", income_band="B2", employment_details="")


def new_citizen(db, name="Priya Test", login="9111111111", **profile_changes):
    """Register a citizen and (unless profile_changes is None) save a complete profile."""
    account = auth.register_citizen(db, name, login, "Sunrise2026", "Sunrise2026")
    if profile_changes is not None:
        profile_service.save_profile(db, account["user_id"], {**GOOD_PROFILE, "full_name": name, **profile_changes})
    return account


def png_bytes(size=(40, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (200, 180, 150)).save(buffer, "PNG")
    return buffer.getvalue()


def jpeg_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), (10, 90, 60)).save(buffer, "JPEG")
    return buffer.getvalue()


def pdf_bytes(pages=1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


FARM_FORM = {
    "common": {"mobile": "9111111111", "district": "Demo North", "locality": "Sample Village 1",
               "annual_household_income": "150000", "livelihood_sector": "AGRICULTURE"},
    "scheme": {"landholding_acres": "3", "land_tenure": "OWNED", "main_crop": "Paddy"},
    "documents": {"IDENTITY_PROOF": {"name_on_document": "Priya Test", "issue_date": "2024-01-01"},
                  "INCOME_CERTIFICATE": {"name_on_document": "Priya Test", "issue_date": "2026-10-01"},
                  "LAND_RECORD": {"name_on_document": "Priya Test", "issue_date": "2026-01-01"}},
}


def ready_farm_draft(db, user_id, upload=True):
    """A DEMO-FARM draft with every field filled and every document uploaded."""
    from src import application_service as apps, upload_service as up
    draft = apps.start_draft(db, user_id, "DEMO-FARM")
    apps.save_draft(db, user_id, draft["draft_id"], FARM_FORM)
    if upload:
        for rtype in FARM_FORM["documents"]:
            up.save_upload(db, user_id, draft["draft_id"], rtype, f"{rtype.lower()}.png", png_bytes())
    return draft["draft_id"]
