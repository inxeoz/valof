from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, IdMixin, TimestampMixin, now_text


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    supabase_auth_user_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_verified_at: Mapped[str | None] = mapped_column(Text)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    memberships: Mapped[list["CompanyMembership"]] = relationship(back_populates="user", foreign_keys="CompanyMembership.user_id")

    @property
    def company_id(self):
        active = [item.company_id for item in self.memberships if item.is_active]
        return active[0] if active else None


class CandidateProfile(IdMixin, TimestampMixin, Base):
    __tablename__ = "candidate_profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    full_name: Mapped[str] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)


class Company(IdMixin, TimestampMixin, Base):
    __tablename__ = "companies"
    legal_name: Mapped[str] = mapped_column(Text)
    brand_name: Mapped[str | None] = mapped_column(Text)
    cin: Mapped[str | None] = mapped_column(Text, unique=True)
    gstin: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    registered_address: Mapped[str | None] = mapped_column(Text)
    registration_date: Mapped[str | None] = mapped_column(Text)
    company_status: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    industry_class: Mapped[str | None] = mapped_column(Text)
    enrollment_status: Mapped[str] = mapped_column(Text, default="ENROLLED")
    snapshot_status: Mapped[str] = mapped_column(Text, default="NOT_CHECKED")
    snapshot_dataset_date: Mapped[str | None] = mapped_column(Text)
    snapshot_retrieved_at: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class CompanyMembership(IdMixin, TimestampMixin, Base):
    __tablename__ = "company_memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id"),
        Index("ix_memberships_one_active_company", "user_id", unique=True, sqlite_where=text("is_active = 1"), postgresql_where=text("is_active = true")),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    user: Mapped[User] = relationship(back_populates="memberships", foreign_keys=[user_id])


class SessionRevocation(Base):
    __tablename__ = "session_revocations"
    jti: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    revoked_at: Mapped[str] = mapped_column(Text, default=now_text)
    expires_at: Mapped[str] = mapped_column(Text)


class AuthSession(IdMixin, Base):
    __tablename__ = "auth_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    supabase_refresh_token: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[str] = mapped_column(Text)
    revoked_at: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, default=now_text)


class IdCounter(Base):
    __tablename__ = "id_counters"
    name: Mapped[str] = mapped_column(Text, primary_key=True)
    next_value: Mapped[int] = mapped_column(Integer, default=1)


class Offer(IdMixin, TimestampMixin, Base):
    __tablename__ = "offers"
    __table_args__ = (
        Index("ix_offers_candidate_created", "candidate_user_id", "created_at"),
        Index("ix_offers_company_created", "company_id", "created_at"),
        Index("ix_offers_authenticity", "authenticity_status", "lifecycle_status"),
        Index("ix_offers_trust_id_search", "offer_trust_id"),
    )
    offer_trust_id: Mapped[str] = mapped_column(Text, unique=True)
    candidate_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.id"))
    company_legal_name_submitted: Mapped[str] = mapped_column(Text)
    cin: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    gstin: Mapped[str | None] = mapped_column(Text)
    candidate_full_name_submitted: Mapped[str] = mapped_column(Text)
    hr_email: Mapped[str | None] = mapped_column(Text)
    issuer_name: Mapped[str | None] = mapped_column(Text)
    job_title: Mapped[str] = mapped_column(Text)
    department: Mapped[str | None] = mapped_column(Text)
    employment_type: Mapped[str | None] = mapped_column(Text)
    work_mode: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(Text, default="INR")
    ctc_paise: Mapped[int | None] = mapped_column(Integer)
    fixed_paise: Mapped[int | None] = mapped_column(Integer)
    variable_paise: Mapped[int | None] = mapped_column(Integer)
    joining_bonus_paise: Mapped[int | None] = mapped_column(Integer)
    other_components_paise: Mapped[int | None] = mapped_column(Integer)
    issue_date: Mapped[str] = mapped_column(Text)
    acceptance_deadline: Mapped[str | None] = mapped_column(Text)
    joining_date: Mapped[str | None] = mapped_column(Text)
    submission_source: Mapped[str] = mapped_column(Text)
    authenticity_status: Mapped[str] = mapped_column(Text, default="PENDING_VERIFICATION")
    lifecycle_status: Mapped[str] = mapped_column(Text, default="OFFERED")
    processing_status: Mapped[str] = mapped_column(Text, default="QUEUED")
    completed_at: Mapped[str | None] = mapped_column(Text)
    versions: Mapped[list["OfferVersion"]] = relationship(back_populates="offer")


class OfferVersion(IdMixin, Base):
    __tablename__ = "offer_versions"
    __table_args__ = (UniqueConstraint("offer_id", "version_no"),)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    version_no: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(Text)
    payload_json: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(Text, default=now_text)
    offer: Mapped[Offer] = relationship(back_populates="versions")


class OfferDocument(IdMixin, TimestampMixin, Base):
    __tablename__ = "offer_documents"
    __table_args__ = (Index("ix_documents_offer", "offer_id"), Index("ix_documents_sha256", "sha256"))
    offer_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    uploader_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    original_filename: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(Text)
    page_count: Mapped[int] = mapped_column(Integer)
    pdf_metadata_json: Mapped[str | None] = mapped_column(Text)
    quote_id: Mapped[str | None] = mapped_column(Text)
    quote_credits: Mapped[int | None] = mapped_column(Integer)
    ingestion_state: Mapped[str] = mapped_column(Text, default="UPLOADED")


class OfferExtractedField(IdMixin, Base):
    __tablename__ = "offer_extracted_fields"
    __table_args__ = (Index("ix_extracted_offer_field", "offer_id", "field_name"),)
    offer_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    document_id: Mapped[str] = mapped_column(ForeignKey("offer_documents.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(Text)
    value_text: Mapped[str | None] = mapped_column(Text)
    source_page: Mapped[int | None] = mapped_column(Integer)
    source_text: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    extraction_method: Mapped[str] = mapped_column(Text)
    model_name: Mapped[str | None] = mapped_column(Text)
    mapping_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, default=now_text)


class IssuanceRecord(IdMixin, Base):
    __tablename__ = "issuance_records"
    __table_args__ = (UniqueConstraint("offer_id", "version_no"),)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"))
    issuer_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    fields_json: Mapped[str] = mapped_column(Text)
    issued_at: Mapped[str] = mapped_column(Text, default=now_text)
    revoked_at: Mapped[str | None] = mapped_column(Text)


class VerificationCheck(IdMixin, Base):
    __tablename__ = "verification_checks"
    __table_args__ = (Index("ix_checks_offer_code", "offer_id", "check_code"),)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    check_code: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(Text)
    expected_json: Mapped[str | None] = mapped_column(Text)
    observed_json: Mapped[str | None] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, default=now_text)


class VerificationEvidence(IdMixin, Base):
    __tablename__ = "verification_evidence"
    __table_args__ = (
        UniqueConstraint("offer_id", "source_type", "source_ref", "field_name"),
        Index("ix_evidence_offer_source", "offer_id", "source_type", "retrieved_at"),
    )
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    check_id: Mapped[str | None] = mapped_column(ForeignKey("verification_checks.id", ondelete="SET NULL"))
    source_type: Mapped[str] = mapped_column(Text)
    source_ref: Mapped[str] = mapped_column(Text)
    field_name: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    observed_value: Mapped[str | None] = mapped_column(Text)
    limitation: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[str] = mapped_column(Text, default=now_text)
    snapshot_at: Mapped[str | None] = mapped_column(Text)
    raw_ref: Mapped[str | None] = mapped_column(Text)
    model_name: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, default=now_text)


class VerificationRequest(IdMixin, TimestampMixin, Base):
    __tablename__ = "verification_requests"
    __table_args__ = (
        Index("ix_requests_company_state", "company_id", "state", "expires_at"),
        Index("ix_requests_offer", "offer_id"),
    )
    request_display_id: Mapped[str] = mapped_column(Text, unique=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.id"))
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    recipient_email: Mapped[str] = mapped_column(Text)
    channel_source: Mapped[str] = mapped_column(Text)
    consent_id: Mapped[str | None] = mapped_column(ForeignKey("consents.id", ondelete="SET NULL"))
    requested_fields_json: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, default="AWAITING_RESPONSE")
    confirmed_fields_json: Mapped[str | None] = mapped_column(Text)
    response_reason: Mapped[str | None] = mapped_column(Text)
    responded_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[str] = mapped_column(Text)
    responded_at: Mapped[str | None] = mapped_column(Text)


class ProcessingJob(IdMixin, Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (Index("ix_jobs_state_created", "state", "created_at"),)
    offer_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    document_id: Mapped[str | None] = mapped_column(ForeignKey("offer_documents.id", ondelete="CASCADE"))
    job_type: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, default="QUEUED")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2)
    payload_json: Mapped[str] = mapped_column(Text)
    error_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, default=now_text)
    started_at: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[str | None] = mapped_column(Text)


class ExternalCache(Base):
    __tablename__ = "external_cache"
    __table_args__ = (Index("ix_cache_expires", "expires_at"),)
    cache_key: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    payload_json: Mapped[str] = mapped_column(Text)
    raw_ref: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[str] = mapped_column(Text, default=now_text)
    expires_at: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[str | None] = mapped_column(Text)


class Consent(IdMixin, TimestampMixin, Base):
    __tablename__ = "consents"
    __table_args__ = (
        Index("ix_consents_candidate_state", "candidate_user_id", "state", "expires_at"),
        Index("ix_consents_requester", "requester_user_id", "state"),
    )
    consent_display_id: Mapped[str] = mapped_column(Text, unique=True)
    offer_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    candidate_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    requester_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str] = mapped_column(Text)
    requested_fields_json: Mapped[str] = mapped_column(Text)
    approved_fields_json: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, default="REQUESTED")
    reason: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[str] = mapped_column(Text)
    revoked_at: Mapped[str | None] = mapped_column(Text)


class CompensationSharingGrant(IdMixin, Base):
    __tablename__ = "compensation_sharing_grants"
    consent_id: Mapped[str] = mapped_column(ForeignKey("consents.id", ondelete="CASCADE"))
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    grantor_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    grantee_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"))
    fields_json: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)
    issued_at: Mapped[str] = mapped_column(Text, default=now_text)
    expires_at: Mapped[str] = mapped_column(Text)
    revoked_at: Mapped[str | None] = mapped_column(Text)


class ReviewFlag(IdMixin, Base):
    __tablename__ = "review_flags"
    __table_args__ = (
        Index("ix_review_flags_offer_state", "offer_id", "state"),
        Index("ix_review_flags_assignee_state", "assignee_user_id", "state"),
    )
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    reason_code: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text)
    source_evidence_id: Mapped[str | None] = mapped_column(ForeignKey("verification_evidence.id", ondelete="SET NULL"))
    state: Mapped[str] = mapped_column(Text, default="OPEN")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    assignee_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(Text, default=now_text)
    cleared_at: Mapped[str | None] = mapped_column(Text)


class FraudReport(IdMixin, TimestampMixin, Base):
    __tablename__ = "fraud_reports"
    __table_args__ = (Index("ix_fraud_reports_state", "state", "created_at"),)
    report_display_id: Mapped[str] = mapped_column(Text, unique=True)
    offer_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id", ondelete="SET NULL"))
    reporter_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    subject_type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str] = mapped_column(Text)
    allegation: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, default="REPORTED")


class FraudCase(IdMixin, TimestampMixin, Base):
    __tablename__ = "fraud_cases"
    __table_args__ = (Index("ix_fraud_cases_reviewer", "assigned_reviewer_user_id", "state"),)
    case_display_id: Mapped[str] = mapped_column(Text, unique=True)
    report_id: Mapped[str] = mapped_column(ForeignKey("fraud_reports.id", ondelete="CASCADE"), unique=True)
    subject_type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str] = mapped_column(Text)
    assigned_reviewer_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    state: Mapped[str] = mapped_column(Text, default="UNDER_REVIEW")
    evidence_json: Mapped[str] = mapped_column(Text)
    finding_text: Mapped[str | None] = mapped_column(Text)
    reason_text: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[str | None] = mapped_column(Text)
    notified_at: Mapped[str | None] = mapped_column(Text)


class FraudRegistryFinding(IdMixin, Base):
    __tablename__ = "fraud_registry_findings"
    __table_args__ = (Index("ix_registry_findings_case_active", "case_id", "active"),)
    case_id: Mapped[str] = mapped_column(ForeignKey("fraud_cases.id", ondelete="CASCADE"))
    subject_type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str] = mapped_column(Text)
    finding: Mapped[str] = mapped_column(Text)
    evidence_references: Mapped[str] = mapped_column(Text)
    reviewer_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(Text, default=now_text)


class Appeal(IdMixin, Base):
    __tablename__ = "appeals"
    appeal_display_id: Mapped[str] = mapped_column(Text, unique=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("fraud_cases.id", ondelete="CASCADE"), unique=True)
    appellant_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    grounds: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, default="SUBMITTED")
    decided_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[str] = mapped_column(Text, default=now_text)
    decided_at: Mapped[str | None] = mapped_column(Text)


class AuditLog(IdMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_occurred", "occurred_at"), Index("ix_audit_subject", "subject_type", "subject_id"))
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor: Mapped[User | None] = relationship(foreign_keys=[actor_user_id])
    actor_type: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    subject_type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str] = mapped_column(Text)
    offer_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id", ondelete="SET NULL"))
    metadata_json: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[str] = mapped_column(Text, default=now_text)
    request_id: Mapped[str] = mapped_column(Text)
    ip_hash: Mapped[str | None] = mapped_column(Text)
    user_agent_hash: Mapped[str | None] = mapped_column(Text)
