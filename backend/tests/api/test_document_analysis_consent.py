import io
from datetime import UTC, datetime, timedelta

import pytest
from pypdf import PdfWriter

from app.core.config import settings
from app.core.security import create_session_token
from app.models import AuditLog, Consent, Offer, OfferDocument
from app.services.ingestion import validate_consent
from app.storage.local_store import LocalStore


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    from app.api.deps import rate_limiter

    rate_limiter.requests.clear()
    yield
    rate_limiter.requests.clear()


def authenticate(client, user):
    token, csrf, _expires = create_session_token(user)
    client.cookies.set("ot_session", token)
    client.cookies.set("ot_csrf", csrf)
    return {"X-CSRF-Token": csrf}


def future_expiry():
    return iso_format(datetime.now(UTC) + timedelta(hours=1))


def iso_format(value):
    return value.isoformat().replace("+00:00", "Z")


def test_document_analysis_consent_is_self_service_and_audited(client, db_session, candidate):
    headers = authenticate(client, candidate)
    response = client.post(
        "/api/v1/consents/document-analysis",
        headers=headers,
        json={"expires_at": future_expiry()},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"consent_id", "id", "state", "expires_at"}
    assert body["state"] == "APPROVED"
    row = db_session.get(Consent, body["id"])
    assert row is not None
    assert row.offer_id is None
    assert row.purpose == "DOCUMENT_ANALYSIS"
    assert row.candidate_user_id == candidate.id
    assert row.requester_user_id == candidate.id
    assert validate_consent(db_session, candidate, row.id) == row
    assert validate_consent(db_session, candidate, body["consent_id"]) == row
    audit = db_session.query(AuditLog).filter_by(action="CONSENT_APPROVED").one()
    assert audit.subject_id == row.id
    assert audit.offer_id is None
    quote = client.post(
        "/api/v1/offers/ingest/quote",
        headers=headers,
        json={
            "mime_type": "application/pdf",
            "size_bytes": 1024,
            "page_count": 1,
            "analysis_consent_id": body["consent_id"],
        },
    )
    assert quote.status_code == 200, quote.text


def test_document_analysis_consent_requires_candidate_auth_and_csrf(client, db_session, candidate, hr):
    expires_at = future_expiry()
    response = client.post("/api/v1/consents/document-analysis", json={"expires_at": expires_at})
    assert response.status_code == 401
    headers = authenticate(client, hr)
    response = client.post("/api/v1/consents/document-analysis", headers=headers, json={"expires_at": expires_at})
    assert response.status_code == 403
    headers = {**authenticate(client, candidate), "X-CSRF-Token": "wrong"}
    response = client.post(
        "/api/v1/consents/document-analysis",
        headers=headers,
        json={"expires_at": expires_at},
    )
    assert response.status_code == 403
    assert db_session.query(Consent).count() == 0


def test_document_analysis_consent_rejects_past_expiry_and_naive_timestamp(client, db_session, candidate):
    headers = authenticate(client, candidate)
    past = iso_format(datetime.now(UTC) - timedelta(minutes=1))
    response = client.post("/api/v1/consents/document-analysis", headers=headers, json={"expires_at": past})
    assert response.status_code == 400
    response = client.post(
        "/api/v1/consents/document-analysis",
        headers=headers,
        json={"expires_at": "2099-01-01T00:00:00"},
    )
    assert response.status_code == 400
    assert db_session.query(Consent).count() == 0


def test_document_analysis_consent_does_not_break_consent_views(client, db_session, candidate):
    headers = authenticate(client, candidate)
    created = client.post(
        "/api/v1/consents/document-analysis",
        headers=headers,
        json={"expires_at": future_expiry()},
    ).json()
    inbox = client.get("/api/v1/consents/inbox", headers=headers)
    assert inbox.status_code == 200, inbox.text
    item = next(item for item in inbox.json()["items"] if item["id"] == created["id"])
    assert item["purpose"] == "DOCUMENT_ANALYSIS"
    assert item["offer_trust_id"] is None
    detail = client.get(f"/api/v1/consents/{created['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["offer_trust_id"] is None
    revoked = client.post(
        f"/api/v1/consents/{created['id']}/revoke",
        headers=headers,
        json={"reason": "No longer needed"},
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["state"] == "REVOKED"



def create_consent(client, headers, expires_at=None):
    response = client.post(
        "/api/v1/consents/document-analysis",
        headers=headers,
        json={"expires_at": expires_at or future_expiry()},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_quote(client, headers, consent_id, content, mime_type="application/pdf", page_count=1):
    response = client.post(
        "/api/v1/offers/ingest/quote",
        headers=headers,
        json={"mime_type": mime_type, "size_bytes": len(content), "page_count": page_count, "analysis_consent_id": consent_id},
    )
    assert response.status_code == 200, response.text
    return response.json()


def upload(client, headers, consent_id, quote_id, filename, content, mime_type):
    return client.post(
        "/api/v1/offers/ingest",
        headers=headers,
        data={"analysis_consent_id": consent_id, "quote_id": quote_id},
        files={"file": (filename, content, mime_type)},
    )


def test_document_analysis_consent_is_capped_and_enforced_expiry_is_returned(client, db_session, candidate):
    from app.core.security import parse_iso

    headers = authenticate(client, candidate)
    created = create_consent(client, headers, iso_format(datetime.now(UTC) + timedelta(days=30)))
    quote = create_quote(client, headers, created["consent_id"], b"%PDF-1.4 minimal")

    maximum = iso_format(datetime.now(UTC) + timedelta(minutes=settings.document_analysis_consent_ttl_minutes))
    assert parse_iso(created["expires_at"]) <= parse_iso(maximum) + timedelta(seconds=1)
    assert parse_iso(quote["consent_expires_at"]) <= parse_iso(maximum) + timedelta(seconds=1)
    row = db_session.get(Consent, created["id"])
    assert row.expires_at == quote["consent_expires_at"]


def test_upload_rejects_content_that_does_not_match_declared_type(client, db_session, candidate):
    headers = authenticate(client, candidate)
    for mime, content in (("image/png", b"%PDF-1.4 not a png"), ("image/jpeg", b"plain text"), ("application/pdf", b"not a pdf")):
        created = create_consent(client, headers)
        quote = create_quote(client, headers, created["consent_id"], content, mime_type=mime)
        response = upload(client, headers, created["consent_id"], quote["quote_id"], "offer.bin", content, mime)
        assert response.status_code == 415, response.text
        assert response.json()["error"]["code"] == "UPLOAD_INVALID_TYPE"
    assert db_session.query(OfferDocument).count() == 0


def test_upload_accepts_matching_magic_bytes(client, db_session, candidate, tmp_path, monkeypatch):
    import app.api.v1.offers as offers_router
    import app.services.ingestion as ingestion

    store = LocalStore(str(tmp_path))
    monkeypatch.setattr(ingestion, "document_store", store)
    monkeypatch.setattr(offers_router, "document_store", store)
    headers = authenticate(client, candidate)
    content = b"\x89PNG\r\n\x1a\n" + b"png payload"
    created = create_consent(client, headers)
    quote = create_quote(client, headers, created["consent_id"], content, mime_type="image/png")
    response = upload(client, headers, created["consent_id"], quote["quote_id"], "offer.png", content, "image/png")
    assert response.status_code == 202, response.text
    document = db_session.get(OfferDocument, response.json()["document_id"])
    assert store.read_bytes(document.storage_key) == content


def test_upload_binds_quote_to_supplied_consent(client, db_session, candidate, tmp_path, monkeypatch):
    import app.services.ingestion as ingestion

    monkeypatch.setattr(ingestion, "document_store", LocalStore(str(tmp_path)))
    headers = authenticate(client, candidate)
    first = create_consent(client, headers)
    second = create_consent(client, headers)
    content = b"\x89PNG\r\n\x1a\npayload"
    quote = create_quote(client, headers, first["consent_id"], content, mime_type="image/png")
    response = upload(client, headers, second["consent_id"], quote["quote_id"], "offer.png", content, "image/png")
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "CONSENT_REQUIRED"
    assert db_session.query(OfferDocument).count() == 0


def test_quote_and_upload_enforce_pdf_page_limit(client, db_session, candidate, monkeypatch):
    headers = authenticate(client, candidate)
    created = create_consent(client, headers)
    response = client.post(
        "/api/v1/offers/ingest/quote",
        headers=headers,
        json={"mime_type": "application/pdf", "size_bytes": 100, "page_count": settings.upload_pdf_max_pages + 1, "analysis_consent_id": created["consent_id"]},
    )
    assert response.status_code == 413, response.text
    assert response.json()["error"]["code"] == "UPLOAD_TOO_LARGE"

    monkeypatch.setattr(settings, "upload_pdf_max_pages", 1)
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_blank_page(width=200, height=200)
    output = io.BytesIO()
    writer.write(output)
    content = output.getvalue()
    quote = create_quote(client, headers, created["consent_id"], content)
    response = upload(client, headers, created["consent_id"], quote["quote_id"], "two-pages.pdf", content, "application/pdf")
    assert response.status_code == 413, response.text
    assert response.json()["error"]["code"] == "UPLOAD_TOO_LARGE"


def test_download_filename_uses_rfc_5987_and_drops_control_characters(client, db_session, candidate, tmp_path, monkeypatch):
    import app.api.v1.offers as offers_router
    from app.core.security import create_session_token

    store = LocalStore(str(tmp_path))
    monkeypatch.setattr(offers_router, "document_store", store)
    key, _digest = store.write_bytes(b"%PDF-1.4", ".pdf")
    offer = Offer(
        offer_trust_id="OT-2026-900105",
        candidate_user_id=candidate.id,
        company_legal_name_submitted="Acme",
        candidate_full_name_submitted=candidate.full_name,
        job_title="Engineer",
        issue_date="2026-11-29",
        submission_source="STRUCTURED",
    )
    db_session.add(offer)
    db_session.flush()
    document = OfferDocument(
        offer_id=offer.id,
        uploader_user_id=candidate.id,
        storage_key=key,
        original_filename="offer\r\nX résumé.pdf",
        mime_type="application/pdf",
        size_bytes=8,
        sha256="digest",
        page_count=1,
    )
    db_session.add(document)
    db_session.commit()
    token, csrf, _expires = create_session_token(candidate)
    client.cookies.set("ot_session", token)
    client.cookies.set("ot_csrf", csrf)

    response = client.get(f"/api/v1/offers/{offer.id}/documents/{document.id}/download")
    assert response.status_code == 200, response.text
    disposition = response.headers["content-disposition"]
    assert "filename*=UTF-8''offerX%20r%C3%A9sum%C3%A9.pdf" in disposition
    assert "\r" not in disposition and "\n" not in disposition
    assert response.content == b"%PDF-1.4"
