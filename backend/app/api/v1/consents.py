
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import candidate_required, csrf_required, current_user, get_db
from app.core.audit import load
from app.core.errors import DomainError
from app.core.security import parse_iso, utcnow
from app.models import Company, CompensationSharingGrant, Consent, Offer, User
from app.schemas import ConsentDecision, ConsentRequestCreate, ConsentRevoke
from app.services.domain import create_consent, decide_consent, revoke_consent

router = APIRouter(tags=["consents"])


def get_consent(db, consent_id):
    return db.get(Consent, consent_id) or db.scalar(select(Consent).where(Consent.consent_display_id == consent_id))


def consent_response(row, include_approved=True):
    result = {"consent_id": row.consent_display_id, "id": row.id, "offer_id": row.offer_id, "offer_trust_id": db_get_offer_trust(row.offer_id), "requester_user_id": row.requester_user_id, "purpose": row.purpose, "requested_fields": load(row.requested_fields_json, []), "state": row.state, "reason": row.reason, "created_at": row.created_at, "decided_at": row.decided_at, "expires_at": row.expires_at, "revoked_at": row.revoked_at}
    if include_approved:
        result["approved_fields"] = load(row.approved_fields_json, [])
    return result


def db_get_offer_trust(offer_id):
    # Kept out of serializers to avoid an ORM session in response shaping.
    return offer_id


@router.post("/consent-requests", status_code=201, dependencies=[Depends(csrf_required)])
def request_consent(payload: ConsentRequestCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = create_consent(db, user, payload, request.state.request_id)
    return {"consent_id": row.consent_display_id, "id": row.id, "state": row.state, "expires_at": row.expires_at}


@router.get("/consents/inbox")
def inbox(user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    rows = db.query(Consent).filter(Consent.candidate_user_id == user.id).order_by(Consent.created_at.desc()).all()
    items = []
    for row in rows:
        offer = db.get(Offer, row.offer_id) if row.offer_id else None
        requester = db.get(User, row.requester_user_id)
        company = db.get(Company, offer.company_id) if offer and offer.company_id else None
        items.append({"consent_id": row.consent_display_id, "id": row.id, "requester_name": requester.full_name if requester else "OfferTrust", "company_name": company.brand_name or company.legal_name if company else offer.company_legal_name_submitted if offer else None, "purpose": row.purpose, "requested_fields": load(row.requested_fields_json, []), "expires_at": row.expires_at, "state": row.state, "offer_trust_id": offer.offer_trust_id if offer else None})
    return {"items": items, "total": len(items), "limit": len(items) or 20, "offset": 0}


@router.get("/consents/{consent_id}")
def detail(consent_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_consent(db, consent_id)
    if not row:
        raise DomainError(404, "NOT_FOUND", "Consent not found.")
    allowed = user.role == "ADMIN" or row.candidate_user_id == user.id or row.requester_user_id == user.id
    if not allowed:
        raise DomainError(404, "NOT_FOUND", "Consent not found.")
    result = consent_response(row, include_approved=allowed)
    offer = db.get(Offer, row.offer_id) if row.offer_id else None
    result["offer_trust_id"] = offer.offer_trust_id if offer else None
    return result


@router.post("/consents/{consent_id}/decision", dependencies=[Depends(csrf_required)])
def decision(consent_id: str, payload: ConsentDecision, request: Request, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    row = get_consent(db, consent_id)
    if not row:
        raise DomainError(404, "NOT_FOUND", "Consent not found.")
    result, grant = decide_consent(db, user, row, payload, request.state.request_id)
    return {"consent_id": result.consent_display_id, "state": result.state, "approved_fields": load(result.approved_fields_json, []), "expires_at": result.expires_at, "grant_id": grant.id if grant else None}


@router.post("/consents/{consent_id}/revoke", dependencies=[Depends(csrf_required)])
def revoke(consent_id: str, payload: ConsentRevoke, request: Request, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    row = get_consent(db, consent_id)
    if not row:
        raise DomainError(404, "NOT_FOUND", "Consent not found.")
    return revoke_consent(db, user, row, payload, request.state.request_id)


@router.get("/companies/{company_id}/consent-grants")
def grants(company_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "HR" or not any(item.company_id == company_id and item.is_active for item in user.memberships):
        raise DomainError(403, "AUTH_FORBIDDEN", "HR membership is required.")
    rows = db.query(CompensationSharingGrant).filter(CompensationSharingGrant.company_id == company_id, CompensationSharingGrant.revoked_at.is_(None)).all()
    items = []
    for row in rows:
        if parse_iso(row.expires_at) <= utcnow():
            continue
        candidate = db.get(User, row.grantor_user_id)
        items.append({"grant_id": row.id, "candidate_name": candidate.full_name if candidate else "Candidate", "fields": load(row.fields_json, []), "purpose": row.purpose, "expires_at": row.expires_at})
    return {"items": items, "total": len(items), "limit": len(items) or 20, "offset": 0}
