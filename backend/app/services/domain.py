import json
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import select

from app.core.audit import audit, dump, load, next_display_id, parse_extraction_raw_ref
from app.core.config import settings
from app.core.errors import DomainError, sanitize_validation_errors
from app.core.security import create_session_token, iso, parse_iso, utcnow
from app.integrations.supabase_auth import SupabaseUnavailable, supabase_auth
from app.models import (
    AuthSession,
    CandidateProfile,
    Company,
    CompanyMembership,
    CompensationSharingGrant,
    Consent,
    IssuanceRecord,
    Offer,
    OfferDocument,
    OfferExtractedField,
    OfferVersion,
    ProcessingJob,
    SessionRevocation,
    User,
    VerificationEvidence,
)
from app.rules.decision import (
    MONEY_FIELDS,
    decide,
    offer_payload,
)
from app.schemas import StructuredOfferRequest
from app.services.duplicates import find_related_offers, flag_duplicate_offer
from app.services.ingestion import resolve_consent
from app.services.notifications import on_consent_event, on_lifecycle_changed, on_offer_submitted


def _commit(db):
    db.commit()


def ensure_one_active_membership(user, exclude_company_id=None):
    if user.role == "HR" and any(item.is_active and item.company_id != exclude_company_id for item in user.memberships):
        raise DomainError(400, "STATE_CONFLICT", "An HR User can have only one active Company membership.")


LOGIN_FAILURE_LIMIT = 5
LOGIN_FAILURE_WINDOW_SECONDS = 600
_login_failures = defaultdict(deque)


def _login_user(db, email):
    return db.scalar(select(User).where(User.email == email))


def _login_throttle_key(payload, ip):
    return payload.email.lower(), ip or "unknown"


def _check_login_throttle(db, payload, key, request_id=None, ip=None):
    failures = _login_failures[key]
    now = time.monotonic()
    while failures and failures[0] <= now - LOGIN_FAILURE_WINDOW_SECONDS:
        failures.popleft()
    user = _login_user(db, key[0])
    locked = bool(user and parse_iso(user.locked_until) and parse_iso(user.locked_until) > utcnow())
    if len(failures) >= LOGIN_FAILURE_LIMIT or locked:
        audit(db, actor_type="SYSTEM", action="LOGIN_THROTTLED", subject_type="USER", subject_id=payload.email.lower(), request_id=request_id, ip=ip)
        _commit(db)
        raise DomainError(429, "RATE_LIMITED", "Too many failed sign-in attempts. Try again later.")


def _record_login_failure(db, payload, key, request_id=None, ip=None):
    _login_failures[key].append(time.monotonic())
    user = _login_user(db, key[0])
    if user:
        user.failed_login_count = (user.failed_login_count or 0) + 1
        if len(_login_failures[key]) >= LOGIN_FAILURE_LIMIT:
            user.locked_until = iso(utcnow() + timedelta(minutes=10))
    audit(db, actor_type="SYSTEM", action="LOGIN_FAILED", subject_type="USER", subject_id=payload.email.lower(), request_id=request_id, ip=ip)
    _commit(db)


def register_candidate(db, payload, request_id=None):
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise DomainError(409, "CONFLICT", "An account with this email already exists.")
    try:
        remote = supabase_auth.register(payload.email, payload.password, payload.full_name, payload.phone)
    except SupabaseUnavailable as error:
        raise DomainError(502, "EXTERNAL_UNAVAILABLE", "Sign-up is unavailable right now. Try again later.") from error
    except DomainError as error:
        if error.details.get("status") == 409:
            raise DomainError(409, "CONFLICT", "An account with this email already exists. Sign in or use another email.") from error
        raise DomainError(409, "CONFLICT", "This account cannot be created. Check the details and try again.") from error
    supabase_id = remote.get("id")
    if not supabase_id:
        raise DomainError(409, "CONFLICT", "The account requires email confirmation before it can be used.")
    user = User(email=payload.email.lower(), supabase_auth_user_id=supabase_id, full_name=payload.full_name, role="CANDIDATE", phone=payload.phone, email_verified_at=iso() if remote.get("email_confirmed_at") else None)
    db.add(user)
    db.flush()
    db.add(CandidateProfile(user_id=user.id, full_name=payload.full_name, phone=payload.phone))
    audit(db, actor=user, actor_type="CANDIDATE", action="USER_REGISTERED", subject_type="USER", subject_id=user.id, request_id=request_id)
    _commit(db)
    return user


def login(db, payload, request_id=None, ip=None):
    key = _login_throttle_key(payload, ip)
    _check_login_throttle(db, payload, key, request_id, ip)
    try:
        tokens = supabase_auth.login(payload.email, payload.password)
    except SupabaseUnavailable as error:
        raise DomainError(502, "EXTERNAL_UNAVAILABLE", "Sign-in is unavailable right now. Try again later.") from error
    except DomainError as error:
        _record_login_failure(db, payload, key, request_id, ip)
        raise DomainError(401, "AUTH_INVALID_CREDENTIALS", "Email or password is incorrect.") from error
    _login_failures.pop(key, None)
    user = db.scalar(select(User).where(User.supabase_auth_user_id == tokens["user"]["id"]))
    if not user:
        remote = tokens["user"]
        user = User(email=remote["email"].lower(), supabase_auth_user_id=remote["id"], full_name=remote.get("user_metadata", {}).get("full_name", remote["email"]), role="CANDIDATE", email_verified_at=remote.get("email_confirmed_at"))
        db.add(user)
        db.flush()
        db.add(CandidateProfile(user_id=user.id, full_name=user.full_name, phone=remote.get("user_metadata", {}).get("phone")))
    if not user.is_active or user.locked_until and parse_iso(user.locked_until) > utcnow():
        _record_login_failure(db, payload, key, request_id, ip)
        raise DomainError(401, "AUTH_INVALID_CREDENTIALS", "Email or password is incorrect.")
    user.failed_login_count = 0
    user.locked_until = None
    token, csrf, expires = create_session_token(user)
    db.add(AuthSession(user_id=user.id, supabase_refresh_token=tokens["refresh_token"], expires_at=iso(expires)))
    audit(db, actor=user, actor_type=user.role, action="LOGIN_SUCCEEDED", subject_type="USER", subject_id=user.id, request_id=request_id, ip=ip)
    _commit(db)
    return user, token, csrf, expires


def logout(db, user, claims, request_id=None):
    expires = datetime.fromtimestamp(claims["exp"], UTC) if isinstance(claims["exp"], int) else utcnow()
    db.add(SessionRevocation(jti=claims["jti"], user_id=user.id, revoked_at=iso(), expires_at=iso(expires)))
    auth_session = db.scalar(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).order_by(AuthSession.created_at.desc()))
    if auth_session:
        auth_session.revoked_at = iso()
        try:
            supabase_auth.sign_out(auth_session.supabase_refresh_token)
        except DomainError:
            pass
    audit(db, actor=user, actor_type=user.role, action="LOGOUT", subject_type="USER", subject_id=user.id, request_id=request_id)
    _commit(db)


def update_profile(db, user, payload, request_id=None):
    for field in ("full_name", "phone", "location"):
        value = getattr(payload, field, None)
        if value is not None:
            setattr(user, field, value)
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    if profile:
        profile.full_name = user.full_name
        profile.phone = user.phone
        profile.location = user.location
    user.updated_at = iso()
    _commit(db)
    return {"user_id": user.id, "full_name": user.full_name, "phone": user.phone, "location": user.location, "email_verified": bool(user.email_verified_at)}


def create_company(db, actor, payload, request_id=None):
    if db.scalar(select(Company).where(Company.cin == payload.cin)) if payload.cin else False:
        raise DomainError(409, "CONFLICT", "A Company with this CIN already exists.")
    if actor.role == "HR":
        ensure_one_active_membership(actor)
    company = Company(**payload.model_dump(mode="json"), created_by_user_id=actor.id)
    db.add(company)
    db.flush()
    if actor.role == "HR":
        db.add(CompanyMembership(user_id=actor.id, company_id=company.id, role="COMPANY_ADMIN", approved_by_user_id=actor.id))
    audit(db, actor=actor, actor_type=actor.role, action="COMPANY_CREATED", subject_type="COMPANY", subject_id=company.id, request_id=request_id)
    _commit(db)
    return company


def patch_company(db, actor, company_id, payload, request_id=None):
    company = db.get(Company, company_id)
    if not company:
        raise DomainError(404, "NOT_FOUND", "Company not found.")
    if actor.role != "ADMIN":
        membership = next((item for item in actor.memberships if item.company_id == company_id and item.is_active), None)
        if not membership or membership.role != "COMPANY_ADMIN":
            raise DomainError(403, "AUTH_FORBIDDEN", "Company Admin access is required.")
    db.add(company)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(company, field, value)
    company.updated_at = iso()
    _commit(db)
    return company


def add_member(db, actor, company_id, payload, request_id=None):
    if actor.role != "ADMIN":
        membership = next((item for item in actor.memberships if item.company_id == company_id and item.is_active and item.role == "COMPANY_ADMIN"), None)
        if not membership:
            raise DomainError(403, "AUTH_FORBIDDEN", "Company Admin access is required.")
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or user.role != "HR":
        raise DomainError(404, "NOT_FOUND", "HR user not found.")
    ensure_one_active_membership(user, exclude_company_id=company_id)
    existing = db.scalar(select(CompanyMembership).where(CompanyMembership.user_id == user.id, CompanyMembership.company_id == company_id))
    if existing:
        raise DomainError(409, "CONFLICT", "This user is already a member.")
    row = CompanyMembership(user_id=user.id, company_id=company_id, role=payload.role, approved_by_user_id=actor.id)
    db.add(row)
    audit(db, actor=actor, actor_type=actor.role, action="MEMBERSHIP_CHANGED", subject_type="USER", subject_id=user.id, metadata={"company_id": company_id, "role": payload.role}, request_id=request_id)
    _commit(db)
    return row


def patch_member(db, actor, company_id, user_id, payload, request_id=None):
    if actor.role != "ADMIN":
        membership = next((item for item in actor.memberships if item.company_id == company_id and item.is_active and item.role == "COMPANY_ADMIN"), None)
        if not membership:
            raise DomainError(403, "AUTH_FORBIDDEN", "Company Admin access is required.")
    row = db.scalar(select(CompanyMembership).where(CompanyMembership.user_id == user_id, CompanyMembership.company_id == company_id))
    if not row:
        raise DomainError(404, "NOT_FOUND", "Membership not found.")
    if payload.role:
        row.role = payload.role
    if payload.is_active is False and row.role == "COMPANY_ADMIN":
        other = db.scalar(select(CompanyMembership).where(CompanyMembership.company_id == company_id, CompanyMembership.role == "COMPANY_ADMIN", CompanyMembership.is_active.is_(True), CompanyMembership.id != row.id))
        if not other:
            raise DomainError(400, "STATE_CONFLICT", "The last active Company Admin cannot be revoked.")
    if payload.is_active is True:
        ensure_one_active_membership(db.get(User, user_id), exclude_company_id=company_id)
    if payload.is_active is not None:
        row.is_active = payload.is_active
    row.updated_at = iso()
    audit(db, actor=actor, actor_type=actor.role, action="MEMBERSHIP_CHANGED", subject_type="USER", subject_id=user_id, metadata=payload.model_dump(exclude_unset=True), request_id=request_id)
    _commit(db)
    return row


def _company_for_offer(db, payload):
    if payload.company_id:
        company = db.get(Company, payload.company_id)
        if not company:
            raise DomainError(404, "NOT_FOUND", "Company not found.")
        return company
    if payload.cin:
        company = db.scalar(select(Company).where(Company.cin == payload.cin))
        if company:
            return company
    company = db.scalar(select(Company).where(Company.legal_name == payload.company_legal_name))
    return company


def record_extraction_provenance(db, offer, document, extracted_fields):
    if not extracted_fields:
        return
    source = "OPENCODE" if any(field.model_name for field in extracted_fields) else "ADAPI" if any(field.extraction_method == "ADAPI" for field in extracted_fields) else "STRUCTURED"
    model_name = next((field.model_name for field in extracted_fields if field.model_name), None)
    prompt_version = next((field.mapping_version for field in extracted_fields if field.mapping_version), None)
    raw_ref = next((parse_extraction_raw_ref(field.source_text) for field in extracted_fields if parse_extraction_raw_ref(field.source_text)), None)
    if not (model_name or prompt_version or raw_ref):
        return
    ref = f"document:{document.id}"
    observed = {"document_id": document.id, "model_name": model_name, "prompt_version": prompt_version, "raw_ref": raw_ref}
    row = db.query(VerificationEvidence).filter_by(offer_id=offer.id, source_type=source, source_ref=ref, field_name="EXTRACTED_FIELDS").first()
    if row:
        row.observed_value = dump(observed)
        row.model_name = model_name
        row.prompt_version = prompt_version
        row.raw_ref = raw_ref
        row.retrieved_at = iso()
    else:
        db.add(VerificationEvidence(
            offer_id=offer.id, check_id=None, source_type=source, source_ref=ref,
            field_name="EXTRACTED_FIELDS", summary="Document fields were mapped with recorded provenance.",
            observed_value=dump(observed), limitation="Extraction and mapping are Evidence only; they never decide verification.",
            retrieved_at=iso(), model_name=model_name, prompt_version=prompt_version, raw_ref=raw_ref,
        ))


def create_offer(db, actor, payload, request_id=None):
    document = None
    if payload.document_id:
        document = db.get(OfferDocument, payload.document_id)
        if not document:
            raise DomainError(404, "NOT_FOUND", "Document not found. Check the ID and try again.")
        if document.uploader_user_id != actor.id:
            raise DomainError(403, "TENANT_MISMATCH", "That document belongs to another Candidate. Use a document you uploaded.")
        consent = resolve_consent(db, payload.analysis_consent_id)
        if not consent or consent.candidate_user_id != actor.id or consent.purpose != "DOCUMENT_ANALYSIS" or consent.state != "APPROVED" or consent.revoked_at or parse_iso(consent.expires_at) <= utcnow():
            raise DomainError(403, "CONSENT_REQUIRED", "Active document-analysis Consent is required.")
    company = _company_for_offer(db, payload)
    candidate_name = payload.candidate_full_name or actor.full_name
    related = find_related_offers(db, payload, document)
    offer = Offer(
        offer_trust_id=next_display_id(db, "OFFER", "OT"), candidate_user_id=actor.id,
        company_id=company.id if company else None, company_legal_name_submitted=payload.company_legal_name,
        candidate_full_name_submitted=candidate_name, job_title=payload.job_title, cin=payload.cin,
        website=payload.website, gstin=payload.gstin, hr_email=payload.hr_email,
        department=payload.department, employment_type=payload.employment_type, work_mode=payload.work_mode,
        currency=payload.currency, ctc_paise=payload.ctc_paise, fixed_paise=payload.fixed_paise,
        variable_paise=payload.variable_paise, joining_bonus_paise=payload.joining_bonus_paise,
        other_components_paise=payload.other_components_paise, issue_date=str(payload.issue_date),
        acceptance_deadline=str(payload.acceptance_deadline) if payload.acceptance_deadline else None,
        joining_date=str(payload.joining_date) if payload.joining_date else None,
        submission_source="STRUCTURED", processing_status="QUEUED",
    )
    db.add(offer)
    db.flush()
    db.add(OfferVersion(offer_id=offer.id, version_no=1, source="STRUCTURED", payload_json=dump(offer_payload(offer)), created_by_user_id=actor.id))
    flag_duplicate_offer(db, offer, related, actor, request_id)
    if document:
        document.offer_id = offer.id
        document.ingestion_state = "COMPLETED"
        extracted_fields = db.query(OfferExtractedField).filter_by(document_id=document.id).all()
        for field in extracted_fields:
            field.offer_id = offer.id
        record_extraction_provenance(db, offer, document, extracted_fields)
    decide(db, offer, actor, request_id)
    job = ProcessingJob(offer_id=offer.id, job_type="COLLECT_EVIDENCE", state="QUEUED", payload_json=dump({"request_id": request_id}))
    db.add(job)
    db.flush()
    offer.processing_status = "QUEUED"
    audit(db, actor=actor, actor_type="CANDIDATE", action="OFFER_SUBMITTED", subject_type="OFFER", subject_id=offer.id, offer_id=offer.id, request_id=request_id)
    on_offer_submitted(db, offer, request_id)
    _commit(db)
    return offer, job


def issue_offer(db, actor, company_id, payload, request_id=None):
    membership = next((item for item in actor.memberships if item.company_id == company_id and item.is_active and item.role in {"COMPANY_ADMIN", "ISSUER"}), None)
    if not membership:
        raise DomainError(403, "AUTH_FORBIDDEN", "Issuer access is required.")
    company = db.get(Company, company_id)
    candidate = db.scalar(select(User).where(User.email == payload.candidate_email.lower(), User.role == "CANDIDATE"))
    if not candidate:
        raise DomainError(404, "NOT_FOUND", "Candidate account not found.")
    offer = Offer(
        offer_trust_id=next_display_id(db, "OFFER", "OT"), candidate_user_id=candidate.id, company_id=company.id,
        company_legal_name_submitted=company.legal_name, candidate_full_name_submitted=candidate.full_name,
        hr_email=actor.email, issuer_name=payload.issuer_name, job_title=payload.job_title, department=payload.department,
        employment_type=payload.employment_type, work_mode=payload.work_mode, currency=payload.currency,
        ctc_paise=payload.ctc_paise, fixed_paise=payload.fixed_paise, variable_paise=payload.variable_paise,
        joining_bonus_paise=payload.joining_bonus_paise, other_components_paise=payload.other_components_paise,
        issue_date=str(payload.issue_date), acceptance_deadline=str(payload.acceptance_deadline) if payload.acceptance_deadline else None,
        joining_date=str(payload.joining_date) if payload.joining_date else None, submission_source="STRUCTURED",
        processing_status="COMPLETED", completed_at=iso(),
    )
    db.add(offer)
    db.flush()
    fields = offer_payload(offer)
    fields.update({"candidate_email": candidate.email, "issuer_name": payload.issuer_name})
    issuance = IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=actor.id, version_no=1, fields_json=dump(fields))
    db.add(issuance)
    db.add(OfferVersion(offer_id=offer.id, version_no=1, source="ISSUANCE", payload_json=dump(fields), created_by_user_id=actor.id))
    decide(db, offer, actor, request_id)
    audit(db, actor=actor, actor_type="HR", action="OFFER_ISSUED", subject_type="OFFER", subject_id=offer.id, offer_id=offer.id, request_id=request_id)
    _commit(db)
    return offer, issuance


ISSUANCE_COLUMN_ALIASES = {
    "company_legal_name": "company_legal_name_submitted",
    "candidate_full_name": "candidate_full_name_submitted",
}
ISSUANCE_COLUMN_TO_FIELD = {value: key for key, value in ISSUANCE_COLUMN_ALIASES.items()}
ISSUANCE_FORBIDDEN = {
    "id", "company_id", "candidate_user_id", "offer_trust_id", "created_at", "updated_at",
    "submission_source", "authenticity_status", "lifecycle_status", "processing_status", "completed_at",
    "issuer_name",
}


def _validated_issuance_fields(fields):
    values = {
        "company_legal_name": fields.get("company_legal_name", ""),
        "candidate_full_name": fields.get("candidate_full_name", ""),
        "job_title": fields.get("job_title", ""),
        "issue_date": fields.get("issue_date"),
        "currency": fields.get("currency", "INR"),
    }
    for field in ("cin", "website", "gstin", "hr_email", "department", "employment_type", "work_mode", "acceptance_deadline", "joining_date", *MONEY_FIELDS):
        if field in fields:
            values[field] = fields[field]
    try:
        return StructuredOfferRequest.model_validate(values).model_dump(mode="json")
    except ValidationError as error:
        raise DomainError(400, "VALIDATION_FAILED", "Issuance fields contain invalid values.", {"errors": sanitize_validation_errors(error.errors())}) from error


def issuance_version(db, actor, company_id, offer_id, payload, request_id=None):
    offer = db.get(Offer, offer_id)
    if not offer or offer.company_id != company_id:
        raise DomainError(404, "NOT_FOUND", "Offer not found.")
    membership = next((item for item in actor.memberships if item.company_id == company_id and item.is_active and item.role in {"COMPANY_ADMIN", "ISSUER"}), None)
    if not membership:
        raise DomainError(403, "AUTH_FORBIDDEN", "Issuer access is required.")
    columns = set(Offer.__table__.columns.keys())
    updates = {}
    for key, value in payload.fields.items():
        column = ISSUANCE_COLUMN_ALIASES.get(key, key)
        if key in ISSUANCE_FORBIDDEN or column in ISSUANCE_FORBIDDEN or column not in columns:
            raise DomainError(400, "VALIDATION_FAILED", "Issuance fields contain unsupported names.")
        updates[column] = value
    latest = db.query(IssuanceRecord).filter_by(offer_id=offer.id).order_by(IssuanceRecord.version_no.desc()).first()
    if not latest:
        raise DomainError(404, "NOT_FOUND", "No issuance record is available for this Offer. Issue the Offer before creating a version.")
    fields = json.loads(latest.fields_json)
    for key, value in updates.items():
        fields[ISSUANCE_COLUMN_TO_FIELD.get(key, key)] = value
    validated = _validated_issuance_fields(fields)
    for key in updates:
        canonical = ISSUANCE_COLUMN_TO_FIELD.get(key, key)
        if canonical in validated:
            updates[key] = validated[canonical]
            fields[canonical] = validated[canonical]
    before = {column: getattr(offer, column) for column in updates}
    for column, value in updates.items():
        setattr(offer, column, value)
    after = {column: getattr(offer, column) for column in updates}
    offer.updated_at = iso()
    row = IssuanceRecord(offer_id=offer.id, company_id=company_id, issuer_user_id=actor.id, version_no=latest.version_no + 1, fields_json=dump(fields))
    db.add(row)
    db.add(OfferVersion(offer_id=offer.id, version_no=db.query(OfferVersion).filter_by(offer_id=offer.id).count() + 1, source="ISSUANCE", payload_json=dump(fields), reason=payload.reason, created_by_user_id=actor.id))
    decide(db, offer, actor, request_id)
    audit(db, actor=actor, actor_type="HR", action="ISSUANCE_VERSION_CREATED", subject_type="OFFER", subject_id=offer.id, offer_id=offer.id, reason=payload.reason, metadata={"before": before, "after": after, "changed_fields": sorted(field for field in before if before[field] != after[field])}, request_id=request_id)
    _commit(db)
    return row


def change_lifecycle(db, actor, offer, payload, request_id=None):
    target = payload.lifecycle_status
    allowed = {
        "OFFERED": {"ACCEPTED", "DECLINED", "WITHDRAWN"},
        "ACCEPTED": {"JOINED", "WITHDRAWN"},
    }
    if target not in allowed.get(offer.lifecycle_status, set()):
        raise DomainError(400, "STATE_CONFLICT", "That lifecycle transition is not allowed.")
    if target in {"ACCEPTED", "DECLINED", "JOINED"} and not (actor.role == "CANDIDATE" and offer.candidate_user_id == actor.id):
        raise DomainError(403, "AUTH_FORBIDDEN", "Only the Candidate can make this change.")
    if target == "WITHDRAWN" and not (actor.role == "HR" and offer.company_id and any(item.company_id == offer.company_id and item.is_active for item in actor.memberships)):
        raise DomainError(403, "AUTH_FORBIDDEN", "Only the issuing Company can withdraw the Offer.")
    previous = offer.lifecycle_status
    offer.lifecycle_status = target
    offer.updated_at = iso()
    audit(db, actor=actor, actor_type=actor.role, action="LIFECYCLE_CHANGED", subject_type="OFFER", subject_id=offer.id, offer_id=offer.id, metadata={"previous_status": previous, "new_status": target}, reason=payload.reason, request_id=request_id)
    on_lifecycle_changed(db, offer, target, request_id or offer.id, request_id)
    _commit(db)
    return {"offer_trust_id": offer.offer_trust_id, "lifecycle_status": target, "authenticity_status": offer.authenticity_status, "changed_at": iso()}


def create_consent(db, actor, payload, request_id=None):
    if actor.role != "HR" or not actor.company_id:
        raise DomainError(403, "AUTH_FORBIDDEN", "HR access with an active Company membership is required.")
    offer = db.scalar(select(Offer).where(Offer.offer_trust_id == payload.offer_trust_id))
    if not offer or offer.company_id != actor.company_id:
        raise DomainError(404, "NOT_FOUND", "Offer not found.")
    if parse_iso(payload.expires_at.isoformat()) <= utcnow():
        raise DomainError(400, "VALIDATION_FAILED", "Consent expiry must be in the future.")
    if payload.purpose != "COMPENSATION_SHARING" or not set(payload.requested_fields).issubset(set(MONEY_FIELDS) | {"company_legal_name"}):
        raise DomainError(400, "VALIDATION_FAILED", "Invalid Consent purpose or requested fields.")
    maximum = utcnow() + timedelta(days=settings.compensation_grant_ttl_days)
    expires_at = min(payload.expires_at, maximum)
    consent = Consent(consent_display_id=next_display_id(db, "CONSENT", "CR"), offer_id=offer.id, candidate_user_id=offer.candidate_user_id, requester_user_id=actor.id, purpose=payload.purpose, requested_fields_json=dump(payload.requested_fields), expires_at=iso(expires_at))
    db.add(consent)
    db.flush()
    audit(db, actor=actor, actor_type="HR", action="CONSENT_REQUESTED", subject_type="CONSENT", subject_id=consent.id, offer_id=offer.id, request_id=request_id)
    on_consent_event(db, consent, "CONSENT_REQUEST_RECEIVED", request_id)
    _commit(db)
    return consent


def decide_consent(db, actor, consent, payload, request_id=None):
    if consent.candidate_user_id != actor.id:
        raise DomainError(404, "NOT_FOUND", "Consent not found.")
    if not consent.offer_id:
        raise DomainError(404, "NOT_FOUND", "Consent not found.")
    expires_at = parse_iso(consent.expires_at)
    if consent.state != "REQUESTED":
        raise DomainError(400, "STATE_CONFLICT", "This Consent request can no longer be decided.")
    if not expires_at or expires_at <= utcnow():
        raise DomainError(403, "CONSENT_EXPIRED", "This consent request has expired. Ask the requester to create a new one.")
    requested = load(consent.requested_fields_json, [])
    if payload.decision == "APPROVED" and not set(payload.approved_fields).issubset(set(requested)):
        raise DomainError(400, "VALIDATION_FAILED", "Approved fields must be a subset of requested fields.")
    consent.state = "APPROVED" if payload.decision == "APPROVED" else "DENIED"
    consent.approved_fields_json = dump(payload.approved_fields)
    consent.reason = payload.reason
    consent.decided_at = iso()
    grant = None
    if consent.state == "APPROVED":
        offer = db.get(Offer, consent.offer_id)
        requester = db.get(User, consent.requester_user_id)
        if offer.company_id:
            grant = CompensationSharingGrant(consent_id=consent.id, offer_id=offer.id, grantor_user_id=actor.id, grantee_user_id=requester.id, company_id=offer.company_id, fields_json=dump(payload.approved_fields), purpose=consent.purpose, expires_at=consent.expires_at)
            db.add(grant)
    audit(db, actor=actor, actor_type="CANDIDATE", action="CONSENT_APPROVED" if consent.state == "APPROVED" else "CONSENT_DENIED", subject_type="CONSENT", subject_id=consent.id, offer_id=consent.offer_id, reason=payload.reason, request_id=request_id)
    on_consent_event(db, consent, "CONSENT_DECIDED", request_id)
    _commit(db)
    return consent, grant


def revoke_consent(db, actor, consent, payload, request_id=None):
    if consent.candidate_user_id != actor.id or consent.state != "APPROVED":
        raise DomainError(404, "NOT_FOUND", "Active Consent not found.")
    consent.state = "REVOKED"
    consent.revoked_at = iso()
    consent.reason = payload.reason
    for grant in db.query(CompensationSharingGrant).filter_by(consent_id=consent.id, revoked_at=None).all():
        grant.revoked_at = iso()
    audit(db, actor=actor, actor_type="CANDIDATE", action="CONSENT_REVOKED", subject_type="CONSENT", subject_id=consent.id, offer_id=consent.offer_id, reason=payload.reason, request_id=request_id)
    on_consent_event(db, consent, "CONSENT_REVOKED", request_id)
    _commit(db)
    return {"consent_id": consent.consent_display_id, "state": "REVOKED", "revoked_at": consent.revoked_at, "future_disclosure_stopped": True}
