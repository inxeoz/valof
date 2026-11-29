import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator


def validate_email(value: str) -> str:
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("invalid email address")
    return value.lower()


Email = Annotated[str, AfterValidator(validate_email)]
Role = Literal["CANDIDATE", "HR", "REVIEWER", "ADMIN"]


def validate_password(value: str) -> str:
    if len(value) < 12 or not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValueError("Password must be at least 12 characters and include a letter and a digit.")
    return value


StrongPassword = Annotated[str, Field(min_length=12, max_length=128), AfterValidator(validate_password)]
MembershipRole = Literal["COMPANY_ADMIN", "ISSUER", "VERIFIER"]
EmploymentType = Literal["FULL_TIME", "PART_TIME", "INTERNSHIP", "CONTRACT"]
WorkMode = Literal["ON_SITE", "HYBRID", "REMOTE"]
AuthenticityStatus = Literal["VERIFIED", "PARTIALLY_VERIFIED", "PENDING_VERIFICATION", "UNVERIFIABLE", "REJECTED"]
LifecycleStatus = Literal["OFFERED", "ACCEPTED", "DECLINED", "WITHDRAWN", "JOINED", "EXPIRED"]
ProcessingStatus = Literal["QUEUED", "PROCESSING", "COMPLETED", "FAILED"]
Purpose = Literal["DOCUMENT_ANALYSIS", "COMPANY_CONTACT", "COMPENSATION_SHARING"]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def iso_date(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as error:
            raise ValueError("date must use ISO YYYY-MM-DD format") from error
    return value


def iso_datetime(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError("datetime must use ISO-8601 format") from error
    return value


def paise(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("money must be an integer paise amount or INR decimal string")
    if isinstance(value, int):
        result = value
    elif isinstance(value, str):
        try:
            amount = Decimal(value)
        except InvalidOperation as error:
            raise ValueError("invalid money value") from error
        if amount.as_tuple().exponent < -2:
            raise ValueError("money has more than two decimal places")
        result = int(amount * 100)
    else:
        raise ValueError("money must be an integer paise amount or INR decimal string")
    if result < 0:
        raise ValueError("money cannot be negative")
    return result


class RegisterRequest(RequestModel):
    email: Email
    password: StrongPassword
    full_name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=40)


class LoginRequest(RequestModel):
    email: Email
    password: str = Field(min_length=1, max_length=128)


class ProfilePatch(RequestModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=200)


class CompanyCreate(RequestModel):
    _dates = field_validator("registration_date", mode="before")(iso_date)
    legal_name: str = Field(min_length=1, max_length=300)
    brand_name: str | None = None
    cin: str | None = Field(default=None, max_length=40)
    gstin: str | None = Field(default=None, max_length=40)
    website: str | None = Field(default=None, max_length=300)
    registered_address: str | None = None
    registration_date: date | None = None
    state: str | None = None
    industry_class: str | None = None


class CompanyPatch(RequestModel):
    brand_name: str | None = None
    gstin: str | None = None
    website: str | None = None
    registered_address: str | None = None
    state: str | None = None
    industry_class: str | None = None


class MemberCreate(RequestModel):
    email: Email
    role: MembershipRole


class MemberPatch(RequestModel):
    role: MembershipRole | None = None
    is_active: bool | None = None


class OfferFields(RequestModel):
    _dates = field_validator("issue_date", "acceptance_deadline", "joining_date", mode="before")(iso_date)
    company_legal_name: str = Field(min_length=1, max_length=300)
    company_id: str | None = None
    cin: str | None = Field(default=None, max_length=40)
    website: str | None = Field(default=None, max_length=300)
    gstin: str | None = Field(default=None, max_length=40)
    hr_email: Email | None = None
    candidate_full_name: str = Field(min_length=1, max_length=200)
    job_title: str = Field(min_length=1, max_length=200)
    department: str | None = None
    employment_type: EmploymentType | None = None
    work_mode: WorkMode | None = None
    currency: Literal["INR"] = "INR"
    ctc_paise: int | str | None = None
    fixed_paise: int | str | None = None
    variable_paise: int | str | None = None
    joining_bonus_paise: int | str | None = None
    other_components_paise: int | str | None = None
    issue_date: date
    acceptance_deadline: date | None = None
    joining_date: date | None = None
    document_id: str | None = None
    analysis_consent_id: str | None = None

    @field_validator("ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise", mode="before")
    @classmethod
    def money(cls, value):
        return paise(value)


class StructuredOfferRequest(OfferFields):
    pass


class IssueOfferRequest(RequestModel):
    _dates = field_validator("issue_date", "acceptance_deadline", "joining_date", mode="before")(iso_date)
    candidate_email: Email
    job_title: str = Field(min_length=1, max_length=200)
    department: str | None = None
    employment_type: EmploymentType | None = None
    work_mode: WorkMode | None = None
    currency: Literal["INR"] = "INR"
    ctc_paise: int | str | None = None
    fixed_paise: int | str | None = None
    variable_paise: int | str | None = None
    joining_bonus_paise: int | str | None = None
    other_components_paise: int | str | None = None
    issue_date: date
    acceptance_deadline: date | None = None
    joining_date: date | None = None
    issuer_name: str = Field(min_length=1, max_length=200)

    _money = field_validator("ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise", mode="before")(paise)


class IssuanceVersionRequest(RequestModel):
    fields: dict[str, Any]
    reason: str = Field(min_length=1, max_length=1000)


class LifecycleRequest(RequestModel):
    lifecycle_status: Literal["ACCEPTED", "DECLINED", "JOINED", "WITHDRAWN"]
    reason: str | None = None


class QuoteRequest(RequestModel):
    mime_type: Literal["application/pdf", "image/png", "image/jpeg"]
    size_bytes: int = Field(gt=0, le=10 * 1024 * 1024)
    page_count: int = Field(gt=0, le=1000)
    analysis_consent_id: str


class ConsentRequestCreate(RequestModel):
    _datetime = field_validator("expires_at", mode="before")(iso_datetime)
    offer_trust_id: str
    purpose: Purpose
    requested_fields: list[str] = Field(min_length=1, max_length=100)
    expires_at: datetime


class ConsentDecision(RequestModel):
    decision: Literal["APPROVED", "DENIED"]
    approved_fields: list[str] = Field(default_factory=list, max_length=100)
    reason: str | None = None

    @model_validator(mode="after")
    def approved_required(self) -> Self:
        if self.decision == "APPROVED" and not self.approved_fields:
            raise ValueError("approved_fields cannot be empty")
        return self


class ConsentRevoke(RequestModel):
    reason: str | None = None


class CompanyContactConsentCreate(RequestModel):
    _datetime = field_validator("expires_at", mode="before")(iso_datetime)
    purpose: Literal["COMPANY_CONTACT"] = "COMPANY_CONTACT"
    requested_fields: list[str] = Field(min_length=1, max_length=100)
    expires_at: datetime


class VerificationRequestCreate(RequestModel):
    consent_id: str
    company_id: str | None = None
    recipient_email: Email | None = None
    requested_fields: list[str] = Field(min_length=1, max_length=100)
    purpose: str = Field(min_length=1, max_length=300)


class VerificationResponse(RequestModel):
    outcome: Literal["CONFIRMED", "PARTIALLY_CONFIRMED", "DENIED", "UNABLE_TO_VERIFY"]
    confirmed_fields: list[str] = Field(default_factory=list, max_length=100)
    reason: str | None = Field(default=None, max_length=1000)


class FraudReportCreate(RequestModel):
    offer_id: str | None = None
    subject_type: Literal["CANDIDATE", "HR_USER", "COMPANY", "OFFER"]
    subject_id: str | None = None
    allegation: str = Field(min_length=20, max_length=5000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)


class ReviewDecision(RequestModel):
    decision: Literal["CLEAR_REVIEW_FLAG", "REJECT_OFFER", "ESCALATE_TO_FRAUD_CASE"]
    reason: str = Field(default="", max_length=2000)


class FraudDecision(RequestModel):
    decision: Literal["SUBSTANTIATED", "NOT_SUBSTANTIATED", "DISMISSED", "UPHELD", "OVERTURNED"]
    reason: str = Field(default="", max_length=2000)


class AppealCreate(RequestModel):
    grounds: str = Field(min_length=20, max_length=5000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=5)


class AdminUserCreate(RequestModel):
    email: Email
    password: StrongPassword
    full_name: str = Field(min_length=1, max_length=200)
    role: Literal["HR", "REVIEWER", "ADMIN"]
    company_id: str | None = None
    membership_role: MembershipRole = "COMPANY_ADMIN"


class AdminUserPatch(RequestModel):
    is_active: bool
