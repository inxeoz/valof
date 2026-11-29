import json
import logging
import uuid
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.deps import offer_visible
from app.core.audit import dump
from app.core.database import get_db
from app.core.errors import DomainError, sanitize_validation_errors
from app.core.security import create_session_token, iso, utcnow
from app.integrations.supabase_auth import SupabaseUnavailable
from app.main import app
from app.models import (
    Company,
    CompanyMembership,
    Consent,
    FraudCase,
    FraudReport,
    Offer,
    OfferDocument,
    User,
    VerificationRequest,
)
from app.schemas import AppealCreate, IssuanceVersionRequest, VerificationResponse
from app.services.domain import issuance_version
from app.services.ingestion import create_quote, upload_document
from app.services.notifications import notify
from app.services.review import submit_appeal
from app.services.verification import respond_verification


def authenticate(client, user):
    token, csrf, _expires = create_session_token(user)
    client.cookies.set("ot_session", token)
    client.cookies.set("ot_csrf", csrf)
    return {"X-CSRF-Token": csrf}


def public_csrf(client):
    return {"X-CSRF-Token": client.get("/api/v1/auth/csrf").json()["csrf_token"]}


def make_offer(db, candidate, company=None, trust_id="OT-2026-910001"):
    offer = Offer(
        offer_trust_id=trust_id,
        candidate_user_id=candidate.id,
        company_id=company.id if company else None,
        company_legal_name_submitted="Acme",
        candidate_full_name_submitted=candidate.full_name,
        job_title="Engineer",
        currency="INR",
        issue_date="2026-11-29",
        submission_source="STRUCTURED",
    )
    db.add(offer)
    db.flush()
    return offer


def test_framework_errors_use_canonical_envelope(client):
    missing = client.get("/api/v1/no-such-route")
    assert missing.status_code == 404
    body = missing.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"] == "That resource was not found. Check the address and try again."
    assert uuid.UUID(body["error"]["request_id"])
    assert missing.headers["X-Request-ID"] == body["error"]["request_id"]

    wrong_method = client.put("/healthz")
    assert wrong_method.status_code == 400
    error = wrong_method.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["message"] == "This method is not allowed for this resource. Check the request and try again."
    assert "detail" not in wrong_method.json()


def test_request_id_is_validated_uuid(client):
    supplied = "not-a-uuid"
    response = client.get("/api/v1/auth/me", headers={"X-Request-ID": supplied})
    assert response.status_code == 401
    request_id = response.json()["error"]["request_id"]
    assert request_id != supplied
    assert str(uuid.UUID(request_id)) == request_id
    assert response.headers["X-Request-ID"] == request_id

    valid = str(uuid.uuid4())
    echoed = client.get("/api/v1/auth/me", headers={"X-Request-ID": valid})
    assert echoed.json()["error"]["request_id"] == valid


def test_validation_details_are_allowlisted(client):
    response = client.post(
        "/api/v1/auth/register/candidate",
        headers=public_csrf(client),
        json={
            "email": "bad-address",
            "password": "TOPSECRETshort",
            "full_name": "TOPSECRET name",
        },
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["message"] == "Check the highlighted fields and try again."
    for item in error["details"]["errors"]:
        assert set(item) == {"loc", "type", "msg"}
    assert "TOPSECRET" not in response.text


def test_sanitize_validation_errors_drops_exception_context():
    errors = [{
        "type": "value_error",
        "loc": ["body", "password"],
        "msg": "password=TOPSECRET from SELECT users",
        "input": "TOPSECRET",
        "ctx": {"error": RuntimeError("password=TOPSECRET")},
    }]
    cleaned = sanitize_validation_errors(errors)
    assert cleaned == [{"loc": ["body", "password"], "type": "value_error", "msg": "This value is not valid."}]
    assert "TOPSECRET" not in json.dumps(cleaned)


def test_unexpected_error_logs_redacted_traceback(db_session, candidate, monkeypatch, caplog):
    import app.api.v1.auth as auth_router

    def boom(*_args, **_kwargs):
        raise RuntimeError("password=TOPSECRET postgresql://user:hunter2@internal/db")

    monkeypatch.setattr(auth_router, "update_profile", boom)
    app.dependency_overrides[get_db] = lambda: db_session
    local_client = TestClient(app, raise_server_exceptions=False)
    try:
        with caplog.at_level(logging.ERROR):
            response = local_client.patch(
                "/api/v1/me/profile",
                headers=authenticate(local_client, candidate),
                json={},
            )
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PROCESSING_FAILED"
    assert response.json()["error"]["message"] == "The request could not be completed. Try again."
    assert "TOPSECRET" not in response.text
    assert "TOPSECRET" not in caplog.text
    assert "hunter2" not in caplog.text
    assert "Unhandled request failure" in caplog.text


def test_expired_consent_uses_canonical_code(client, db_session, candidate, hr):
    offer = make_offer(db_session, candidate)
    consent = Consent(
        consent_display_id="CR-2026-910001",
        offer_id=offer.id,
        candidate_user_id=candidate.id,
        requester_user_id=hr.id,
        purpose="COMPENSATION_SHARING",
        requested_fields_json=dump(["ctc_paise"]),
        state="REQUESTED",
        expires_at=iso(utcnow() - timedelta(minutes=1)),
    )
    db_session.add(consent)
    db_session.commit()

    response = client.post(
        f"/api/v1/consents/{consent.id}/decision",
        headers=authenticate(client, candidate),
        json={"decision": "APPROVED", "approved_fields": ["ctc_paise"]},
    )
    assert response.status_code == 403
    error = response.json()["error"]
    assert error["code"] == "CONSENT_EXPIRED"
    assert "expired" in error["message"]
    assert "Ask the requester" in error["message"]


def test_appeal_window_closed_is_400_state_conflict(db_session, candidate):
    offer = make_offer(db_session, candidate)
    report = FraudReport(
        report_display_id="FR-2026-910001",
        offer_id=offer.id,
        reporter_user_id=candidate.id,
        subject_type="OFFER",
        subject_id=offer.id,
        allegation="Offer terms do not match the issuer record.",
        evidence_json="[]",
        state="SUBSTANTIATED",
    )
    db_session.add(report)
    db_session.flush()
    case = FraudCase(
        case_display_id="FC-2026-910001",
        report_id=report.id,
        subject_type="OFFER",
        subject_id=offer.id,
        state="SUBSTANTIATED",
        evidence_json="[]",
        decided_at=iso(utcnow() - timedelta(days=31)),
    )
    db_session.add(case)
    db_session.commit()

    with pytest.raises(DomainError) as raised:
        submit_appeal(db_session, candidate, case, AppealCreate(grounds="Matching issuance record is attached.", evidence_ids=[]))
    assert raised.value.status == 400
    assert raised.value.code == "STATE_CONFLICT"
    assert "30-day appeal window" in raised.value.message


def test_notification_invariant_is_private_and_non_fatal(db_session, candidate, caplog):
    with caplog.at_level(logging.WARNING):
        row = notify(
            db_session,
            candidate,
            event_key="TEST-EVENT",
            event_type="TEST",
            subject_id="subject",
            title="Title",
            body="Body",
            link="/admin/offers",
        )
    assert row is None
    assert "Skipped notification with invalid link" in caplog.text
    assert "/admin/offers" not in caplog.text


def test_structured_json_error_is_validation_failure(db_session, candidate):
    consent = Consent(
        consent_display_id="CR-2026-910002",
        candidate_user_id=candidate.id,
        requester_user_id=candidate.id,
        purpose="DOCUMENT_ANALYSIS",
        requested_fields_json=dump(["document_analysis"]),
        approved_fields_json=dump(["document_analysis"]),
        state="APPROVED",
        decided_at=iso(),
        expires_at=iso(utcnow() + timedelta(hours=1)),
    )
    db_session.add(consent)
    db_session.commit()
    quote = create_quote(
        db_session,
        candidate,
        SimpleNamespace(mime_type="image/png", size_bytes=3, page_count=1, analysis_consent_id=consent.id),
    )
    upload = SimpleNamespace(file=BytesIO(b"png"), content_type="image/png", filename="offer.png")
    with pytest.raises(DomainError) as raised:
        upload_document(db_session, candidate, upload, consent.id, quote["quote_id"], "{bad json")
    assert raised.value.status == 400
    assert raised.value.code == "VALIDATION_FAILED"
    assert raised.value.message == "structured_json must be valid JSON. Check it and try again."


def test_issuance_version_without_record_is_not_found(db_session, candidate, hr):
    company = Company(legal_name="Acme", cin="U72900MP2020PTC123456", enrollment_status="ENROLLED")
    db_session.add(company)
    db_session.flush()
    db_session.add(CompanyMembership(user_id=hr.id, company_id=company.id, role="ISSUER", is_active=True))
    offer = make_offer(db_session, candidate, company=company, trust_id="OT-2026-910002")
    db_session.commit()

    with pytest.raises(DomainError) as raised:
        issuance_version(db_session, hr, company.id, offer.id, IssuanceVersionRequest(fields={"job_title": "Lead"}, reason="Update"))
    assert raised.value.status == 404
    assert raised.value.code == "NOT_FOUND"
    assert "No issuance record" in raised.value.message


def test_reviewer_with_missing_report_gets_not_found(db_session, candidate):
    offer = make_offer(db_session, candidate)
    reviewer = User(email="reviewer@example.com", supabase_auth_user_id="reviewer", full_name="Reviewer", role="REVIEWER")
    db_session.add(reviewer)
    db_session.flush()
    db_session.add(FraudCase(
        case_display_id="FC-2026-910002",
        report_id="missing-report",
        subject_type="OFFER",
        subject_id=offer.id,
        state="UNDER_REVIEW",
        assigned_reviewer_user_id=reviewer.id,
        evidence_json="[]",
    ))
    db_session.commit()

    with pytest.raises(DomainError) as raised:
        offer_visible(db_session, reviewer, offer.id)
    assert raised.value.status == 404
    assert raised.value.code == "NOT_FOUND"


def test_document_ownership_errors_are_distinct(client, db_session, candidate):
    other = User(email="other@example.com", supabase_auth_user_id="other", full_name="Other", role="CANDIDATE")
    db_session.add(other)
    db_session.flush()
    document = OfferDocument(
        uploader_user_id=other.id,
        storage_key="2026/11/other.pdf",
        original_filename="offer.pdf",
        mime_type="application/pdf",
        size_bytes=4,
        sha256="digest",
        page_count=1,
    )
    db_session.add(document)
    db_session.commit()

    payload = {
        "company_legal_name": "Acme",
        "candidate_full_name": candidate.full_name,
        "job_title": "Engineer",
        "issue_date": "2026-11-29",
        "currency": "INR",
    }
    headers = authenticate(client, candidate)
    missing = client.post(
        "/api/v1/offers/structured",
        headers=headers,
        json={**payload, "document_id": str(uuid.uuid4())},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"

    foreign = client.post(
        "/api/v1/offers/structured",
        headers=headers,
        json={**payload, "document_id": document.id},
    )
    assert foreign.status_code == 403
    assert foreign.json()["error"]["code"] == "TENANT_MISMATCH"


def test_hr_document_download_requires_active_grant(client, db_session, candidate, hr):
    company = Company(legal_name="Acme", cin="U72900MP2020PTC123456", enrollment_status="ENROLLED")
    db_session.add(company)
    db_session.flush()
    db_session.add(CompanyMembership(user_id=hr.id, company_id=company.id, role="ISSUER", is_active=True))
    offer = make_offer(db_session, candidate, company=company, trust_id="OT-2026-910003")
    document = OfferDocument(
        offer_id=offer.id,
        uploader_user_id=candidate.id,
        storage_key="2026/11/grant.pdf",
        original_filename="offer.pdf",
        mime_type="application/pdf",
        size_bytes=4,
        sha256="digest",
        page_count=1,
    )
    db_session.add(document)
    db_session.commit()

    response = client.get(
        f"/api/v1/offers/{offer.id}/documents/{document.id}/download",
        headers=authenticate(client, hr),
    )
    assert response.status_code == 403
    error = response.json()["error"]
    assert error["code"] == "CONSENT_REQUIRED"
    assert "grant" in error["message"]


def test_auth_outage_is_not_a_login_failure(client, candidate, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise SupabaseUnavailable(502, "EXTERNAL_UNAVAILABLE", "Supabase Auth is unavailable.")

    monkeypatch.setattr("app.services.domain.supabase_auth.login", unavailable)
    response = client.post(
        "/api/v1/auth/login",
        headers=public_csrf(client),
        json={"email": candidate.email, "password": "password123"},
    )
    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "EXTERNAL_UNAVAILABLE"
    assert error["message"] == "Sign-in is unavailable right now. Try again later."
    assert "Supabase" not in response.text

    monkeypatch.setattr("app.services.domain.supabase_auth.register", unavailable)
    registration = client.post(
        "/api/v1/auth/register/candidate",
        headers=public_csrf(client),
        json={"email": "new@example.com", "password": "password1234", "full_name": "New"},
    )
    assert registration.status_code == 502
    assert registration.json()["error"]["code"] == "EXTERNAL_UNAVAILABLE"
    assert registration.json()["error"]["message"] == "Sign-up is unavailable right now. Try again later."


def test_verification_reason_messages_match_rules(db_session, candidate, hr):
    company = Company(legal_name="Acme", cin="U72900MP2020PTC123456", enrollment_status="ENROLLED")
    db_session.add(company)
    db_session.flush()
    db_session.add(CompanyMembership(user_id=hr.id, company_id=company.id, role="ISSUER", is_active=True))
    offer = make_offer(db_session, candidate, company=company, trust_id="OT-2026-910004")
    request = VerificationRequest(
        request_display_id="VR-2026-910001",
        offer_id=offer.id,
        company_id=company.id,
        created_by_user_id=candidate.id,
        recipient_email=hr.email,
        channel_source="COMPANY_PROFILE",
        requested_fields_json=dump(["job_title"]),
        purpose="Confirm offer terms",
        state="AWAITING_RESPONSE",
        expires_at=iso(utcnow() + timedelta(hours=1)),
    )
    db_session.add(request)
    db_session.commit()

    with pytest.raises(DomainError) as denied:
        respond_verification(
            db_session,
            hr,
            request,
            VerificationResponse(outcome="DENIED", confirmed_fields=[], reason="short"),
        )
    assert denied.value.status == 422
    assert denied.value.code == "REVIEW_REASON_REQUIRED"
    assert "at least 20 characters" in denied.value.message

    with pytest.raises(DomainError) as unable:
        respond_verification(
            db_session,
            hr,
            request,
            VerificationResponse(outcome="UNABLE_TO_VERIFY", confirmed_fields=[], reason=""),
        )
    assert unable.value.status == 422
    assert unable.value.code == "REVIEW_REASON_REQUIRED"
    assert "why you cannot verify" in unable.value.message

    ok = respond_verification(
        db_session,
        hr,
        request,
        VerificationResponse(outcome="UNABLE_TO_VERIFY", confirmed_fields=[], reason="Checking"),
    )
    assert ok["state"] == "UNABLE_TO_VERIFY"
