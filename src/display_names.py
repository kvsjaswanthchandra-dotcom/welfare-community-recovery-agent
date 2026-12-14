"""Display-only wording for a few sample values that are stored in the database.

The database is never rewritten: districts such as "Demo South", the supervisor's display name
and issue text written by older versions keep their stored values, and every rule and check
still compares those stored values. These helpers only change how such values read on screen.
"""

import re
from functools import lru_cache

# Stored district value -> label shown on screen.
DISTRICT_LABELS = {"Demo North": "North District", "Demo South": "South District", "Demo East": "East District",
                   "Demo West": "West District", "Demo Central": "Central District"}
PERSON_LABELS = {"Demo Supervisor": "Supervisor One"}


@lru_cache(maxsize=1)
def _scheme_names() -> dict[str, str]:
    try:
        from src.schemes import load_scheme_config
        return {sid: s.name for sid, s in load_scheme_config().schemes.items()}
    except Exception:  # noqa: BLE001 - wording must never break a page
        return {}


def _scheme(match: re.Match) -> str:
    return _scheme_names().get(match.group(0), match.group(0))


_RULES = [
    (re.compile(r"\bDemo (North|South|East|West|Central)\b"), lambda m: DISTRICT_LABELS[m.group(0)]),
    (re.compile(r"\bDemo Supervisor\b"), lambda m: PERSON_LABELS[m.group(0)]),
    (re.compile(r"\b(\d+)-day demo limit\b"), r"\1-day limit"),
    (re.compile(r"\bDEMO-(?:FARM|BIZ|LIVE)\b"), _scheme),        # scheme IDs in stored text
    (re.compile(r"\bDemo (?=[A-Z][a-z])"), ""),                    # older names: "Demo Farmer Support Scheme"
    (re.compile(r"\s*\(demo\)", re.IGNORECASE), ""),
]


def clean(value: object) -> str:
    """The text as it should read on screen. Names that only contain the letters (e.g. a surname) are
    left alone: only the separate word "Demo" in the sample values above is changed."""
    text = "" if value is None else str(value)
    if "demo" not in text.lower():
        return text
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text


def district(value: object) -> str:
    """Label for a stored district value (used as a select box format function)."""
    return DISTRICT_LABELS.get(str(value), clean(value))


def clean_rows(rows: list[dict]) -> list[dict]:
    """The same rows with every text cell cleaned, for tables."""
    return [{k: clean(v) if isinstance(v, str) else v for k, v in row.items()} for row in rows]
