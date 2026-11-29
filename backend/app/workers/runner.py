import json
import logging
from datetime import date

from sqlalchemy import select, update

from app.core.audit import audit, dump, extraction_raw_ref, load
from app.core.database import session_scope
from app.core.errors import DomainError, normalize_request_id, safe_traceback
from app.core.security import iso, parse_iso, utcnow
from app.integrations import public_sources
from app.integrations.opencode import map_extracted_text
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
    website_domain = urlsplit(company_website if "://" in company_website else "https://" + company_website).hostname if company_website else None
    email_domain = offer.hr_email.rsplit("@", 1)[-1].lower() if offer.hr_email and "@" in offer.hr_email else None
    domains = [item for item in dict.fromkeys([website_domain, email_domain]) if item]
    if offer.cin:
        result = public_sources.govapi(offer.cin, offer.company_legal_name_submitted)
        _evidence(db, offer, "GOVAPI", result, "CIN_MATCH", "Exact CIN lookup in the configured GOVAPI snapshot.", result.limitation, "cin:" + offer.cin)
    for domain in domains:
        for source, check, call in (
            ("DNS", "DOMAIN_PRESENT", public_sources.dns),
            ("RDAP", "RDAP_PRESENT", public_sources.rdap),
            ("CRT_SH", "CERTIFICATE_HISTORY", public_sources.certificate_history),
        ):
            result = call(domain)
            _evidence(db, offer, source, result, check, f"{source} supporting check for {domain}.", result.limitation, "domain:" + domain)


EXTRACTION_FIELDS = [field for field in StructuredOfferRequest.model_fields if field not in {"document_id", "analysis_consent_id"}]
DETERMINISTIC_PROMPT_VERSION = "deterministic-v1"


def _adapi_text(payload: dict) -> str | None:
    for key in ("text", "raw_text", "extracted_text", "content"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _run_ingest(db, job):
    document = db.get(OfferDocument, job.document_id)
    if not document:
        raise DomainError(500, "PROCESSING_FAILED", "Document not found")
    payload = load(job.payload_json, {})
    structured = payload.get("structured")
    if structured:
        extracted = structured
        provenance = {
            "extraction_method": "STRUCTURED", "model_name": None,
            "prompt_version": DETERMINISTIC_PROMPT_VERSION,
            "raw_ref": evidence_store.write_json({"source": "STRUCTURED", "fields": extracted})[1],
        }
    else:
        from app.integrations.adapi import extract_document
        from app.integrations.base import ExternalUnavailable
        try:
            result = extract_document(document_store.read_bytes(document.storage_key), document.mime_type, document.original_filename)
        except ExternalUnavailable as error:
            document.ingestion_state = "FAILED"
            db.commit()
            raise DomainError(502, "EXTERNAL_UNAVAILABLE", "ADAPI extraction is unavailable. Use structured entry instead.") from error
        adapi_ref = evidence_store.write_json({"source": "ADAPI", "payload": result.payload})[1]
        extracted = result.payload.get("fields") or {}
        if extracted:
            provenance = {
                "extraction_method": "ADAPI", "model_name": None,
                "prompt_version": DETERMINISTIC_PROMPT_VERSION, "raw_ref": adapi_ref,
            }
        else:
            text = _adapi_text(result.payload)
            mapped = map_extracted_text(text, EXTRACTION_FIELDS) if text else None
            extracted = (mapped or {}).payload.get("fields") if mapped and mapped.status == "OK" else {}
            provenance = {
                "extraction_method": "OPENCODE" if extracted else "ADAPI",
                "model_name": mapped.payload.get("model_name") if mapped and extracted else None,
                "prompt_version": mapped.payload.get("prompt_version") if mapped and extracted else DETERMINISTIC_PROMPT_VERSION,
                "raw_ref": mapped.raw_ref if mapped else adapi_ref,
            }
    required = ("company_legal_name", "candidate_full_name", "job_title", "issue_date")
    if not all(extracted.get(field) for field in required):
        document.ingestion_state = "FAILED"
        db.commit()
        raise DomainError(502, "EXTERNAL_UNAVAILABLE", "ADAPI did not return the required Offer fields. Use structured entry instead.")
    normalized = StructuredOfferRequest.model_validate(extracted).model_dump(mode="json", exclude_unset=True)
    for field, value in normalized.items():
        if field in {"document_id", "analysis_consent_id"}:
            continue
        db.add(OfferExtractedField(
            offer_id=None, document_id=document.id, field_name=field,
            value_text=str(value) if value is not None else None,
            extraction_method=provenance["extraction_method"], model_name=provenance["model_name"],
            mapping_version=provenance["prompt_version"],
            source_text=extraction_raw_ref(provenance["raw_ref"]) if provenance["raw_ref"] else None,
        ))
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
        job_offer = db.get(Offer, job.offer_id) if job.offer_id else None
        if job_offer:
            job_offer.processing_status = "PROCESSING"
        db.commit()
        try:
            if job.job_type == "COLLECT_EVIDENCE" and job_offer:
                collect_evidence(db, job_offer)
                decide(db, job_offer)
                on_evidence_status_changed(db, job_offer, job.id)
                job_offer.processing_status = "COMPLETED"
                job_offer.completed_at = iso()
            elif job.job_type == "INGEST_EXTRACT":
                _run_ingest(db, job)
                job = db.get(ProcessingJob, job.id)
            elif job.job_type == "EXPIRE_REQUEST":
                for request in db.query(VerificationRequest).filter_by(state="AWAITING_RESPONSE").all():
                    if parse_iso(request.expires_at) <= utcnow():
                        request.state = "EXPIRED"
                        related_offer = db.get(Offer, request.offer_id)
                        if related_offer:
                            add_check(db, related_offer, "COMPANY_CONFIRMATION", "NOT_AVAILABLE", "The Company did not respond before the confirmation request expired. Non-response is not a denial.", source="COMPANY_CONFIRMATION", source_ref=request.request_display_id)
                            decide(db, related_offer)
                        audit(db, actor_type="SYSTEM", action="VERIFICATION_REQUEST_EXPIRED", subject_type="VERIFICATION_REQUEST", subject_id=request.id, offer_id=request.offer_id, metadata={"outcome": "EXPIRED"})
                today = date.today()
                for overdue_offer in db.query(Offer).filter(Offer.lifecycle_status.in_(("OFFERED", "ACCEPTED"))).all():
                    if overdue_offer.acceptance_deadline and date.fromisoformat(overdue_offer.acceptance_deadline) < today:
                        previous_status = overdue_offer.lifecycle_status
                        overdue_offer.lifecycle_status = "EXPIRED"
                        overdue_offer.updated_at = iso()
                        audit(db, actor_type="SYSTEM", action="LIFECYCLE_CHANGED", subject_type="OFFER", subject_id=overdue_offer.id, offer_id=overdue_offer.id, metadata={"previous_status": previous_status, "new_status": "EXPIRED", "reason_code": "ACCEPTANCE_DEADLINE_PASSED"})
                        on_lifecycle_changed(db, overdue_offer, "EXPIRED", f"{job.id}:{overdue_offer.id}")
            else:
                raise DomainError(500, "PROCESSING_FAILED", "Unsupported job type")
            job.state = "COMPLETED"
            job.finished_at = iso()
            if job_offer:
                job_offer.processing_status = "COMPLETED"
                job_offer.completed_at = iso()
                audit(db, actor_type="SYSTEM", action="EVIDENCE_RECORDED", subject_type="OFFER", subject_id=job_offer.id, offer_id=job_offer.id, metadata={"job_id": job.id})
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
