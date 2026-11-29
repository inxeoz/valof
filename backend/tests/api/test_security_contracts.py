import json
import time
from collections import deque
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.core.errors import DomainError
from app.core.security import create_session_token, iso, parse_iso, utcnow
from app.models import (
    AuditLog,
    Company,
    CompanyMembership,
    CompensationSharingGrant,
    Consent,
    FraudCase,
    FraudReport,
    Offer,
    ReviewFlag,
    User,
    VerificationCheck,
    VerificationEvidence,
    VerificationRequest,
)
from app.schemas import (
    AdminUserCreate,
    AppealCreate,
    FraudDecision,
    FraudReportCreate,
    MemberCreate,
    RegisterRequest,
    VerificationRequestCreate,
)
from app.services import domain
from app.services.review import fraud_decision, submit_appeal, submit_fraud_report
from app.services.verification import (
    create_candidate_contact_consent,
    create_verification_request,
)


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


def make_offer(db, owner=None, trust_id="OT-2026-900001"):
    owner = owner or User(email="owner@example.com", supabase_auth_user_id="owner", full_name="Owner", role="CANDIDATE")
    db.add(owner)
    db.flush()
    offer = Offer(offer_trust_id=trust_id, candidate_user_id=owner.id, company_legal_name_submitted="Acme", candidate_full_name_submitted=owner.full_name, job_title="Engineer", currency="INR", issue_date="2026-11-29", submission_source="STRUCTURED")
    db.add(offer)
    db.flush()
    return offer, owner


def test_structured_submission_requires_csrf(client, candidate):
    authenticate(client, candidate)
    response = client.post(
        "/api/v1/offers/structured",
        json={
            "company_legal_name": "Acme",
            "candidate_full_name": candidate.full_name,
            "job_title": "Engineer",
            "issue_date": "2026-11-29",
            "currency": "INR",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_FAILED"


def test_cookie_max_age_uses_configured_ttl(client, candidate, monkeypatch):
    from app.api.v1 import auth as auth_router
    from app.core.config import settings

    csrf_response = client.get("/api/v1/auth/csrf")
    csrf = csrf_response.json()["csrf_token"]
    csrf_cookie = next(cookie for cookie in csrf_response.headers.get_list("set-cookie") if cookie.startswith("ot_csrf="))
    assert f"Max-Age={settings.csrf_ttl_minutes * 60}" in csrf_cookie

    candidate.email_verified_at = iso()
    monkeypatch.setattr(auth_router, "register_candidate", lambda *_args: candidate)
    response = client.post(
        "/api/v1/auth/register/candidate",
        headers={"X-CSRF-Token": csrf},
        json={"email": candidate.email, "password": "StrongPass123", "full_name": candidate.full_name},
    )
    assert response.status_code == 201
    session_cookie = next(cookie for cookie in response.headers.get_list("set-cookie") if cookie.startswith("ot_session="))
    assert f"Max-Age={settings.session_ttl_minutes * 60}" in session_cookie


def test_password_policy_requires_twelve_characters_with_letter_and_digit():
    with pytest.raises(ValidationError):
        RegisterRequest(email="new@example.com", password="short123", full_name="New")
    with pytest.raises(ValidationError):
        AdminUserCreate(email="new@example.com", password="lettersonly", full_name="New", role="HR")
    assert RegisterRequest(email="new@example.com", password="StrongPass123", full_name="New").password == "StrongPass123"


def test_login_throttle_returns_429_after_five_failures(client, candidate, monkeypatch):
    from app.core.errors import DomainError
    from app.integrations.supabase_auth import supabase_auth

    domain._login_failures.clear()
    try:
        monkeypatch.setattr(supabase_auth, "login", lambda *_args: (_ for _ in ()).throw(DomainError(401, "AUTH_INVALID_CREDENTIALS", "bad credentials")))
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        payload = {"email": candidate.email, "password": "wrong-password"}
        for _ in range(5):
            response = client.post("/api/v1/auth/login", headers=headers, json=payload)
            assert response.status_code == 401
        response = client.post("/api/v1/auth/login", headers=headers, json=payload)
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "RATE_LIMITED"
    finally:
        domain._login_failures.clear()


def test_rate_limiter_returns_standard_json_error(client, monkeypatch):
    from app.api import deps

    def reject(_key):
        raise DomainError(429, "RATE_LIMITED", "Too many requests. Try again later.")

    monkeypatch.setattr(deps.rate_limiter, "check", reject)
    response = client.get("/healthz")
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"


def test_review_and_fraud_decisions_require_reason(client, db_session, candidate):
    offer, _owner = make_offer(db_session, candidate)
    reviewer = User(email="reviewer@example.com", supabase_auth_user_id="reviewer", full_name="Reviewer", role="REVIEWER")
    admin = User(email="admin@example.com", supabase_auth_user_id="admin", full_name="Admin", role="ADMIN")
    flag = ReviewFlag(offer_id=offer.id, reason_code="ISSUANCE_FIELD_MISMATCH", detail="Mismatch", state="OPEN")
    db_session.add_all([reviewer, admin, flag])
    db_session.flush()
    report = FraudReport(report_display_id="FR-2026-900001", reporter_user_id=admin.id, subject_type="OFFER", subject_id=offer.id, allegation="Offer terms do not match the issuer.", evidence_json="[]", state="UNDER_REVIEW")
    db_session.add(report)
    db_session.flush()
    case = FraudCase(case_display_id="FC-2026-900001", report_id=report.id, subject_type="OFFER", subject_id=offer.id, assigned_reviewer_user_id=reviewer.id, state="UNDER_REVIEW", evidence_json="[]")
    db_session.add(case)
    db_session.commit()

    response = client.post(f"/api/v1/reviews/{flag.id}/decision", headers=authenticate(client, reviewer), json={"decision": "REJECT_OFFER", "reason": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REVIEW_REASON_REQUIRED"

    response = client.post(f"/api/v1/fraud-cases/{case.id}/decision", headers=authenticate(client, admin), json={"decision": "SUBSTANTIATED", "reason": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REVIEW_REASON_REQUIRED"


def test_fraud_finding_requires_evidence_and_appeal_window(db_session, candidate):
    offer, _owner = make_offer(db_session, candidate)
    reviewer = User(email="reviewer2@example.com", supabase_auth_user_id="reviewer2", full_name="Reviewer", role="REVIEWER")
    db_session.add(reviewer)
    db_session.flush()
    report = FraudReport(report_display_id="FR-2026-900002", reporter_user_id=reviewer.id, subject_type="OFFER", subject_id=offer.id, allegation="Offer terms do not match the issuer.", evidence_json="[]", state="SUBSTANTIATED")
    db_session.add(report)
    db_session.flush()
    case = FraudCase(case_display_id="FC-2026-900002", report_id=report.id, subject_type="OFFER", subject_id=offer.id, assigned_reviewer_user_id=reviewer.id, state="UNDER_REVIEW", evidence_json="[]")
    db_session.add(case)
    db_session.commit()

    with pytest.raises(DomainError) as raised:
        fraud_decision(db_session, reviewer, case, FraudDecision(decision="SUBSTANTIATED", reason="Authenticated issuer denied the offer."))
    assert raised.value.code == "STATE_CONFLICT"

    case.state = "SUBSTANTIATED"
    case.decided_at = iso(utcnow() - timedelta(days=31))
    case.notified_at = None
    db_session.commit()
    with pytest.raises(DomainError) as raised:
        submit_appeal(db_session, candidate, case, AppealCreate(grounds="Theissuer supplied a matching issuance record for review.", evidence_ids=[]))
    assert raised.value.code == "STATE_CONFLICT"
    assert db_session.query(__import__("app.models", fromlist=["AuditLog"]).AuditLog).filter_by(action="APPEAL_REJECTED").count() == 1


def test_one_active_company_membership_and_evidence_scope(db_session, candidate, hr):
    first = Company(legal_name="First Company", cin="U11111MP2020PTC111111", enrollment_status="ENROLLED")
    second = Company(legal_name="Second Company", cin="U22222MP2020PTC222222", enrollment_status="ENROLLED")
    admin = User(email="admin2@example.com", supabase_auth_user_id="admin2", full_name="Admin", role="ADMIN")
    db_session.add_all([first, second, admin])
    db_session.flush()
    db_session.add(CompanyMembership(user_id=hr.id, company_id=first.id, role="ISSUER", is_active=True))
    db_session.commit()

    from app.services.domain import add_member

    with pytest.raises(DomainError) as raised:
        add_member(db_session, admin, second.id, MemberCreate(email=hr.email, role="ISSUER"))
    assert raised.value.code == "STATE_CONFLICT"

    other, other_owner = make_offer(db_session, None, "OT-2026-900099")
    db_session.add(VerificationEvidence(offer_id=other.id, source_type="GOVAPI", source_ref="cin:X", field_name="CIN_MATCH", summary="Snapshot", limitation="Limited."))
    db_session.commit()
    evidence = db_session.query(VerificationEvidence).one()
    with pytest.raises(DomainError):
        submit_fraud_report(db_session, candidate, FraudReportCreate(subject_type="OFFER", subject_id=other.id, allegation="This offer was not issued by the company.", evidence_ids=[evidence.id]))


def test_invalid_hr_email_returns_standard_validation_error(client, candidate):
    response = client.post(
        "/api/v1/offers/structured",
        headers=authenticate(client, candidate),
        json={
            "company_legal_name": "Acme",
            "candidate_full_name": candidate.full_name,
            "job_title": "Engineer",
            "issue_date": "2026-11-29",
            "currency": "INR",
            "hr_email": "",
        },
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert body["error"]["details"]["errors"]
    assert all(isinstance(item, dict) for item in body["error"]["details"]["errors"])


def test_company_contact_consent_is_bound_to_its_offer(client, db_session, candidate):
    offer_a, _ = make_offer(db_session, candidate, "OT-2026-900101")
    offer_b, _ = make_offer(db_session, candidate, "OT-2026-900102")
    fields = ["company_legal_name", "candidate_full_name", "job_title", "issue_date"]
    created = create_candidate_contact_consent(db_session, candidate, offer_a, fields, datetime.now(UTC) + timedelta(hours=1))
    payload = VerificationRequestCreate(consent_id=created["consent_id"], requested_fields=fields, purpose="Confirm the offer", recipient_email="hr@example.com")

    with pytest.raises(DomainError) as raised:
        create_verification_request(db_session, candidate, offer_b, payload)

    assert raised.value.code == "CONSENT_REQUIRED"
    assert db_session.query(VerificationRequest).count() == 0

    response = client.post(
        f"/api/v1/offers/{offer_b.id}/verification-request",
        headers=authenticate(client, candidate),
        json=payload.model_dump(),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CONSENT_REQUIRED"
    assert db_session.query(VerificationRequest).count() == 0


def make_compensation_grant(db, candidate, hr, offer_id="OT-2026-900103"):
    company = Company(legal_name="Acme", cin="U72900MP2020PTC123456", enrollment_status="ENROLLED")
    db.add(company)
    db.flush()
    db.add(CompanyMembership(user_id=hr.id, company_id=company.id, role="ISSUER", is_active=True))
    offer = Offer(
        offer_trust_id=offer_id,
        candidate_user_id=candidate.id,
        company_id=company.id,
        company_legal_name_submitted="Acme",
        candidate_full_name_submitted=candidate.full_name,
        job_title="Engineer",
        currency="INR",
        ctc_paise=120000000,
        fixed_paise=100000000,
        issue_date="2026-11-29",
        submission_source="STRUCTURED",
    )
    db.add(offer)
    db.flush()
    fields = ["ctc_paise", "fixed_paise"]
    consent = Consent(
        consent_display_id="CR-2026-900103",
        offer_id=offer.id,
        candidate_user_id=candidate.id,
        requester_user_id=hr.id,
        purpose="COMPENSATION_SHARING",
        requested_fields_json=json.dumps(fields),
        approved_fields_json=json.dumps(fields),
        state="APPROVED",
        expires_at=iso(utcnow() + timedelta(days=30)),
    )
    db.add(consent)
    db.flush()
    grant = CompensationSharingGrant(
        consent_id=consent.id,
        offer_id=offer.id,
        grantor_user_id=candidate.id,
        grantee_user_id=hr.id,
        company_id=company.id,
        fields_json=json.dumps(fields),
        purpose="COMPENSATION_SHARING",
        issued_at=iso(utcnow() - timedelta(days=1)),
        expires_at=iso(utcnow() + timedelta(days=30)),
    )
    db.add(grant)
    db.commit()
    return offer, consent, grant


def test_detail_and_passport_each_audit_granted_compensation_once(client, db_session, candidate, hr):
    from app.core.config import settings

    offer, consent, grant = make_compensation_grant(db_session, candidate, hr)
    headers = authenticate(client, hr)

    detail = client.get(f"/api/v1/offers/{offer.id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["compensation_visible"] is True
    assert db_session.query(AuditLog).filter_by(action="COMPENSATION_DISCLOSED").count() == 1

    passport = client.get(f"/api/v1/offers/{offer.id}/verification", headers=headers)
    assert passport.status_code == 200, passport.text
    assert passport.json()["compensation_visible"] is True
    rows = db_session.query(AuditLog).filter_by(action="COMPENSATION_DISCLOSED").all()
    assert len(rows) == 2
    assert {row.subject_id for row in rows} == {offer.id}
    assert {row.offer_id for row in rows} == {offer.id}
    for row in rows:
        metadata = json.loads(row.metadata_json)
        assert metadata["fields"] == ["ctc_paise", "fixed_paise"]
        assert metadata["grant_id"] == grant.id
        assert metadata["consent_id"] == consent.id

    maximum = iso(parse_iso(grant.issued_at) + timedelta(days=settings.compensation_grant_ttl_days))
    assert grant.expires_at == maximum
    assert detail.json()["compensation_basis"]["expires_at"] == maximum


def test_logout_clears_cookies_on_returned_response(client, candidate):
    headers = authenticate(client, candidate)
    response = client.post("/api/v1/auth/logout", headers=headers)
    assert response.status_code == 204
    cookies = response.headers.get_list("set-cookie")
    assert any(cookie.startswith("ot_session=") for cookie in cookies)
    assert any(cookie.startswith("ot_csrf=") for cookie in cookies)
    assert all("Max-Age=0" in cookie for cookie in cookies)


def test_evidence_result_comes_from_linked_check(client, db_session, candidate):
    offer, _ = make_offer(db_session, candidate, "OT-2026-900104")
    check = VerificationCheck(offer_id=offer.id, check_code="GOVAPI", result="PASSED", explanation="Snapshot checked.")
    db_session.add(check)
    db_session.flush()
    db_session.add(
        VerificationEvidence(offer_id=offer.id, check_id=check.id, source_type="GOVAPI", source_ref="cin:X", field_name="CIN_MATCH", summary="Snapshot", limitation="Dated snapshot.")
    )
    db_session.add(
        VerificationEvidence(offer_id=offer.id, source_type="DNS", source_ref="domain:example", field_name="DNS_MATCH", summary="DNS record", limitation="Supporting only.")
    )
    db_session.commit()

    response = client.get(f"/api/v1/offers/{offer.id}/evidence", headers=authenticate(client, candidate))
    assert response.status_code == 200, response.text
    results = {item["field"]: item["result"] for item in response.json()["items"]}
    assert results == {"CIN_MATCH": "PASSED", "DNS_MATCH": "NOT_CHECKED"}


def test_rate_limiter_prunes_empty_buckets(monkeypatch):
    from app.api import deps

    now = time.monotonic()
    monkeypatch.setattr(deps.time, "monotonic", lambda: now)
    limiter = deps.RateLimiter()
    stale = deque([now - 120])
    limiter.requests["peer"] = stale
    limiter.check("peer")
    assert limiter.requests["peer"] is not stale
    assert len(limiter.requests["peer"]) == 1
