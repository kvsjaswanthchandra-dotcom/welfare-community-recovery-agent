"""Document checks for one application.

Goes in:   the applicant's name, the application's documents, the scheme rules and
           the date to check against.
Comes out: a list of (Finding, document_id). document_id is None for a missing one.

Only the latest document of each required type is checked, so a replaced document
is no longer reported. Every check that has the information it needs is run, so one
document can have several problems. Expiry uses the validity of the document that
was really provided. If the rules give that type no validity, expiry is not checked.
"""

from datetime import date

from src.validation import Finding


def _plain(name: str) -> str:
    """Ignore capitals, full stops and extra spaces when comparing names."""
    return " ".join(name.replace(".", " ").split()).casefold()


def latest_by_type(documents: list) -> dict:
    latest = {}
    for document in sorted(documents, key=lambda d: (d["recorded_at"], d["document_id"])):
        latest[document["required_type"]] = document
    return latest


def check_documents(
    applicant_name: str, documents: list, rules: dict, as_of: date
) -> list[tuple[Finding, int | None]]:
    results: list[tuple[Finding, int | None]] = []
    latest = latest_by_type(documents)

    def add(code: str, required_type: str, evidence: str) -> None:
        document = latest.get(required_type)
        finding = Finding(code=code, field=required_type, evidence=evidence)
        results.append((finding, document["document_id"] if document else None))

    for required_type in rules["required_documents"]:
        document = latest.get(required_type)

        if document is None:
            add("DOC_MISSING", required_type, f"No {required_type} is recorded.")
            continue

        actual_type = document["actual_type"]
        if actual_type != required_type:
            add("DOC_WRONG_TYPE", required_type,
                f"{required_type} was asked for but {actual_type} was provided.")

        valid_for = rules["required_documents"].get(actual_type, {}).get("valid_for_days")
        if valid_for is not None and document["issue_date"]:
            age = (as_of - date.fromisoformat(document["issue_date"])).days
            if age > valid_for:
                add("DOC_EXPIRED", required_type,
                    f"{actual_type} issued on {document['issue_date']} is {age} days old. "
                    f"The accepted validity is {valid_for} days.")

        # The names themselves are personal data, so they are left out of the evidence.
        # Documents that carry no name (name_must_match false) are not compared.
        must_match = rules["required_documents"].get(required_type, {}).get("name_must_match", True)
        if must_match and _plain(document["name_on_document"]) != _plain(applicant_name):
            add("DOC_NAME_MISMATCH", required_type,
                f"The name on the document given as {required_type} differs from "
                "the name on the application.")

    return results
