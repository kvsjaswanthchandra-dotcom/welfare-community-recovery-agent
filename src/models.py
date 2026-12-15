
from datetime import date
from enum import Enum

from pydantic import BaseModel


class LivelihoodSector(str, Enum):
    AGRICULTURE = "AGRICULTURE"
    LIVESTOCK_DAIRY = "LIVESTOCK_DAIRY"
    ARTISAN_HANDICRAFT = "ARTISAN_HANDICRAFT"
    SMALL_BUSINESS = "SMALL_BUSINESS"
    STREET_VENDOR = "STREET_VENDOR"
    SELF_EMPLOYED = "SELF_EMPLOYED"
    SERVICE_WORKER = "SERVICE_WORKER"
    HOME_BASED = "HOME_BASED"


class ApplicationStatus(str, Enum):
    SUBMITTED = "SUBMITTED"
    ACTIVE = "ACTIVE"
    WITHDRAWN_BY_APPLICANT = "WITHDRAWN_BY_APPLICANT"
    CLOSED = "CLOSED"


class Application(BaseModel):
    application_id: str
    applicant_id: str
    name: str
    date_of_birth: date

    livelihood_sector: LivelihoodSector
    annual_household_income: float

    mobile: str
    district: str
    locality: str | None = None

    application_date: date
    current_stage: str
    last_stage_update_date: date

    application_status: ApplicationStatus

    scheme_id: str

    bank_reference: str | None = None
    ifsc_reference: str | None = None
    bank_account_status: str | None = None
