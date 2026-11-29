import json
import logging
import threading
import time
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import sessionmaker

import app.integrations.adapi as adapi
import app.workers.runner as runner
from app.core.audit import dump, load
from app.core.security import iso, utcnow
from app.integrations.base import ExternalUnavailable, IntegrationResult
from app.models import (
    AuditLog,
    Consent,
    Offer,
    OfferDocument,
    OfferExtractedField,
    ProcessingJob,
    ReviewFlag,
    User,
    VerificationEvidence,
    VerificationRequest,
)
from app.schemas import StructuredOfferRequest
from app.services.domain import create_offer
from app.services.ingestion import create_quote, upload_document


@pytest.fixture
def worker_db(db_session, monkeypatch):
    @contextmanager
    def scope():
        try:
            yield db_session
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise

    monkeypatch.setattr(runner, "session_scope", scope)
    return db_session


def candidate_user(db):
    user = User(email="worker@example.com", supabase_auth_user_id="worker-supabase", full_name="Worker", role="CANDIDATE", email_verified_at=iso())
    db.add(user)
    db.commit()
    return user


def candidate_payload(**extra):
    values = {
        "company_legal_name": "Acme Technologies",
        "candidate_full_name": "Worker",
        "job_title": "Engineer",
        "issue_date": date(2026, 11, 29),
        "currency": "INR",
        "cin": "U72900MP2020PTC123456",
    }
    values.update(extra)
    return StructuredOfferRequest(**values)


def test_govapi_evidence_is_written_once_on_repeated_collection(worker_db, monkeypatch):
    monkeypatch.setattr(
        runner.public_sources,
        "govapi",
        lambda cin, name: IntegrationResult("GOVAPI", "UNAVAILABLE", {}, datetime.now(UTC), limitation="Not configured."),
    )
    candidate = candidate_user(worker_db)
    create_offer(worker_db, candidate, candidate_payload())

    offer = worker_db.query(Offer).one()
    runner.collect_evidence(worker_db, offer)
    worker_db.commit()
    runner.collect_evidence(worker_db, offer)
    worker_db.commit()

    rows = worker_db.query(VerificationEvidence).filter_by(source_type="GOVAPI").all()
    assert len(rows) == 1
    assert rows[0].field_name == "CIN_MATCH"


def test_domain_evidence_uses_hr_email_domain_without_website(worker_db, monkeypatch):
    def available(source):
        return lambda _domain: IntegrationResult(source, "OK", {}, datetime.now(UTC), limitation="Supporting only.")

    monkeypatch.setattr(runner.public_sources, "dns", available("DNS"))
    monkeypatch.setattr(runner.public_sources, "rdap", available("RDAP"))
    monkeypatch.setattr(runner.public_sources, "certificate_history", available("CRT_SH"))
    candidate = candidate_user(worker_db)
    payload = candidate_payload(cin=None, website=None, hr_email="hr@acmetech.example")
    offer, _job = create_offer(worker_db, candidate, payload)

    runner.collect_evidence(worker_db, offer)
    worker_db.commit()

    rows = worker_db.query(VerificationEvidence).filter_by(source_type="DNS").all()
    assert [row.source_ref for row in rows] == ["domain:acmetech.example"]


def test_worker_error_json_does_not_leak_exception_details(worker_db, monkeypatch):
    candidate = candidate_user(worker_db)
    _offer, job = create_offer(worker_db, candidate, candidate_payload())
    job.attempts = job.max_attempts
    worker_db.commit()

    def boom(_db, _offer):
        raise RuntimeError("postgresql://internal DSN with SQL parameters: secret-value")

    monkeypatch.setattr(runner, "collect_evidence", boom)
    runner.run_job(job.id)
    worker_db.expire_all()
    failed = worker_db.get(ProcessingJob, job.id)
    error = load(failed.error_json)
    assert failed.state == "FAILED"
    assert error["code"] == "PROCESSING_FAILED"
    assert "secret-value" not in error["message"]
    assert "SQL" not in error["message"]


def test_expiry_job_records_explicit_audit_action(worker_db):
    candidate = candidate_user(worker_db)
    offer, _job = create_offer(worker_db, candidate, candidate_payload(job_title="Timeout Engineer"))
    request = VerificationRequest(
        request_display_id="VR-2026-900001",
        offer_id=offer.id,
        created_by_user_id=candidate.id,
        recipient_email="hr@example.com",
        channel_source="CANDIDATE_PROVIDED",
        requested_fields_json=dump(["job_title"]),
        purpose="Confirmation",
        state="AWAITING_RESPONSE",
        expires_at=iso(utcnow() - timedelta(seconds=1)),
    )
    worker_db.add(request)
    job = ProcessingJob(job_type="EXPIRE_REQUEST", state="QUEUED", payload_json=dump({}))
    worker_db.add(job)
    worker_db.commit()
    request_id = request.id
    runner.run_job(job.id)
    worker_db.expire_all()
    assert worker_db.get(VerificationRequest, request_id).state == "EXPIRED"
    assert worker_db.query(AuditLog).filter_by(action="VERIFICATION_REQUEST_EXPIRED").count() == 1


def test_extraction_job_stores_fields_without_submitting_offer(worker_db, monkeypatch):
    candidate = candidate_user(worker_db)
    document = OfferDocument(uploader_user_id=candidate.id, storage_key="document-key", original_filename="offer.pdf", mime_type="application/pdf", size_bytes=4, sha256="digest", page_count=1, ingestion_state="QUOTED")
    worker_db.add(document)
    worker_db.flush()
    job = ProcessingJob(document_id=document.id, job_type="INGEST_EXTRACT", state="QUEUED", payload_json=dump({}))
    worker_db.add(job)
    worker_db.commit()

    extracted = {"company_legal_name": "Acme Technologies", "candidate_full_name": "Worker", "job_title": "Engineer", "issue_date": "2026-11-29"}
    monkeypatch.setattr(runner.document_store, "read_bytes", lambda _key: b"%PDF")
    monkeypatch.setattr(adapi, "extract_document", lambda *_args: IntegrationResult("ADAPI", "OK", {"fields": extracted}, datetime.now(UTC)))
    runner.run_job(job.id)
    worker_db.expire_all()

    assert worker_db.query(Offer).count() == 0
    assert worker_db.get(OfferDocument, document.id).offer_id is None
    fields = worker_db.query(OfferExtractedField).all()
    assert len(fields) == len(extracted)
    assert all(field.offer_id is None and field.extraction_method == "ADAPI" for field in fields)

    seed = create_offer(worker_db, candidate, candidate_payload(job_title="Seed Engineer"))[0]
    consent = Consent(
        consent_display_id="CR-2026-900001",
        offer_id=seed.id,
        candidate_user_id=candidate.id,
        requester_user_id=candidate.id,
        purpose="DOCUMENT_ANALYSIS",
        requested_fields_json=dump([]),
        approved_fields_json=dump([]),
        state="APPROVED",
        expires_at=iso(utcnow() + timedelta(hours=1)),
    )
    worker_db.add(consent)
    worker_db.commit()
    offer, _evidence_job = create_offer(worker_db, candidate, candidate_payload(document_id=document.id, analysis_consent_id=consent.id))
    assert worker_db.get(OfferDocument, document.id).offer_id == offer.id
    assert all(field.offer_id == offer.id for field in worker_db.query(OfferExtractedField).all())


def test_quote_page_count_mismatch_is_rejected(db_session, monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

    import app.services.ingestion as ingestion
    from app.core.errors import DomainError

    candidate = candidate_user(db_session)
    seed = create_offer(db_session, candidate, candidate_payload(job_title="Consent Engineer"))[0]
    consent = Consent(
        consent_display_id="CR-2026-900002",
        offer_id=seed.id,
        candidate_user_id=candidate.id,
        requester_user_id=candidate.id,
        purpose="DOCUMENT_ANALYSIS",
        requested_fields_json=dump([]),
        approved_fields_json=dump([]),
        state="APPROVED",
        expires_at=iso(utcnow() + timedelta(hours=1)),
    )
    db_session.add(consent)
    db_session.commit()
    quote = create_quote(db_session, candidate, SimpleNamespace(mime_type="application/pdf", size_bytes=4, page_count=1, analysis_consent_id=consent.id))
    monkeypatch.setattr(ingestion, "PdfReader", lambda _data: SimpleNamespace(pages=[1, 2], metadata={}))
    upload = SimpleNamespace(file=BytesIO(b"%PDF"), content_type="application/pdf", filename="offer.pdf")
    with pytest.raises(DomainError) as raised:
        upload_document(db_session, candidate, upload, consent.id, quote["quote_id"], None)
    assert raised.value.code == "VALIDATION_FAILED"


def test_concurrent_job_claims_run_work_once(db_session, monkeypatch):
    candidate = candidate_user(db_session)
    _offer, job = create_offer(db_session, candidate, candidate_payload(job_title="Concurrent Engineer"))
    job_id = job.id
    db_session.commit()

    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False, expire_on_commit=False)

    @contextmanager
    def scoped():
        with factory() as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    monkeypatch.setattr(runner, "session_scope", scoped)
    calls = []
    call_lock = threading.Lock()

    def slow_collect(_db, _offer):
        with call_lock:
            calls.append(1)
        time.sleep(0.05)

    monkeypatch.setattr(runner, "collect_evidence", slow_collect)
    barrier = threading.Barrier(2)

    def start():
        barrier.wait()
        runner.run_job(job_id)

    threads = [threading.Thread(target=start) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)

    db_session.expire_all()
    claimed = db_session.get(ProcessingJob, job_id)
    assert len(calls) == 1
    assert claimed.attempts == 1
    assert claimed.state == "COMPLETED"


def test_worker_error_json_contract_and_log_redaction(worker_db, monkeypatch, caplog):
    candidate = candidate_user(worker_db)
    _offer, job = create_offer(worker_db, candidate, candidate_payload(job_title="Contract Engineer"))
    job.attempts = job.max_attempts
    worker_db.commit()

    def boom(_db, _offer):
        raise RuntimeError("password=TOPSECRET postgresql://user:hunter2@internal/db")

    monkeypatch.setattr(runner, "collect_evidence", boom)
    with caplog.at_level(logging.ERROR):
        runner.run_job(job.id)
    worker_db.expire_all()

    failed = worker_db.get(ProcessingJob, job.id)
    error = load(failed.error_json)
    assert failed.state == "FAILED"
    assert error["code"] == "PROCESSING_FAILED"
    assert error["source"] == "WORKER"
    assert error["action"]
    assert error["job_id"] == job.id
    assert error["attempt"] == job.attempts
    assert "TOPSECRET" not in json.dumps(error)
    assert "TOPSECRET" not in caplog.text
    assert "hunter2" not in caplog.text


def test_worker_adapi_failure_has_safe_source_and_action(worker_db, monkeypatch):
    candidate = candidate_user(worker_db)
    document = OfferDocument(
        uploader_user_id=candidate.id,
        storage_key="2026/11/adapi.pdf",
        original_filename="offer.pdf",
        mime_type="application/pdf",
        size_bytes=4,
        sha256="digest",
        page_count=1,
        ingestion_state="QUOTED",
    )
    worker_db.add(document)
    worker_db.flush()
    job = ProcessingJob(
        document_id=document.id,
        job_type="INGEST_EXTRACT",
        state="QUEUED",
        payload_json=dump({}),
    )
    worker_db.add(job)
    worker_db.commit()
    job.attempts = job.max_attempts
    worker_db.commit()

    monkeypatch.setattr(runner.document_store, "read_bytes", lambda _key: b"%PDF")

    def fail(*_args, **_kwargs):
        raise ExternalUnavailable("ADAPI", "apikey=TOPSECRET")

    monkeypatch.setattr(adapi, "extract_document", fail)
    runner.run_job(job.id)
    worker_db.expire_all()

    error = load(worker_db.get(ProcessingJob, job.id).error_json)
    assert error["code"] == "PROCESSING_FAILED"
    assert error["source"] == "ADAPI"
    assert error["action"] == "Use structured entry instead."
    assert "TOPSECRET" not in json.dumps(error)


def test_expiry_job_does_not_false_record_evidence_for_overdue_offer(worker_db):
    candidate = candidate_user(worker_db)
    offer, _job = create_offer(worker_db, candidate, candidate_payload(
        job_title="Overdue Engineer",
        acceptance_deadline=date.today() - timedelta(days=1),
    ))
    job = ProcessingJob(job_type="EXPIRE_REQUEST", state="QUEUED", payload_json=dump({}))
    worker_db.add(job)
    worker_db.commit()
    runner.run_job(job.id)
    worker_db.expire_all()
    assert worker_db.get(Offer, offer.id).lifecycle_status == "EXPIRED"
    assert worker_db.get(Offer, offer.id).processing_status != "COMPLETED"
    assert worker_db.query(AuditLog).filter_by(action="EVIDENCE_RECORDED").count() == 0


class _FakeGovapiResponse:
    def __init__(self, payload):
        self._payload = payload
        self.content = json.dumps(payload).encode()

    def json(self):
        return self._payload


def test_govapi_paginates_with_exact_filter_and_snapshot_date(monkeypatch):
    from datetime import UTC, datetime

    import app.integrations.public_sources as public_sources

    monkeypatch.setattr(public_sources.settings, "govapi", "synthetic-test-key")
    calls = []

    def fake_get(url, *, params=None, headers=None):
        calls.append(dict(params))
        offset = int(params["offset"])
        size = 50 if offset == 200 else 100
        records = [{"CIN": "OTHER", "CompanyName": "Other"}] * size
        if offset == 100:
            records[0] = {"CIN": "U72900MP2020PTC123456", "CompanyName": "Acme"}
        return _FakeGovapiResponse({"records": records, "total": 250, "metadata": {"datasetMetadataDate": "2026-10-13"}})

    monkeypatch.setattr(public_sources, "_get", fake_get)
    result = public_sources.govapi(" u72900mp2020ptc123456 ", "Acme")
    assert result.status == "OK"
    assert result.snapshot_at == datetime(2026, 10, 13, tzinfo=UTC)
    assert len(calls) == 3
    assert [call["offset"] for call in calls] == [0, 100, 200]
    assert all(call["format"] == "json" and call["limit"] == 100 for call in calls)
    assert all(call["filters[CIN]"] == "U72900MP2020PTC123456" for call in calls)
    assert result.payload["record_count"] == 250
    assert len(result.payload["records"]) == 1
    assert "not live MCA21" in result.limitation
    assert "synthetic-test-key" not in json.dumps(result.payload)


def test_govapi_empty_records_do_not_raise_and_cap_is_bounded(monkeypatch):
    import app.integrations.public_sources as public_sources

    monkeypatch.setattr(public_sources.settings, "govapi", "synthetic-test-key")
    monkeypatch.setattr(public_sources, "_get", lambda *_args, **_kwargs: _FakeGovapiResponse({"records": [], "total": 0}))
    empty = public_sources.govapi("U72900MP2020PTC123456", "Acme")
    assert empty.status == "EMPTY"
    assert empty.payload["records"] == []

    calls = []

    def full_page(*_args, **kwargs):
        params = kwargs["params"]
        calls.append(params["offset"])
        return _FakeGovapiResponse({"records": [{"CIN": "OTHER"}] * 100, "total": 10000})

    monkeypatch.setattr(public_sources, "_get", full_page)
    capped = public_sources.govapi("U72900MP2020PTC123456", "Acme")
    assert len(calls) == public_sources.GOVAPI_PAGE_CAP
    assert "page cap" in capped.limitation
    assert "not live MCA21" in capped.limitation


def test_map_extracted_text_falls_back_only_on_rate_limit(monkeypatch):
    from app.core.config import settings
    from app.integrations import opencode

    fields = {
        "company_legal_name": "Acme", "candidate_full_name": "Asha",
        "job_title": "Engineer", "issue_date": "2026-11-29",
    }
    calls = []

    class _Response:
        def __init__(self, status_code, content):
            self.status_code = status_code
            self.content = content.encode()
            self.text = content

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": self.text}}]}

    def fake_post(*_args, **kwargs):
        calls.append(kwargs["json"]["model"])
        return _Response(429, "rate limited") if len(calls) == 1 else _Response(200, json.dumps(fields))

    monkeypatch.setattr(opencode.settings, "opencodeapi", "synthetic-test-key")
    monkeypatch.setattr(opencode.httpx, "post", fake_post)
    result = opencode.map_extracted_text("Offer text", list(StructuredOfferRequest.model_fields))
    assert result.status == "OK"
    assert calls == [settings.opencode_primary_model, settings.opencode_fallback_model]
    assert result.payload["model_name"] == settings.opencode_fallback_model
    assert result.payload["prompt_version"] == opencode.MAPPING_PROMPT_VERSION
    assert result.raw_ref

    calls.clear()

    def strict_post(*_args, **kwargs):
        calls.append(kwargs["json"]["model"])
        return _Response(200, json.dumps({**fields, "invented": "value"}))

    monkeypatch.setattr(opencode.httpx, "post", strict_post)
    strict_failure = opencode.map_extracted_text("Offer text", list(StructuredOfferRequest.model_fields))
    assert strict_failure.status == "UNAVAILABLE"
    assert len(calls) == 1
    assert "no fallback" in strict_failure.limitation


def test_ingest_job_records_llm_provenance_on_extraction_and_evidence(worker_db, monkeypatch):
    candidate = candidate_user(worker_db)
    document = OfferDocument(uploader_user_id=candidate.id, storage_key="llm-document", original_filename="offer.pdf", mime_type="application/pdf", size_bytes=4, sha256="llm-digest", page_count=1, ingestion_state="QUOTED")
    worker_db.add(document)
    worker_db.flush()
    job = ProcessingJob(document_id=document.id, job_type="INGEST_EXTRACT", state="QUEUED", payload_json=dump({}))
    worker_db.add(job)
    worker_db.commit()

    fields = {"company_legal_name": "Acme", "candidate_full_name": "Worker", "job_title": "Engineer", "issue_date": "2026-11-29"}
    monkeypatch.setattr(runner.document_store, "read_bytes", lambda _key: b"%PDF")
    monkeypatch.setattr(adapi, "extract_document", lambda *_args: IntegrationResult("ADAPI", "OK", {"text": "unstructured offer letter"}, datetime.now(UTC)))
    monkeypatch.setattr(runner, "map_extracted_text", lambda text, requested: IntegrationResult(
        "OPENCODE", "OK",
        {"fields": fields, "model_name": "gpt-5-nano", "prompt_version": "strict-json-v1", "schema_version": "structured-offer-v1"},
        datetime.now(UTC), raw_ref="raw/llm-response.json", limitation="Model extraction is Evidence only.",
    ))
    runner.run_job(job.id)
    worker_db.expire_all()
    extracted = worker_db.query(OfferExtractedField).filter_by(document_id=document.id).all()
    assert extracted
    assert all(field.extraction_method == "OPENCODE" for field in extracted)
    assert all(field.model_name == "gpt-5-nano" and field.mapping_version == "strict-json-v1" for field in extracted)
    assert all(field.source_text == "raw_ref:raw/llm-response.json" for field in extracted)

    seed = create_offer(worker_db, candidate, candidate_payload(job_title="Seed Engineer"))[0]
    consent = Consent(
        consent_display_id="CR-2026-900003", offer_id=seed.id, candidate_user_id=candidate.id,
        requester_user_id=candidate.id, purpose="DOCUMENT_ANALYSIS", requested_fields_json=dump([]),
        approved_fields_json=dump([]), state="APPROVED", expires_at=iso(utcnow() + timedelta(hours=1)),
    )
    worker_db.add(consent)
    worker_db.commit()
    offer, _evidence_job = create_offer(worker_db, candidate, candidate_payload(document_id=document.id, analysis_consent_id=consent.id))
    evidence = worker_db.query(VerificationEvidence).filter_by(offer_id=offer.id, source_type="OPENCODE", source_ref=f"document:{document.id}").one()
    assert evidence.model_name == "gpt-5-nano"
    assert evidence.prompt_version == "strict-json-v1"
    assert evidence.raw_ref == "raw/llm-response.json"


def test_next_display_id_is_unique_and_sequential_under_concurrency(db_session):
    from app.core.audit import next_display_id

    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False, expire_on_commit=False)
    values = []
    errors = []
    barrier = threading.Barrier(8)

    def allocate():
        try:
            with factory() as session:
                barrier.wait(timeout=10)
                value = next_display_id(session, "CONCURRENCY", "OT")
                session.commit()
                values.append(value)
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=allocate) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert not any(thread.is_alive() for thread in threads)
    assert not errors, errors
    assert len(set(values)) == 8
    numbers = sorted(int(value.rsplit("-", 1)[1]) for value in values)
    assert numbers == list(range(1, 9))
    assert all(value.startswith(f"OT-{utcnow().year}-") for value in values)


def test_duplicate_document_sha_creates_flag_without_status_change(worker_db):
    candidate = candidate_user(worker_db)
    seed = create_offer(worker_db, candidate, candidate_payload(job_title="Consent Engineer"))[0]
    consent = Consent(
        consent_display_id="CR-2026-900004", offer_id=seed.id, candidate_user_id=candidate.id,
        requester_user_id=candidate.id, purpose="DOCUMENT_ANALYSIS", requested_fields_json=dump([]),
        approved_fields_json=dump([]), state="APPROVED", expires_at=iso(utcnow() + timedelta(hours=1)),
    )
    documents = [
        OfferDocument(uploader_user_id=candidate.id, storage_key=f"dup-document-{index}", original_filename="offer.pdf", mime_type="application/pdf", size_bytes=4, sha256="same-digest", page_count=1, ingestion_state="COMPLETED")
        for index in range(2)
    ]
    worker_db.add_all([consent, *documents])
    worker_db.commit()
    first, _first_job = create_offer(worker_db, candidate, candidate_payload(
        company_legal_name="First Company", job_title="First Role", document_id=documents[0].id, analysis_consent_id=consent.id,
    ))
    second, _second_job = create_offer(worker_db, candidate, candidate_payload(
        company_legal_name="Second Company", job_title="Second Role", document_id=documents[1].id, analysis_consent_id=consent.id,
    ))
    worker_db.expire_all()
    flags = worker_db.query(ReviewFlag).filter_by(offer_id=second.id, reason_code="DUPLICATE_OFFER").all()
    assert len(flags) == 1
    assert first.offer_trust_id in flags[0].detail
    audit_row = worker_db.query(AuditLog).filter_by(action="DUPLICATE_OFFER_DETECTED", offer_id=second.id).one()
    assert load(audit_row.metadata_json)["signals"] == ["SHA256"]
    assert first.authenticity_status == "PENDING_VERIFICATION"
    assert second.authenticity_status == "PENDING_VERIFICATION"
    assert worker_db.query(ReviewFlag).filter_by(offer_id=first.id).count() == 0
