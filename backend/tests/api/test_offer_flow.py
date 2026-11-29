from app.core.security import create_session_token
from app.models import Company, CompanyMembership


def authenticate(client, user):
    token, csrf, _expires = create_session_token(user)
    client.cookies.set("ot_session", token)
    client.cookies.set("ot_csrf", csrf)
    return {"X-CSRF-Token": csrf}


def test_issued_offer_matches_candidate_submission(client, db_session, candidate, hr):
    company = Company(legal_name="Acme Technologies Private Limited", cin="U72900MP2020PTC123456", website="acmetech.example", enrollment_status="ENROLLED")
    db_session.add(company)
    db_session.flush()
    db_session.add(CompanyMembership(user_id=hr.id, company_id=company.id, role="COMPANY_ADMIN", is_active=True))
    db_session.commit()

    hr_headers = authenticate(client, hr)
    issued = client.post(
        f"/api/v1/companies/{company.id}/offers",
        headers=hr_headers,
        json={
            "candidate_email": candidate.email,
            "job_title": "Software Engineer",
            "department": "Engineering",
            "currency": "INR",
            "ctc_paise": 120000000,
            "fixed_paise": 100000000,
            "variable_paise": 20000000,
            "issue_date": "2026-11-29",
            "acceptance_deadline": "2026-12-10",
            "joining_date": "2026-12-15",
            "issuer_name": hr.full_name,
        },
    )
    assert issued.status_code == 201, issued.text

    candidate_headers = authenticate(client, candidate)
    submitted = client.post(
        "/api/v1/offers/structured",
        headers=candidate_headers,
        json={
            "company_legal_name": company.legal_name,
            "company_id": company.id,
            "cin": company.cin,
            "website": company.website,
            "candidate_full_name": candidate.full_name,
            "job_title": "Software Engineer",
            "department": "Engineering",
            "currency": "INR",
            "ctc_paise": "1200000.00",
            "fixed_paise": 100000000,
            "variable_paise": 20000000,
            "issue_date": "2026-11-29",
            "acceptance_deadline": "2026-12-10",
            "joining_date": "2026-12-15",
        },
    )
    assert submitted.status_code == 202, submitted.text
    from app.models import Offer, ReviewFlag

    db_session.expire_all()
    issued_offer = db_session.get(Offer, issued.json()["offer_id"])
    assert submitted.json()["offer_id"] != issued.json()["offer_id"]
    assert issued_offer.authenticity_status == "VERIFIED"
    assert issued_offer.company_legal_name_submitted == company.legal_name
    duplicate = db_session.query(ReviewFlag).filter_by(offer_id=submitted.json()["offer_id"], reason_code="DUPLICATE_OFFER").one()
    assert issued_offer.offer_trust_id in duplicate.detail
    assert submitted.json()["authenticity_status"] != "VERIFIED"

    detail = client.get(f"/api/v1/offers/{submitted.json()['offer_id']}")
    assert detail.status_code == 200
    assert detail.json()["fields"]["ctc_paise"] == 120000000


def test_structured_submission_accepts_consent_display_id(client, db_session, candidate):
    from datetime import timedelta

    from app.core.security import iso, utcnow
    from app.models import Consent, Offer, OfferDocument
    from app.services.ingestion import validate_consent

    seed = Offer(
        offer_trust_id="OT-2026-900020",
        candidate_user_id=candidate.id,
        company_legal_name_submitted="Other Company",
        candidate_full_name_submitted=candidate.full_name,
        job_title="Seed Engineer",
        currency="INR",
        issue_date="2026-11-29",
        submission_source="STRUCTURED",
    )
    db_session.add(seed)
    db_session.flush()
    consent = Consent(
        consent_display_id="CR-2026-900020",
        offer_id=seed.id,
        candidate_user_id=candidate.id,
        requester_user_id=candidate.id,
        purpose="DOCUMENT_ANALYSIS",
        requested_fields_json="[]",
        approved_fields_json="[]",
        state="APPROVED",
        expires_at=iso(utcnow() + timedelta(hours=1)),
    )
    document = OfferDocument(
        uploader_user_id=candidate.id,
        storage_key="consent-display-document",
        original_filename="offer.pdf",
        mime_type="application/pdf",
        size_bytes=4,
        sha256="digest",
        page_count=1,
        ingestion_state="COMPLETED",
    )
    db_session.add_all([consent, document])
    db_session.commit()
    assert validate_consent(db_session, candidate, consent.consent_display_id).id == consent.id

    headers = authenticate(client, candidate)
    response = client.post(
        "/api/v1/offers/structured",
        headers=headers,
        json={
            "company_legal_name": "Acme Technologies",
            "candidate_full_name": candidate.full_name,
            "job_title": "Engineer",
            "issue_date": "2026-11-29",
            "currency": "INR",
            "document_id": document.id,
            "analysis_consent_id": consent.consent_display_id,
        },
    )
    assert response.status_code == 202, response.text
    db_session.expire_all()
    assert db_session.get(OfferDocument, document.id).offer_id == response.json()["offer_id"]
