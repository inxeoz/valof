
import asyncio
import unicodedata
from urllib.parse import quote as url_quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import candidate_required, csrf_required, current_user, get_db, offer_visible
from app.core.audit import audit, load
from app.core.errors import DomainError
from app.models import (
    Offer,
    OfferDocument,
    ProcessingJob,
    User,
    VerificationCheck,
    VerificationEvidence,
    VerificationRequest,
)
from app.rules.serializers import (
    active_grant,
    audit_compensation_disclosure,
    offer_detail,
    offer_list_item,
    passport,
)
from app.schemas import (
    CompanyContactConsentCreate,
    IssuanceVersionRequest,
    IssueOfferRequest,
    LifecycleRequest,
    QuoteRequest,
    StructuredOfferRequest,
    VerificationRequestCreate,
    VerificationResponse,
)
from app.services.domain import change_lifecycle, create_offer, issuance_version, issue_offer
from app.services.ingestion import create_quote, job_response, upload_document
from app.services.verification import (
    create_candidate_contact_consent,
    create_verification_request,
    respond_verification,
)
from app.storage.local_store import document_store
from app.workers.runner import run_job

router = APIRouter(tags=["offers"])


def content_disposition(filename: str) -> str:
    safe = "".join(character for character in (filename or "document") if unicodedata.category(character) != "Cc")
    safe = safe.replace("\\", "_").replace("/", "_").replace('"', "'")
    ascii_fallback = safe.encode("ascii", "ignore").decode("ascii") or "document"
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{url_quote(safe, safe='')}"


@router.post("/offers/structured", status_code=202, dependencies=[Depends(csrf_required)])
def structured(payload: StructuredOfferRequest, request: Request, background: BackgroundTasks, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    offer, job = create_offer(db, user, payload, request.state.request_id)
    background.add_task(run_job, job.id)
    return {"offer_id": offer.id, "offer_trust_id": offer.offer_trust_id, "authenticity_status": offer.authenticity_status, "lifecycle_status": offer.lifecycle_status, "processing_status": offer.processing_status, "job_id": job.id}


@router.post("/offers/ingest/quote", dependencies=[Depends(csrf_required)])
def quote(payload: QuoteRequest, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    return create_quote(db, user, payload)


@router.post("/offers/ingest", status_code=202, dependencies=[Depends(csrf_required)])
async def ingest(request: Request, background: BackgroundTasks, analysis_consent_id: str = Form(...), quote_id: str = Form(...), structured_json: str | None = Form(None), file: object = File(...), user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    document, job = await asyncio.to_thread(upload_document, db, user, file, analysis_consent_id, quote_id, structured_json, request.state.request_id)
    background.add_task(run_job, job.id)
    return {"document_id": document.id, "quote_id": quote_id, "quote_credits": document.quote_credits, "offer_id": document.offer_id, "job_id": job.id, "processing_status": job.state}


@router.get("/offers")
def offers(authenticity_status: str | None = None, lifecycle_status: str | None = None, search: str | None = None, limit: int = 20, offset: int = 0, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    query = db.query(Offer).filter(Offer.candidate_user_id == user.id)
    if authenticity_status:
        query = query.filter(Offer.authenticity_status == authenticity_status)
    if lifecycle_status:
        query = query.filter(Offer.lifecycle_status == lifecycle_status)
    if search:
        like = f"%{search}%"
        query = query.filter(or_(Offer.offer_trust_id.like(like), Offer.company_legal_name_submitted.like(like)))
    total = query.count()
    rows = query.order_by(Offer.created_at.desc()).offset(offset).limit(limit).all()
    return {"items": [offer_list_item(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/offers/{offer_id}")
def offer(offer_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = offer_visible(db, user, offer_id)
    result = offer_detail(db, row, user)
    audit_compensation_disclosure(db, user, row, result, request.state.request_id)
    return result


@router.get("/offers/{offer_id}/verification")
def verification(offer_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = offer_visible(db, user, offer_id)
    result = passport(db, row, user)
    detail = {"compensation_visible": result["compensation_visible"], "visible_fields": result["visible_fields"]}
    audit_compensation_disclosure(db, user, row, detail, request.state.request_id)
    return result


@router.get("/offers/{offer_id}/evidence")
def evidence(offer_id: str, limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = offer_visible(db, user, offer_id)
    offset = max(0, offset)
    query = db.query(VerificationEvidence).filter(VerificationEvidence.offer_id == row.id)
    total = query.count()
    rows = query.order_by(VerificationEvidence.retrieved_at.desc()).offset(offset).limit(max(1, min(limit, 100))).all()
    check_ids = [item.check_id for item in rows if item.check_id]
    checks = {check.id: check for check in db.query(VerificationCheck).filter(VerificationCheck.id.in_(check_ids)).all()} if check_ids else {}
    items = []
    for item in rows:
        check = checks.get(item.check_id) if item.check_id else None
        items.append({"id": item.id, "field": item.field_name, "source_type": item.source_type, "source_ref": item.source_ref, "retrieved_at": item.retrieved_at, "snapshot_at": item.snapshot_at, "result": check.result if check else "NOT_CHECKED", "summary": item.summary, "limitation": item.limitation, "model_name": item.model_name})
    return {"items": items, "total": total, "limit": max(1, min(limit, 100)), "offset": offset}


@router.get("/offers/{offer_id}/documents/{document_id}/download")
def download(offer_id: str, document_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    offer = offer_visible(db, user, offer_id)
    document = db.get(OfferDocument, document_id)
    if not document or document.offer_id != offer.id:
        raise DomainError(404, "NOT_FOUND", "Document not found.")
    if user.role == "HR":
        grant = active_grant(db, user, offer)
        if not grant or "document" not in load(grant.fields_json, []):
            raise DomainError(403, "CONSENT_REQUIRED", "An active document grant is required. Ask the Candidate to approve a grant.")
    content = document_store.read_bytes(document.storage_key)
    audit(db, actor=user, actor_type=user.role, action="COMPENSATION_DISCLOSED" if user.role == "HR" else "DOCUMENT_UPLOADED", subject_type="DOCUMENT", subject_id=document.id, offer_id=offer.id, request_id=request.state.request_id)
    db.commit()
    return StreamingResponse(iter([content]), media_type=document.mime_type, headers={"Cache-Control": "no-store", "Content-Disposition": content_disposition(document.original_filename)})


@router.post("/offers/{offer_id}/lifecycle", dependencies=[Depends(csrf_required)])
def lifecycle(offer_id: str, payload: LifecycleRequest, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = offer_visible(db, user, offer_id)
    return change_lifecycle(db, user, row, payload, request.state.request_id)


@router.post("/offers/{offer_id}/consents", status_code=201, dependencies=[Depends(csrf_required)])
def contact_consent(offer_id: str, payload: CompanyContactConsentCreate, request: Request, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    row = offer_visible(db, user, offer_id)
    return create_candidate_contact_consent(db, user, row, payload.requested_fields, payload.expires_at, request.state.request_id)


@router.post("/offers/{offer_id}/verification-request", status_code=202, dependencies=[Depends(csrf_required)])
def verification_request(offer_id: str, payload: VerificationRequestCreate, request: Request, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    row = offer_visible(db, user, offer_id)
    result = create_verification_request(db, user, row, payload, request.state.request_id)
    return {"request_id": result.request_display_id, "id": result.id, "state": result.state, "expires_at": result.expires_at, "offer_trust_id": row.offer_trust_id}


@router.get("/verification-requests")
def verification_requests(state: str | None = None, limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "HR" or not user.company_id:
        raise DomainError(403, "AUTH_FORBIDDEN", "HR access is required.")
    offset = max(0, offset)
    page_size = max(1, min(limit, 100))
    query = db.query(VerificationRequest).filter(VerificationRequest.company_id == user.company_id)
    if state:
        query = query.filter(VerificationRequest.state == state)
    total = query.count()
    rows = query.order_by(VerificationRequest.created_at.desc()).offset(offset).limit(page_size).all()
    offer_ids = [row.offer_id for row in rows if row.offer_id]
    offers = {offer.id: offer for offer in db.query(Offer).filter(Offer.id.in_(offer_ids)).all()} if offer_ids else {}
    items = []
    for row in rows:
        offer = offers[row.offer_id]
        items.append({"id": row.id, "request_id": row.request_display_id, "offer_trust_id": offer.offer_trust_id, "candidate_name": offer.candidate_full_name_submitted, "job_title": offer.job_title, "requested_fields": load(row.requested_fields_json, []), "expires_at": row.expires_at, "state": row.state})
    return {"items": items, "total": total, "limit": page_size, "offset": offset}


def get_request(db, request_id):
    return db.get(VerificationRequest, request_id) or db.scalar(select(VerificationRequest).where(VerificationRequest.request_display_id == request_id))


@router.get("/verification-requests/{request_id}")
def verification_request_detail(request_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_request(db, request_id)
    if not row:
        raise DomainError(404, "NOT_FOUND", "Verification request not found.")
    offer = db.get(Offer, row.offer_id)
    allowed = user.role == "ADMIN" or (user.role == "CANDIDATE" and offer.candidate_user_id == user.id) or (user.role == "HR" and any(item.company_id == row.company_id and item.is_active for item in user.memberships))
    if not allowed:
        raise DomainError(404, "NOT_FOUND", "Verification request not found.")
    return {"id": row.id, "request_id": row.request_display_id, "offer_trust_id": offer.offer_trust_id, "purpose": row.purpose, "requested_fields": load(row.requested_fields_json, []), "confirmed_fields": load(row.confirmed_fields_json, []), "response_reason": row.response_reason, "responded_at": row.responded_at, "expires_at": row.expires_at, "state": row.state, "recipient_email": row.recipient_email, "channel_source": row.channel_source}


@router.post("/verification-requests/{request_id}/respond", dependencies=[Depends(csrf_required)])
def respond(request_id: str, payload: VerificationResponse, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_request(db, request_id)
    if not row:
        raise DomainError(404, "NOT_FOUND", "Verification request not found.")
    return respond_verification(db, user, row, payload, request.state.request_id)


@router.get("/processing-jobs/{job_id}")
def processing_job(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise DomainError(404, "NOT_FOUND", "Processing job not found.")
    if job.offer_id:
        offer_visible(db, user, job.offer_id)
    else:
        document = db.get(OfferDocument, job.document_id)
        if not document or document.uploader_user_id != user.id:
            raise DomainError(404, "NOT_FOUND", "Processing job not found.")
    return job_response(db, job)


@router.post("/companies/{company_id}/offers", status_code=201, dependencies=[Depends(csrf_required)])
def issue(company_id: str, payload: IssueOfferRequest, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    offer, record = issue_offer(db, user, company_id, payload, request.state.request_id)
    return {"offer_id": offer.id, "offer_trust_id": offer.offer_trust_id, "issuance_record_id": record.id, "version_no": record.version_no, "issued_at": record.issued_at}


@router.post("/companies/{company_id}/offers/{offer_id}/versions", status_code=201, dependencies=[Depends(csrf_required)])
def version(company_id: str, offer_id: str, payload: IssuanceVersionRequest, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    record = issuance_version(db, user, company_id, offer_id, payload, request.state.request_id)
    return {"issuance_record_id": record.id, "version_no": record.version_no, "issued_at": record.issued_at}
