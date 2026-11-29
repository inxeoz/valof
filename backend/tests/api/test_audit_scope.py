import pytest

from app.core.audit import audit, dump
from app.core.security import create_session_token, iso
from app.models import Company, CompanyMembership, IssuanceRecord, Offer, User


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


def make_hr_with_company(db, email, legal_name):
    user = User(
        email=email,
        supabase_auth_user_id=f"supabase-{email}",
        full_name=email.split("@")[0].title(),
        role="HR",
        email_verified_at=iso(),
    )
    company = Company(legal_name=legal_name)
    db.add_all([user, company])
    db.flush()
    db.add(
        CompanyMembership(
            user_id=user.id,
            company_id=company.id,
            role="COMPANY_ADMIN",
            approved_by_user_id=user.id,
        )
    )
    db.commit()
    db.expire_all()
    return db.get(User, user.id), db.get(Company, company.id)


def test_hr_me_audit_logs_only_return_own_company_rows(client, db_session):
    hr_a, company_a = make_hr_with_company(db_session, "hr-audit-a@example.com", "Audit Company A")
    hr_b, company_b = make_hr_with_company(db_session, "hr-audit-b@example.com", "Audit Company B")

    audit(
        db_session,
        actor=hr_a,
        actor_type="HR",
        action="ISSUANCE_VERSION_CREATED",
        subject_type="OFFER",
        subject_id="offer-a",
        offer_id=None,
        metadata={"marker": "own-company"},
        request_id="req-a",
    )
    audit(
        db_session,
        actor=hr_b,
        actor_type="HR",
        action="ISSUANCE_VERSION_CREATED",
        subject_type="OFFER",
        subject_id="offer-b",
        offer_id=None,
        metadata={"before": {"ctc_paise": 9000000}, "after": {"ctc_paise": 9900000}},
        request_id="req-b",
    )
    db_session.commit()

    authenticate(client, hr_a)
    response = client.get("/api/v1/auth/me/audit-logs")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert [row["metadata"].get("marker") for row in payload["items"]] == ["own-company"]
    assert "9900000" not in response.text

    client.cookies.clear()
    authenticate(client, hr_b)
    scoped = client.get(f"/api/v1/companies/{company_b.id}/audit-logs")
    assert scoped.status_code == 200
    assert scoped.json()["total"] == 1
    assert scoped.json()["items"][0]["metadata"]["after"]["ctc_paise"] == 9900000
    assert company_a.id != company_b.id


def test_issuance_version_rejects_issuer_name_field(client, db_session):
    hr, company = make_hr_with_company(db_session, "hr-issuer-audit@example.com", "Issuer Audit Company")
    candidate = User(
        email="candidate-issuer-audit@example.com",
        supabase_auth_user_id="supabase-candidate-issuer-audit",
        full_name="Audit Candidate",
        role="CANDIDATE",
        email_verified_at=iso(),
    )
    db_session.add(candidate)
    db_session.flush()
    offer = Offer(
        offer_trust_id="OT-2026-AUDIT001",
        candidate_user_id=candidate.id,
        company_id=company.id,
        company_legal_name_submitted=company.legal_name,
        candidate_full_name_submitted=candidate.full_name,
        job_title="Engineer",
        currency="INR",
        issue_date="2026-11-29",
        submission_source="STRUCTURED",
    )
    db_session.add(offer)
    db_session.flush()
    db_session.add(
        IssuanceRecord(
            offer_id=offer.id,
            company_id=company.id,
            issuer_user_id=hr.id,
            version_no=1,
            fields_json=dump({"job_title": "Engineer"}),
        )
    )
    db_session.commit()

    headers = authenticate(client, hr)
    response = client.post(
        f"/api/v1/companies/{company.id}/offers/{offer.id}/versions",
        headers=headers,
        json={"fields": {"issuer_name": "Someone Else"}, "reason": "unauthorised change"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    assert db_session.get(Offer, offer.id).issuer_name is None
    assert db_session.query(IssuanceRecord).filter_by(offer_id=offer.id).count() == 1


def test_hr_without_company_only_sees_own_actor_rows(client, db_session):
    hr = User(
        email="hr-no-company-audit@example.com",
        supabase_auth_user_id="supabase-hr-no-company-audit",
        full_name="No Company HR",
        role="HR",
        email_verified_at=iso(),
    )
    other = User(
        email="other-audit@example.com",
        supabase_auth_user_id="supabase-other-audit",
        full_name="Other User",
        role="ADMIN",
        email_verified_at=iso(),
    )
    db_session.add_all([hr, other])
    db_session.flush()
    audit(
        db_session,
        actor=other,
        actor_type="ADMIN",
        action="ISSUANCE_VERSION_CREATED",
        subject_type="OFFER",
        subject_id="offer-other",
        metadata={"marker": "not-mine"},
    )
    audit(
        db_session,
        actor=hr,
        actor_type="HR",
        action="PROFILE_UPDATED",
        subject_type="USER",
        subject_id=hr.id,
        metadata={"marker": "mine"},
    )
    db_session.commit()

    authenticate(client, hr)
    response = client.get("/api/v1/auth/me/audit-logs")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert [row["metadata"].get("marker") for row in payload["items"]] == ["mine"]
    assert "not-mine" not in response.text
