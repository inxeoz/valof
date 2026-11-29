import json
import secrets
from datetime import timedelta

from pypdf import PdfReader
from sqlalchemy import select

from app.core.audit import audit, dump, load
from app.core.config import settings
from app.core.errors import DomainError
from app.core.security import iso, parse_iso, utcnow
from app.models import Consent, ExternalCache, OfferDocument, ProcessingJob
from app.storage.local_store import MIME_EXTENSIONS, document_store


def resolve_consent(db, consent_id):
    if not consent_id:
        return None
    return db.get(Consent, consent_id) or db.scalar(select(Consent).where(Consent.consent_display_id == consent_id))


def sniff_mime(content: bytes) -> str | None:
    if content.startswith(b"%PDF"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def validate_consent(db, actor, consent_id):
    consent = resolve_consent(db, consent_id)
    if not consent or consent.candidate_user_id != actor.id or consent.purpose != "DOCUMENT_ANALYSIS" or consent.state != "APPROVED" or consent.revoked_at:
        raise DomainError(403, "CONSENT_REQUIRED", "Active document-analysis Consent is required.")
    created_at = parse_iso(consent.created_at) or utcnow()
    maximum = iso(created_at + timedelta(minutes=settings.document_analysis_consent_ttl_minutes))
    if parse_iso(consent.expires_at) > parse_iso(maximum):
        consent.expires_at = maximum
        db.commit()
    if parse_iso(consent.expires_at) <= utcnow():
        raise DomainError(403, "CONSENT_REQUIRED", "Active document-analysis Consent is required.")
    return consent


def create_quote(db, actor, payload):
    consent = validate_consent(db, actor, payload.analysis_consent_id)
    if payload.size_bytes > settings.upload_max_bytes:
        raise DomainError(413, "UPLOAD_TOO_LARGE", "The document exceeds the upload limit.")
    if payload.page_count > settings.upload_pdf_max_pages:
        raise DomainError(413, "UPLOAD_TOO_LARGE", "The document exceeds the page limit.")
    credits = payload.page_count * 2
    quote_id = "quote-" + secrets.token_urlsafe(18)
    expires = utcnow() + timedelta(minutes=15)
    db.add(ExternalCache(cache_key="ADAPI_QUOTE:" + quote_id, source="ADAPI", payload_json=dump({"mime_type": payload.mime_type, "size_bytes": payload.size_bytes, "page_count": payload.page_count, "credits": credits, "analysis_consent_id": payload.analysis_consent_id}), expires_at=iso(expires)))
    db.commit()
    return {"quote_id": quote_id, "estimated_pages": payload.page_count, "credits": credits, "currency": "ADAPI_CREDITS", "expires_at": iso(expires), "consent_expires_at": consent.expires_at}


def upload_document(db, actor, file, analysis_consent_id, quote_id, structured_json, request_id: str | None = None):
    consent = validate_consent(db, actor, analysis_consent_id)
    quote = db.get(ExternalCache, "ADAPI_QUOTE:" + (quote_id or ""))
    if not quote or parse_iso(quote.expires_at) <= utcnow():
        raise DomainError(502, "EXTERNAL_QUOTE_REQUIRED", "A valid ADAPI quote must be confirmed before extraction.")
    content = file.file.read(settings.upload_max_bytes + 1)
    if len(content) > settings.upload_max_bytes:
        raise DomainError(413, "UPLOAD_TOO_LARGE", "The document exceeds the upload limit.")
    if not content:
        raise DomainError(400, "VALIDATION_FAILED", "The document is empty.")
    try:
        structured = json.loads(structured_json) if structured_json else None
    except (TypeError, ValueError) as error:
        raise DomainError(400, "VALIDATION_FAILED", "structured_json must be valid JSON. Check it and try again.") from error
    mime = file.content_type
    if mime not in MIME_EXTENSIONS or sniff_mime(content) != mime:
        raise DomainError(415, "UPLOAD_INVALID_TYPE", "Only PDF, PNG and JPEG documents are accepted.")
    page_count = 1
    metadata = None
    if mime == "application/pdf":
        try:
            import io
            reader = PdfReader(io.BytesIO(content))
            page_count = len(reader.pages)
            metadata = dict(reader.metadata or {})
        except Exception as error:
            raise DomainError(400, "VALIDATION_FAILED", "The PDF could not be read.") from error
        if page_count > settings.upload_pdf_max_pages:
            raise DomainError(413, "UPLOAD_TOO_LARGE", "The document exceeds the page limit.")
    quote_data = load(quote.payload_json)
    if quote_data.get("analysis_consent_id") not in {consent.id, consent.consent_display_id}:
        raise DomainError(403, "CONSENT_REQUIRED", "The quote does not belong to the supplied Consent.")
    if quote_data.get("mime_type") != mime or quote_data.get("size_bytes") != len(content) or quote_data.get("page_count") != page_count:
        raise DomainError(400, "VALIDATION_FAILED", "The file metadata or page count does not match the confirmed quote.")
    key, digest = document_store.write_bytes(content, MIME_EXTENSIONS[mime])
    document = OfferDocument(uploader_user_id=actor.id, storage_key=key, original_filename=file.filename or "document", mime_type=mime, size_bytes=len(content), sha256=digest, page_count=page_count, pdf_metadata_json=dump(metadata) if metadata else None, quote_id=quote_id, quote_credits=quote_data.get("credits"), ingestion_state="QUOTED")
    db.add(document)
    db.flush()
    payload = {"structured": structured, "analysis_consent_id": analysis_consent_id, "request_id": request_id}
    job = ProcessingJob(document_id=document.id, job_type="INGEST_EXTRACT", state="QUEUED", payload_json=dump(payload))
    db.add(job)
    audit(db, actor=actor, actor_type="CANDIDATE", action="DOCUMENT_UPLOADED", subject_type="DOCUMENT", subject_id=document.id, metadata={"sha256": digest, "mime_type": mime, "size_bytes": len(content)})
    db.commit()
    return document, job


def job_response(db, job):
    extracted = []
    if job.document_id:
        from app.models import OfferExtractedField
        rows = db.query(OfferExtractedField).filter_by(document_id=job.document_id).all()
        extracted = [{"field_name": row.field_name, "value_text": row.value_text, "source_page": row.source_page, "confidence": row.confidence, "model_name": row.model_name} for row in rows]
    return {"job_id": job.id, "job_type": job.job_type, "state": job.state, "attempts": job.attempts, "max_attempts": job.max_attempts, "offer_id": job.offer_id, "document_id": job.document_id, "error": load(job.error_json), "created_at": job.created_at, "finished_at": job.finished_at, "extracted_fields": extracted, "model_used": next((row["model_name"] for row in extracted if row["model_name"]), None)}
