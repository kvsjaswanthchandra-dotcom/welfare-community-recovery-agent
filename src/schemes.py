"""The scheme catalogue: reads and checks data/config/schemes.json.

Goes in:   a scheme ID.
Comes out: the scheme's details for the catalogue, or its rules for the recovery engine.

Every scheme, criterion and limit here is a fictional demo assumption, not an official
rule. The file is checked when it is loaded: a typo, an unknown rule type or an unknown
livelihood sector stops the load instead of being silently ignored.

AP-CLSS is the legacy scheme of the 75 synthetic applications. Its rules still come from
data/processed/scheme_rules.json, unchanged. It is not published, so it never appears in
the catalogue.
"""

import copy
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from src.models import LivelihoodSector
from src.validation import PROJECT_ROOT, load_json

SCHEMES_PATH = PROJECT_ROOT / "data" / "config" / "schemes.json"
LEGACY_SCHEME_ID = "AP-CLSS"
COMMON_STAGES = "common.stages"


class UnknownScheme(KeyError):
    """No scheme with that ID is configured."""


class SchemeNotApproved(Exception):
    """The scheme configuration has not been approved, so its rules must not be used."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Rule(_Strict):
    type: Literal["one_of", "equals", "at_most", "at_least", "between"]
    value: float | bool | None = None
    min: float | None = None
    max: float | None = None
    values: list[str] | None = None
    values_from: Literal["common.district_choices"] | None = None

    @model_validator(mode="after")
    def _has_what_it_needs(self):
        if self.type == "one_of" and not (self.values or self.values_from):
            raise ValueError("a one_of rule needs values or values_from")
        if self.type == "equals" and self.value is None:
            raise ValueError("an equals rule needs a value")
        if self.type == "between" and (self.min is None or self.max is None or self.min > self.max):
            raise ValueError("a between rule needs min and max, with min not above max")
        if self.type in ("at_most", "at_least") and (
                isinstance(self.value, bool) or not isinstance(self.value, (int, float))):
            raise ValueError(f"an {self.type} rule needs a number")
        return self


class Criterion(_Strict):
    id: str
    question: str
    answer_type: Literal["choice", "number", "yes_no_unsure"]
    choices_from: Literal["all_sectors", "common.district_choices"] | None = None
    allow_other: bool = False
    min: float | None = None
    max: float | None = None
    # "profile" answers come from the saved citizen profile; "screening" ones are asked
    # when the citizen checks eligibility.
    source: Literal["profile", "screening"] = "screening"
    rule: Rule
    summary: str


class FormField(_Strict):
    key: str
    label: str
    section: Literal["applicant", "household_income", "livelihood", "scheme_specific"]
    type: Literal["text", "number", "choice", "mobile"]
    required: bool
    editable: bool = True
    min: float | None = None
    max: float | None = None
    max_length: int | None = None
    choices: list[str] | None = None
    choices_from: Literal["common.district_choices", "scheme.allowed_sectors"] | None = None
    prefill_from: str | None = None
    stored_in: str | None = None

    @model_validator(mode="after")
    def _choice_has_choices(self):
        if self.type == "choice" and not (self.choices or self.choices_from):
            raise ValueError(f"choice field {self.key} has no choices")
        return self


class AcceptedDocument(_Strict):
    """One kind of document that may be uploaded for a requirement (see document_verification.KINDS)."""
    kind: str
    # Only accepted when the application's land_tenure answer is one of these (for example a lease).
    allowed_when_land_tenure: list[str] | None = None


class DocumentRule(_Strict):
    label: str
    valid_for_days: int | None
    name_must_match: bool = True
    # Which kinds of document satisfy this requirement. Empty: any document is checked by hand.
    accepted_documents: list[AcceptedDocument] = []
    # Fields Python must find on the document and compare with the application.
    check_fields: list[Literal["holder_name", "land_extent"]] = []


class StageRule(_Strict):
    max_days: int | None
    bank_details_required: bool


class Scheme(_Strict):
    version: str
    published: bool
    name: str
    icon: str = ""  # a Material Symbols name
    short_purpose: str
    purpose: str
    intended_group: str
    allowed_sectors: list[LivelihoodSector]
    demo_assumptions: list[str]
    restrictions: list[str] = []
    eligibility_criteria: list[Criterion]
    form_fields: list[FormField]
    required_documents: dict[str, DocumentRule]
    stages_from: Literal["common.stages"]

    @model_validator(mode="after")
    def _ids_are_unique(self):
        for label, keys in (("criterion", [c.id for c in self.eligibility_criteria]),
                            ("form field", [f.key for f in self.form_fields])):
            if len(keys) != len(set(keys)):
                raise ValueError(f"{self.name}: a {label} ID is used twice")
        if not self.required_documents:
            raise ValueError(f"{self.name}: no required documents")
        return self


class LegacyScheme(_Strict):
    rules_file: str
    published: Literal[False]
    reason: str


class Approval(_Strict):
    status: Literal["PROPOSED", "APPROVED"]
    approved_by: str | None
    approved_on: str | None
    note: str


class IncomeBand(_Strict):
    code: str
    label: str
    min: int
    max: int | None


class Common(_Strict):
    state: str
    coverage_notice: str
    income_bands: list[IncomeBand]
    district_choices: list[str]
    upload_rules: dict
    stages: dict[str, StageRule]
    applicant_fields: list[FormField]


class SchemeConfig(_Strict):
    config_version: str
    approval: Approval
    notice: str
    legacy_schemes: dict[str, LegacyScheme]
    common: Common
    schemes: dict[str, Scheme]

    @model_validator(mode="after")
    def _ids_do_not_clash(self):
        if set(self.schemes) & set(self.legacy_schemes):
            raise ValueError("a scheme ID is both a new and a legacy scheme")
        return self


# --- loading ------------------------------------------------------------------------


@lru_cache(maxsize=4)
def load_scheme_config(path: Path | str = SCHEMES_PATH) -> SchemeConfig:
    """Read and check the file once. Raises pydantic.ValidationError if it is wrong."""
    return SchemeConfig.model_validate(load_json(Path(path)))


@lru_cache(maxsize=8)
def _legacy_rules(rules_file: str) -> dict:
    return load_json(PROJECT_ROOT / rules_file)


def is_approved(config: SchemeConfig | None = None) -> bool:
    return (config or load_scheme_config()).approval.status == "APPROVED"


def require_approved(config: SchemeConfig | None = None) -> None:
    """Eligibility and application forms call this before using any criterion or field."""
    if not is_approved(config):
        raise SchemeNotApproved("The scheme configuration is a proposal and is not approved yet.")


# --- catalogue ----------------------------------------------------------------------


def list_published_schemes(config: SchemeConfig | None = None) -> list[tuple[str, Scheme]]:
    config = config or load_scheme_config()
    return [(scheme_id, s) for scheme_id, s in config.schemes.items() if s.published]


def get_scheme(scheme_id: str, config: SchemeConfig | None = None) -> Scheme:
    """A published scheme for the catalogue. Legacy and unknown IDs are refused."""
    config = config or load_scheme_config()
    scheme = config.schemes.get(scheme_id)
    if scheme is None or not scheme.published:
        raise UnknownScheme(scheme_id)
    return scheme


def scheme_name(scheme_id: str, config: SchemeConfig | None = None) -> str:
    """A readable name for any stored scheme ID, including the legacy one."""
    config = config or load_scheme_config()
    if scheme_id in config.schemes:
        return config.schemes[scheme_id].name
    if scheme_id in config.legacy_schemes:
        return scheme_id
    return scheme_id


# --- rules for the recovery engine --------------------------------------------------


def get_scheme_rules(scheme_id: str, config: SchemeConfig | None = None) -> dict:
    """The rules in the shape the engine expects: scheme_id, notice, stages, required_documents.

    For AP-CLSS this is exactly the content of data/processed/scheme_rules.json.
    A copy is returned, so a caller cannot change the cached rules by mistake.
    """
    config = config or load_scheme_config()
    if scheme_id in config.legacy_schemes:
        return copy.deepcopy(_legacy_rules(config.legacy_schemes[scheme_id].rules_file))
    scheme = config.schemes.get(scheme_id)
    if scheme is None:
        raise UnknownScheme(scheme_id)
    return {
        "scheme_id": scheme_id,
        "version": scheme.version,
        "notice": config.notice,
        "stages": {name: rule.model_dump() for name, rule in config.common.stages.items()},
        "required_documents": {name: rule.model_dump()
                               for name, rule in scheme.required_documents.items()},
    }


def all_stage_names(config: SchemeConfig | None = None) -> list[str]:
    """Every stage of every scheme, legacy first, without repeats."""
    config = config or load_scheme_config()
    names: list[str] = []
    for scheme_id in [*config.legacy_schemes, *config.schemes]:
        for stage in get_scheme_rules(scheme_id, config)["stages"]:
            if stage not in names:
                names.append(stage)
    return names
