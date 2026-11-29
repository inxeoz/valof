import json
import logging
from datetime import date

from sqlalchemy import select, update

from app.core.audit import audit, dump, load
from app.core.database import session_scope
from app.core.errors import DomainError, normalize_request_id, safe_traceback
from app.core.security import iso, parse_iso, utcnow
from app.integrations import public_sources
from app.models import (
    Offer,
    OfferDocument,
    OfferExtractedField,
    ProcessingJob,
    VerificationEvidence,
    VerificationRequest,
)
from app.rules.decision import add_check, decide
from app.schemas import StructuredOfferRequest
from app.services.notifications import on_evidence_status_changed, on_lifecycle_changed
from app.storage.local_store import document_store, evidence_store

logger = logging.getLogger(__name__)

WORKER_SAFE_MESSAGES = frozenset({
    "Document not found",
    "ADAPI extraction is unavailable. Use structured entry instead.",
    "ADAPI did not return the required Offer fields. Use structured entry instead.",
    "Unsupported job type",
})


def _public_job_error(job, error):
    message = "Offer processing failed. Use structured entry or try again."
    if isinstance(error, DomainError) and error.message in WORKER_SAFE_MESSAGES:
        message = error.message
    source = "ADAPI" if message.startswith("ADAPI") else "WORKER"
    action = (
        "Use structured entry instead."
        if source == "ADAPI"
        else "Retry the job. If it fails again, contact support with the job ID."
    )
    payload = load(job.payload_json, {})
    request_id = payload.get("request_id") if isinstance(payload, dict) else None
    return {
        "code": "PROCESSING_FAILED",
        "message": message,
        "source": source,
        "action": action,
        "job_id": job.id,
        "request_id": normalize_request_id(request_id) if request_id else None,
        "attempt": job.attempts,
    }


def _evidence(db, offer, source, result, check_code, summary, limitation, ref):
    check = add_check(db, offer, check_code, "PASSED" if result.status == "OK" else "NOT_AVAILABLE" if result.status in {"EMPTY", "UNAVAILABLE"} else "FAILED", summary, observed=result.payload, source=source, source_ref=ref, limitation=limitation)
    db.flush()  # add_check may have queued the same Evidence row; autoflush is disabled.
    existing = db.query(VerificationEvidence).filter_by(offer_id=offer.id, source_type=source, source_ref=ref, field_name=check_code).first()
    raw_ref = None
    if result.payload:
        _, raw_ref = evidence_store.write_json({"source": source, "payload": result.payload, "retrieved_at": iso()})
    if existing:
        existing.summary = summary
        existing.limitation = limitation
        existing.retrieved_at = iso()
        existing.raw_ref = raw_ref
    else:
        db.add(VerificationEvidence(offer_id=offer.id, check_id=check.id, source_type=source, source_ref=ref, field_name=check_code, summary=summary, limitation=limitation, observed_value=json.dumps(result.payload, default=str), retrieved_at=iso(), snapshot_at=iso(result.snapshot_at) if result.snapshot_at else None, raw_ref=raw_ref))


def collect_evidence(db, offer):
    from urllib.parse import urlsplit
    company_website = offer.website
    domain = urlsplit(company_website if "://" in company_website else "https://" + company_website).hostname if company_website else None
    if offer.cin:
        result = public_sources.govapi(offer.cin, offer.company_legal_name_submitted)
        _evidence(db, offer, "GOVAPI", result, "CIN_MATCH", "Exact CIN lookup in the configured GOVAPI snapshot.", result.limitation, "cin:" + offer.cin)
    if domain:
        for source, check, call in (
            ("DNS", "DOMAIN_PRESENT", public_sources.dns),
            ("RDAP", "RDAP_PRESENT", public_sources.rdap),
            ("CRT_SH", "CERTIFICATE_HISTORY", public_sources.certificate_history),
        ):
            result = call(domain)
            _evidence(db, offer, source, result, check, f"{source} supporting check for {domain}.", result.limitation, "domain:" + domain)


def _run_ingest(db, job):
    document = db.get(OfferDocument, job.document_id)
    if not document:
        raise DomainError(500, "PROCESSING_FAILED", "Document not found")
    payload = load(job.payload_json, {})
    structured = payload.get("structured")
    if structured:
        StructuredOfferRequest.model_validate(structured)
        extracted = structured
    else:
        from app.integrations.adapi import extract_document
        from app.integrations.base import ExternalUnavailable
        try:
            result = extract_document(document_store.read_bytes(document.storage_key), document.mime_type, document.original_filename)
        except ExternalUnavailable as error:
            document.ingestion_state = "FAILED"
            db.commit()
            raise DomainError(502, "EXTERNAL_UNAVAILABLE", "ADAPI extraction is unavailable. Use structured entry instead.") from error
        extracted = result.payload.get("fields") or {}
    required = ("company_legal_name", "candidate_full_name", "job_title", "issue_date")
    if not all(extracted.get(field) for field in required):
        document.ingestion_state = "FAILED"
        db.commit()
        raise DomainError(502, "EXTERNAL_UNAVAILABLE", "ADAPI did not return the required Offer fields. Use structured entry instead.")
    StructuredOfferRequest.model_validate(extracted)
    for field, value in extracted.items():
        db.add(OfferExtractedField(offer_id=None, document_id=document.id, field_name=field, value_text=str(value) if value is not None else None, extraction_method="STRUCTURED" if structured else "ADAPI", model_name=None, mapping_version="1"))
    document.ingestion_state = "COMPLETED"
    db.commit()



def run_job(job_id: str):
    with session_scope() as db:
        claimed = db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id, ProcessingJob.state == "QUEUED")
            .values(state="PROCESSING", attempts=ProcessingJob.attempts + 1, started_at=iso())
        )
        db.commit()
        if claimed.rowcount != 1:
            return
        job = db.get(ProcessingJob, job_id)
        offer = db.get(Offer, job.offer_id) if job.offer_id else None
        if offer:
            offer.processing_status = "PROCESSING"
        db.commit()
        try:
            if job.job_type == "COLLECT_EVIDENCE" and offer:
                collect_evidence(db, offer)
                decide(db, offer)
                on_evidence_status_changed(db, offer, job.id)
                offer.processing_status = "COMPLETED"
                offer.completed_at = iso()
            elif job.job_type == "INGEST_EXTRACT":
                _run_ingest(db, job)
                job = db.get(ProcessingJob, job.id)
            elif job.job_type == "EXPIRE_REQUEST":
                for request in db.query(VerificationRequest).filter_by(state="AWAITING_RESPONSE").all():
                    if parse_iso(request.expires_at) <= utcnow():
                        request.state = "EXPIRED"
                        offer = db.get(Offer, request.offer_id)
                        if offer:
                            add_check(db, offer, "COMPANY_CONFIRMATION", "NOT_AVAILABLE", "The Company did not respond before the confirmation request expired. Non-response is not a denial.", source="COMPANY_CONFIRMATION", source_ref=request.request_display_id)
                            decide(db, offer)
                        audit(db, actor_type="SYSTEM", action="VERIFICATION_REQUEST_EXPIRED", subject_type="VERIFICATION_REQUEST", subject_id=request.id, offer_id=request.offer_id, metadata={"outcome": "EXPIRED"})
                today = date.today()
                for offer in db.query(Offer).filter(Offer.lifecycle_status.in_(("OFFERED", "ACCEPTED"))).all():
                    if offer.acceptance_deadline and date.fromisoformat(offer.acceptance_deadline) < today:
                        previous_status = offer.lifecycle_status
                        offer.lifecycle_status = "EXPIRED"
                        offer.updated_at = iso()
                        audit(db, actor_type="SYSTEM", action="LIFECYCLE_CHANGED", subject_type="OFFER", subject_id=offer.id, offer_id=offer.id, metadata={"previous_status": previous_status, "new_status": "EXPIRED", "reason_code": "ACCEPTANCE_DEADLINE_PASSED"})
                        on_lifecycle_changed(db, offer, "EXPIRED", f"{job.id}:{offer.id}")
            else:
                raise DomainError(500, "PROCESSING_FAILED", "Unsupported job type")
            job.state = "COMPLETED"
            job.finished_at = iso()
            if offer:
                offer.processing_status = "COMPLETED"
                offer.completed_at = iso()
                audit(db, actor_type="SYSTEM", action="EVIDENCE_RECORDED", subject_type="OFFER", subject_id=offer.id, offer_id=offer.id, metadata={"job_id": job.id})
            db.commit()
        except Exception as error:
            db.rollback()
            logger.error("Processing job %s failed\n%s", job_id, safe_traceback(error), extra={"job_id": job_id})
            job = db.get(ProcessingJob, job_id)
            job.state = "FAILED" if job.attempts >= job.max_attempts else "QUEUED"
            job.finished_at = iso() if job.state == "FAILED" else None
            job.error_json = dump(_public_job_error(job, error))
            offer = db.get(Offer, job.offer_id) if job.offer_id else None
            if offer:
                offer.processing_status = "FAILED" if job.state == "FAILED" else "QUEUED"
            db.commit()
            if job.state == "QUEUED":
                run_job(job.id)


def run_pending_jobs(limit=20):
    with session_scope() as db:
        ids = [row.id for row in db.query(ProcessingJob).filter_by(state="QUEUED").order_by(ProcessingJob.created_at).limit(limit).all()]
    for job_id in ids:
        run_job(job_id)


def enqueue_expiry_job():
    with session_scope() as db:
        existing = db.scalar(select(ProcessingJob).where(ProcessingJob.job_type == "EXPIRE_REQUEST", ProcessingJob.state == "QUEUED"))
        if not existing:
            db.add(ProcessingJob(job_type="EXPIRE_REQUEST", state="QUEUED", payload_json=dump({})))
