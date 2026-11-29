from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.orm import Session

from app.api.deps import candidate_required, csrf_required, get_db
from app.core.audit import audit, dump, next_display_id
from app.core.config import settings
from app.core.errors import DomainError
from app.core.security import iso, parse_iso, utcnow
from app.models import Consent, User
from app.schemas import iso_datetime

router = APIRouter(tags=["consents"])

DOCUMENT_ANALYSIS_FIELDS = ["document_analysis"]


class DocumentAnalysisConsentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    expires_at: datetime

    _parse_expires_at = field_validator("expires_at", mode="before")(iso_datetime)


@router.post("/consents/document-analysis", status_code=201, dependencies=[Depends(csrf_required)])
def create_document_analysis_consent(
    payload: DocumentAnalysisConsentCreate,
    request: Request,
    user: User = Depends(candidate_required),
    db: Session = Depends(get_db),
):
    if payload.expires_at.tzinfo is None:
        raise DomainError(400, "VALIDATION_FAILED", "expires_at must include a timezone offset.")
    expires_at = iso(payload.expires_at)
    if parse_iso(expires_at) <= utcnow():
        raise DomainError(400, "VALIDATION_FAILED", "Consent expiry must be in the future.")
    maximum = utcnow() + timedelta(minutes=settings.document_analysis_consent_ttl_minutes)
    expires_at = iso(min(parse_iso(expires_at), maximum))
    consent = Consent(
        consent_display_id=next_display_id(db, "CONSENT", "CR"),
        offer_id=None,
        candidate_user_id=user.id,
        requester_user_id=user.id,
        purpose="DOCUMENT_ANALYSIS",
        requested_fields_json=dump(DOCUMENT_ANALYSIS_FIELDS),
        approved_fields_json=dump(DOCUMENT_ANALYSIS_FIELDS),
        state="APPROVED",
        decided_at=iso(),
        expires_at=expires_at,
    )
    db.add(consent)
    db.flush()
    audit(
        db,
        actor=user,
        actor_type="CANDIDATE",
        action="CONSENT_APPROVED",
        subject_type="CONSENT",
        subject_id=consent.id,
        offer_id=None,
        metadata={"purpose": "DOCUMENT_ANALYSIS", "self_service": True},
        request_id=request.state.request_id,
    )
    db.commit()
    return {"consent_id": consent.consent_display_id, "id": consent.id, "state": consent.state, "expires_at": consent.expires_at}
