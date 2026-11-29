from datetime import timedelta

from sqlalchemy import select

from app.core.audit import audit, dump, load, next_display_id
from app.core.config import settings
from app.core.errors import DomainError
from app.core.security import iso, parse_iso, utcnow
from app.models import Company, CompanyMembership, Consent, Offer, User, VerificationRequest
from app.rules.decision import add_check, add_flag, decide
from app.services.notifications import (
    on_verification_outcome,
    on_verification_request_answered,
    on_verification_request_received,
)


def create_candidate_contact_consent(db, actor, offer, requested_fields, expires_at, request_id=None):
    if parse_iso(expires_at.isoformat()) <= utcnow():
        raise DomainError(400, "VALIDATION_FAILED", "Consent expiry must be in the future.")
    expires_at = min(expires_at, utcnow() + timedelta(days=settings.compensation_grant_ttl_days))
    allowed = {"company_legal_name", "candidate_full_name", "job_title", "department", "issue_date", "acceptance_deadline", "joining_date", "ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise", "hr_email"}
    if not requested_fields or not set(requested_fields).issubset(allowed):
        raise DomainError(400, "VALIDATION_FAILED", "Invalid company-contact field scope.")
    consent = Consent(
        consent_display_id=next_display_id(db, "CONSENT", "CR"), offer_id=offer.id,
        candidate_user_id=actor.id, requester_user_id=actor.id, purpose="COMPANY_CONTACT",
        requested_fields_json=dump(requested_fields), approved_fields_json=dump(requested_fields),
        state="APPROVED", decided_at=iso(), expires_at=iso(expires_at),
    )
    db.add(consent)
    db.flush()
    audit(db, actor=actor, actor_type="CANDIDATE", action="CONSENT_APPROVED", subject_type="CONSENT", subject_id=consent.id, offer_id=offer.id, metadata={"purpose": "COMPANY_CONTACT", "self_service": True}, request_id=request_id)
    db.commit()
    return {"consent_id": consent.consent_display_id, "id": consent.id, "state": consent.state, "approved_fields": requested_fields, "expires_at": consent.expires_at, "grant_id": None}


def create_verification_request(db, actor, offer, payload, request_id=None):
    consent = db.get(Consent, payload.consent_id) or db.scalar(select(Consent).where(Consent.consent_display_id == payload.consent_id))
    if not consent or consent.candidate_user_id != actor.id or consent.purpose != "COMPANY_CONTACT" or consent.state != "APPROVED" or consent.revoked_at or parse_iso(consent.expires_at) <= utcnow():
        raise DomainError(403, "CONSENT_REQUIRED", "Active company-contact Consent is required.")
    if consent.offer_id != offer.id:
        raise DomainError(403, "CONSENT_REQUIRED", "The Consent belongs to another Offer.")
    if not set(payload.requested_fields).issubset(set(load(consent.approved_fields_json, []))):
        raise DomainError(403, "CONSENT_REQUIRED", "The Consent does not cover every requested field.")
    company = db.get(Company, payload.company_id) if payload.company_id else None
    if payload.company_id and not company:
        raise DomainError(404, "NOT_FOUND", "Company not found.")
    recipient = payload.recipient_email
    channel = "CANDIDATE_PROVIDED"
    if company:
        member = db.scalar(select(User).join(User.memberships).where(CompanyMembership.company_id == company.id))
        if member:
            recipient = member.email
            channel = "COMPANY_PROFILE"
    if not recipient:
        raise DomainError(400, "VALIDATION_FAILED", "A recipient email is required for an unenrolled Company.")
    expires = utcnow() + timedelta(seconds=settings.verification_request_ttl_seconds if settings.verification_request_ttl_seconds is not None else settings.verification_request_ttl_hours * 3600)
    row = VerificationRequest(
        request_display_id=next_display_id(db, "VERIFICATION_REQUEST", "VR"), offer_id=offer.id,
        company_id=company.id if company else None, created_by_user_id=actor.id, recipient_email=recipient,
        channel_source=channel, consent_id=consent.id, requested_fields_json=dump(payload.requested_fields),
        purpose=payload.purpose, expires_at=iso(expires),
    )
    db.add(row)
    add_check(db, offer, "COMPANY_CONFIRMATION", "PENDING_EXTERNAL_CONFIRMATION", "Company confirmation is outstanding.", source="COMPANY_CONFIRMATION", source_ref=row.request_display_id)
    decide(db, offer, actor, request_id)
    db.flush()
    audit(db, actor=actor, actor_type="CANDIDATE", action="VERIFICATION_REQUEST_CREATED", subject_type="VERIFICATION_REQUEST", subject_id=row.id, offer_id=offer.id, metadata={"recipient_email": recipient, "channel_source": channel}, request_id=request_id)
    on_verification_request_received(db, row, offer, request_id)
    db.commit()
    return row


def respond_verification(db, actor, row, payload, request_id=None):
    membership = next((item for item in actor.memberships if item.company_id == row.company_id and item.is_active and item.role in {"ISSUER", "VERIFIER", "COMPANY_ADMIN"}), None)
    if not membership:
        raise DomainError(403, "TENANT_MISMATCH", "This request belongs to another Company.")
    if row.state != "AWAITING_RESPONSE" or parse_iso(row.expires_at) <= utcnow():
        raise DomainError(400, "STATE_CONFLICT", "This request can no longer be answered.")
    requested = load(row.requested_fields_json, [])
    if not set(payload.confirmed_fields).issubset(set(requested)):
        raise DomainError(400, "VALIDATION_FAILED", "Confirmed fields must be a subset of requested fields.")
    if payload.outcome == "CONFIRMED" and set(payload.confirmed_fields) != set(requested):
        raise DomainError(400, "VALIDATION_FAILED", "CONFIRMED requires every requested field.")
    if payload.outcome == "PARTIALLY_CONFIRMED" and not payload.confirmed_fields:
        raise DomainError(400, "VALIDATION_FAILED", "PARTIALLY_CONFIRMED requires at least one field.")
    if payload.outcome == "DENIED" and (not payload.reason or len(payload.reason) < 20):
        raise DomainError(422, "REVIEW_REASON_REQUIRED", "Give a reason of at least 20 characters when denying the request.")
    if payload.outcome == "UNABLE_TO_VERIFY" and not payload.reason:
        raise DomainError(422, "REVIEW_REASON_REQUIRED", "Give a reason explaining why you cannot verify the request.")
    offer = db.get(Offer, row.offer_id)
    confirmed = [field for field in payload.confirmed_fields if field in requested]
    row.state = payload.outcome
    row.confirmed_fields_json = dump(confirmed)
    row.response_reason = payload.reason
    row.responded_by_user_id = actor.id
    row.responded_at = iso()
    add_check(db, offer, "COMPANY_CONFIRMATION", "PASSED" if payload.outcome == "CONFIRMED" else "PARTIALLY_MATCHED" if payload.outcome == "PARTIALLY_CONFIRMED" else "FAILED" if payload.outcome == "DENIED" else "NOT_AVAILABLE", payload.reason or f"Company response: {payload.outcome}", observed=confirmed, source="COMPANY_CONFIRMATION", source_ref=row.request_display_id, limitation="Authenticated response from the recipient Company's active HR user.")
    flag = None
    if payload.outcome == "DENIED":
        flag = add_flag(db, offer, "AUTHENTICATED_DENIAL", payload.reason, actor)
    status, reason, explanation = decide(db, offer, actor, request_id)
    audit(db, actor=actor, actor_type="HR", action="VERIFICATION_RESPONSE_RECORDED", subject_type="VERIFICATION_REQUEST", subject_id=row.id, offer_id=offer.id, metadata={"outcome": payload.outcome, "confirmed_fields": confirmed}, reason=payload.reason, request_id=request_id)
    on_verification_request_answered(db, row, offer, request_id)
    on_verification_outcome(db, offer, payload.outcome, row.id, request_id)
    db.commit()
    return {"request_id": row.request_display_id, "state": row.state, "confirmed_fields": confirmed, "offer_trust_id": offer.offer_trust_id, "authenticity_status": status, "review_flag_id": flag.id if flag else None}
