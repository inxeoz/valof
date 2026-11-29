
from datetime import timedelta

from app.core.audit import audit, load
from app.core.config import settings
from app.core.security import iso, parse_iso, utcnow
from app.models import (
    AuditLog,
    Company,
    CompensationSharingGrant,
    Offer,
    ReviewFlag,
    User,
    VerificationCheck,
    VerificationEvidence,
)

MONEY_FIELDS = ("ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise")


def company_response(company: Company):
    return {
        "id": company.id, "legal_name": company.legal_name, "brand_name": company.brand_name, "cin": company.cin,
        "gstin": company.gstin, "website": company.website, "registered_address": company.registered_address,
        "registration_date": company.registration_date, "state": company.state, "industry_class": company.industry_class,
        "enrollment_status": company.enrollment_status, "snapshot_status": company.snapshot_status,
        "snapshot_dataset_date": company.snapshot_dataset_date, "snapshot_retrieved_at": company.snapshot_retrieved_at,
        "created_at": company.created_at,
        "snapshot_caveat": "Company snapshot evidence; not live MCA21 and not offer issuance evidence.",
    }


def membership_response(membership):
    return {"id": membership.id, "user_id": membership.user_id, "company_id": membership.company_id, "role": membership.role, "is_active": membership.is_active, "approved_by_user_id": membership.approved_by_user_id}


def user_response(user: User, memberships=None):
    rows = memberships if memberships is not None else user.memberships
    return {"id": user.id, "email": user.email, "role": user.role, "full_name": user.full_name, "company_id": user.company_id, "memberships": [{"company_id": item.company_id, "role": item.role, "is_active": item.is_active} for item in rows], "is_active": user.is_active, "email_verified_at": user.email_verified_at}


def grant_expiry(grant: CompensationSharingGrant):
    """Cap a grant at the configured lifetime measured from its issue time."""
    issued_at = parse_iso(grant.issued_at)
    if not issued_at:
        return utcnow()
    return min(parse_iso(grant.expires_at), issued_at + timedelta(days=settings.compensation_grant_ttl_days))


def active_grant(db, user: User, offer: Offer):
    if user.role == "CANDIDATE" and offer.candidate_user_id == user.id:
        return None
    if user.role == "ADMIN":
        return None
    if user.role != "HR" or not offer.company_id:
        return None
    for grant in db.query(CompensationSharingGrant).filter_by(offer_id=offer.id, company_id=offer.company_id, revoked_at=None).all():
        if grant.grantee_user_id != user.id:
            continue
        expiry = grant_expiry(grant)
        if expiry > utcnow():
            grant.expires_at = iso(expiry)
            return grant
    return None


def audit_compensation_disclosure(db, user: User, offer: Offer, detail: dict, request_id: str | None = None):
    """Record one disclosure for each view that exposes granted money fields."""
    if user.role != "HR" or not detail["compensation_visible"]:
        return None
    grant = active_grant(db, user, offer)
    if not grant:
        return None
    row = audit(
        db,
        actor=user,
        actor_type="HR",
        action="COMPENSATION_DISCLOSED",
        subject_type="OFFER",
        subject_id=offer.id,
        offer_id=offer.id,
        metadata={"fields": [field for field in detail["visible_fields"] if field in MONEY_FIELDS], "consent_id": grant.consent_id, "grant_id": grant.id},
        request_id=request_id,
    )
    db.commit()
    return row


def offer_list_item(offer: Offer, flag_count=0):
    return {"offer_id": offer.id, "offer_trust_id": offer.offer_trust_id, "company_name": offer.company_legal_name_submitted, "job_title": offer.job_title, "authenticity_status": offer.authenticity_status, "lifecycle_status": offer.lifecycle_status, "processing_status": offer.processing_status, "submitted_at": offer.created_at, "next_action": next_action(offer), "review_flag_count": flag_count}


def next_action(offer: Offer):
    if offer.authenticity_status == "REJECTED":
        return "Review the Reviewer decision."
    if offer.authenticity_status == "PENDING_VERIFICATION":
        return "Request Company confirmation."
    if offer.lifecycle_status == "OFFERED":
        return "Review and accept or decline the Offer."
    return "No action required."


def offer_detail(db, offer: Offer, user: User):
    fields = {
        "company_legal_name": offer.company_legal_name_submitted, "company_id": offer.company_id, "cin": offer.cin,
        "website": offer.website, "gstin": offer.gstin, "hr_email": offer.hr_email, "candidate_full_name": offer.candidate_full_name_submitted,
        "job_title": offer.job_title, "department": offer.department, "employment_type": offer.employment_type, "work_mode": offer.work_mode,
        "currency": offer.currency, "issue_date": offer.issue_date, "acceptance_deadline": offer.acceptance_deadline,
        "joining_date": offer.joining_date, **{field: getattr(offer, field) for field in MONEY_FIELDS},
    }
    visible = list(fields)
    compensation_visible = False
    basis = None
    if user.role == "HR":
        grant = active_grant(db, user, offer)
        allowed = set(load(grant.fields_json, [])) if grant else set()
        visible = [field for field in fields if field not in MONEY_FIELDS or field in allowed]
        fields = {field: value for field, value in fields.items() if field in visible}
        compensation_visible = bool(allowed & set(MONEY_FIELDS))
        basis = {"consent_id": grant.consent_id, "expires_at": grant.expires_at} if grant else None
    flags = [{"id": flag.id, "reason_code": flag.reason_code, "detail": flag.detail, "state": flag.state, "created_at": flag.created_at} for flag in db.query(ReviewFlag).filter_by(offer_id=offer.id).all()]
    return {"offer_id": offer.id, "offer_trust_id": offer.offer_trust_id, "company_name": offer.company_legal_name_submitted, "job_title": offer.job_title, "authenticity_status": offer.authenticity_status, "lifecycle_status": offer.lifecycle_status, "processing_status": offer.processing_status, "fields": fields, "visible_fields": visible, "compensation_visible": compensation_visible, "compensation_basis": basis, "review_flags": flags}


PASSPORT_EXPLANATIONS = {
    "ISSUANCE_RECORD_MATCH": "Official issuance record matched required fields.",
    "ISSUANCE_PARTIAL_MATCH": "The official issuance record matched only some required fields.",
    "COMPANY_CONFIRMATION": "The Company confirmed every authority-critical field.",
    "COMPANY_CONFIRMATION_PARTIAL": "The Company confirmed only some requested fields.",
    "COMPANY_UNABLE_TO_VERIFY": "The Company could not verify the Offer.",
    "DENIAL_AWAITING_REVIEW": "The Company denied the request. A Reviewer must decide.",
    "CONFIRMATION_OUTSTANDING": "Company confirmation is outstanding.",
    "CONFIRMATION_TIMEOUT": "The Company did not respond before the confirmation request expired. Non-response is not a denial.",
    "SUPPORTING_EVIDENCE_ONLY": "Supporting evidence is present, but no authority has confirmed the Offer.",
    "NO_AUTHORITY_EVIDENCE": "No authority or supporting evidence is available; the status is unchanged.",
    "REVIEWER_REJECTION": "A Reviewer recorded a rejection with a reason.",
}


def authenticity_projection(db, offer: Offer):
    audit_row = db.query(AuditLog).filter_by(offer_id=offer.id, action="AUTHENTICITY_CHANGED").order_by(AuditLog.occurred_at.desc()).first()
    reason_code = load(audit_row.metadata_json, {}).get("reason_code") if audit_row else None
    if not reason_code:
        reason_code = "ISSUANCE_RECORD_MATCH" if offer.authenticity_status == "VERIFIED" else "CONFIRMATION_TIMEOUT" if offer.authenticity_status == "UNVERIFIABLE" else "SUPPORTING_EVIDENCE_ONLY"
    return {"status": offer.authenticity_status, "reason_code": reason_code, "explanation": PASSPORT_EXPLANATIONS.get(reason_code, "Status follows the authenticated authority and persisted checks.")}


def passport(db, offer: Offer, user: User):
    detail = offer_detail(db, offer, user)
    checks = db.query(VerificationCheck).filter_by(offer_id=offer.id).all()
    evidence = db.query(VerificationEvidence).filter_by(offer_id=offer.id).order_by(VerificationEvidence.retrieved_at.desc()).all()

    def linked_evidence(check):
        return next((row for row in evidence if row.check_id == check.id), None)

    verified = [{"field": check.check_code, "statement": check.explanation, "source": linked_evidence(check).source_type if linked_evidence(check) else "OfferTrust", "observed_at": check.created_at} for check in checks if check.result == "PASSED"]
    not_verified = [{
        "field": check.check_code,
        "statement": check.explanation,
        "source": linked_evidence(check).source_type if linked_evidence(check) else "OfferTrust",
        "observed_at": check.created_at,
        "limitation": (linked_evidence(check).limitation if linked_evidence(check) else None) or "Supporting check only.",
    } for check in checks if check.result not in {"PASSED", "NOT_APPLICABLE"}]
    evidence_rows = []
    for row in evidence:
        check = next((item for item in checks if item.id == row.check_id), None)
        evidence_rows.append({
            "id": row.id,
            "field": row.field_name,
            "submitted_value": detail["fields"].get(row.field_name),
            "result": check.result if check else "NOT_CHECKED",
            "source": row.source_type,
            "observed_at": row.retrieved_at,
            "limitation": row.limitation,
            "source_type": row.source_type,
            "source_ref": row.source_ref,
            "retrieved_at": row.retrieved_at,
            "snapshot_at": row.snapshot_at,
            "summary": row.summary,
            "model_name": row.model_name,
        })
    return {
        "offer_trust_id": offer.offer_trust_id,
        "authenticity": authenticity_projection(db, offer),
        "lifecycle": {"status": offer.lifecycle_status},
        "processing": {"status": offer.processing_status},
        "verified": verified,
        "not_verified": not_verified,
        "evidence": evidence_rows,
        "limitations": ["GOVAPI snapshot is dated and is not live MCA21 data.", "Public domain evidence cannot prove offer issuance."],
        "fields": detail["fields"],
        "visible_fields": detail["visible_fields"],
        "compensation_visible": detail["compensation_visible"],
        "review_flags": detail["review_flags"],
    }
