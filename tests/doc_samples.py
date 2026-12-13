"""Synthetic sample documents for the document-verification tests. All people and records are fictional."""

from pathlib import Path

from src.demo_documents import text_pdf  # noqa: F401  (re-exported for the tests)

SAMPLE_DIR = Path(__file__).parent / "sample_documents"


# The PDF writer is shared with the app's demonstration samples (src/demo_documents.py).


def land_record(name="Priya Test", acres="3.00", date="01/06/2026") -> bytes:
    return text_pdf(["DEMO STATE REVENUE DEPARTMENT (SYNTHETIC SAMPLE)", "PATTADAR PASSBOOK - LAND RECORD EXTRACT",
                     f"Name of Pattadar: {name}", "Village: Sample Village 1", "Survey No: 123/4A",
                     f"Extent: {acres} Acres", f"Date of issue: {date}", "This is a fictional document for testing."])


def lease_agreement(lessee="Priya Test", acres="3.00", date="15/03/2026") -> bytes:
    return text_pdf(["LAND LEASE AGREEMENT (SYNTHETIC SAMPLE)", "Name of the Lessor: Ravi Owner",
                     f"Name of the Lessee: {lessee}", "Survey No: 88/2", f"Leased extent: {acres} acres",
                     "Period: 3 years", f"Date of issue: {date}", "This is a fictional document for testing."])


def electricity_bill(name="Priya Test") -> bytes:
    return text_pdf(["DEMO POWER DISTRIBUTION COMPANY (SYNTHETIC SAMPLE)", "ELECTRICITY BILL",
                     f"Consumer Name: {name}", "Meter No: 55555", "Units consumed: 120 kWh",
                     "Energy charges: INR 640", "Bill date: 05/11/2026"])


def identity_card(name="Priya Test") -> bytes:
    return text_pdf(["DEMO STATE IDENTITY CARD (SYNTHETIC SAMPLE)", f"Name: {name}", "Date of birth: 01/01/1990",
                     "Card holder address: Sample Village 1", "Date of issue: 01/01/2024"])


SAMPLES = {"sample_land_record.pdf": land_record, "sample_lease_agreement.pdf": lease_agreement,
           "wrong_electricity_bill.pdf": electricity_bill, "sample_identity_document.pdf": identity_card}


if __name__ == "__main__":
    SAMPLE_DIR.mkdir(exist_ok=True)
    for name, make in SAMPLES.items():
        (SAMPLE_DIR / name).write_bytes(make())
        print("wrote", SAMPLE_DIR / name)
