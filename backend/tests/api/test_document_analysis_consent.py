from datetime import UTC, datetime, timedelta

from app.core.security import create_session_token
from app.models import AuditLog, Consent
from app.services.ingestion import validate_consent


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
