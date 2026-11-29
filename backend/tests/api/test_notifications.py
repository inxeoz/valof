from app.core.security import create_session_token
from app.models import AuditLog, Company, CompanyMembership
from app.models.notifications import Notification
from app.services.notifications import app_link, event_key, notify


def authenticate(client, user):
    token, csrf, _expires = create_session_token(user)
    client.cookies.set("ot_session", token)
    client.cookies.set("ot_csrf", csrf)
    return {"X-CSRF-Token": csrf}


def test_inbox_is_per_user_and_links_stay_in_role_workspace(client, db_session, candidate, hr):
    candidate_row = notify(
        db_session,
        candidate,
        event_key=event_key("OFFER_SUBMITTED", "submission-1"),
        event_type="OFFER_SUBMITTED",
        subject_id="offer-1",
        title="Offer submitted",
        body="Offer OT-1 was submitted for verification.",
        link=app_link(candidate, "offer", "offer-1"),
    )
    notify(
        db_session,
        hr,
        event_key=event_key("OFFER_SUBMITTED", "submission-1"),
        event_type="OFFER_SUBMITTED",
        subject_id="offer-1",
        title="Offer submitted",
        body="Offer OT-1 was submitted for verification.",
        link=app_link(hr, "offer", "offer-1"),
    )
    db_session.commit()
    assert candidate_row is not None

    candidate_headers = authenticate(client, candidate)
    response = client.get("/api/v1/notifications", headers=candidate_headers)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["link"].startswith("/candidate/")
    assert set(items[0]) == {"id", "title", "body", "link", "event_type", "subject_id", "read", "created_at"}

    hr_headers = authenticate(client, hr)
    response = client.get("/api/v1/notifications", headers=hr_headers)
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["link"].startswith("/hr/")


def test_notify_is_idempotent_and_audited(client, db_session, candidate):
    kwargs = dict(
        event_key=event_key("LIFECYCLE_CHANGED", "request-1"),
        event_type="LIFECYCLE_CHANGED",
        subject_id="offer-1",
        title="Offer lifecycle changed",
        body="Offer OT-1 is now ACCEPTED.",
        link=app_link(candidate, "offer", "offer-1"),
    )
    first = notify(db_session, candidate, **kwargs)
    second = notify(db_session, candidate, **kwargs)
    db_session.commit()
    assert first is not None
    assert second is None
    assert db_session.query(Notification).count() == 1
    assert db_session.query(AuditLog).filter_by(action="NOTIFICATION_CREATED").count() == 1


def test_read_state_is_scoped_to_owner(client, db_session, candidate, hr):
    row = notify(
        db_session,
        candidate,
        event_key=event_key("VERIFICATION_OUTCOME", "check-1"),
        event_type="VERIFICATION_OUTCOME",
        subject_id="offer-1",
        title="Verification outcome",
        body="Offer OT-1 verification outcome is VERIFIED.",
        link=app_link(candidate, "offer", "offer-1"),
    )
    db_session.commit()
    headers = authenticate(client, hr)
    response = client.patch(f"/api/v1/notifications/{row.id}/read", headers=headers, json={"read": True})
    assert response.status_code == 404
    headers = authenticate(client, candidate)
    response = client.patch(f"/api/v1/notifications/{row.id}/read", headers=headers, json={"read": True})
    assert response.status_code == 200, response.text
    assert response.json()["read"] is True
    response = client.patch(f"/api/v1/notifications/{row.id}/read", headers=headers, json={"read": False})
    assert response.status_code == 200, response.text
    assert response.json()["read"] is False


def test_verification_request_events_notify_both_sides(client, db_session, candidate, hr):
    from datetime import UTC, datetime, timedelta

    from app.models import Company, CompanyMembership, Offer

    company = Company(legal_name="Acme Technologies Private Limited", cin="U72900MP2020PTC123456", website="acmetech.example", enrollment_status="ENROLLED")
    db_session.add(company)
    db_session.flush()
    db_session.add(CompanyMembership(user_id=hr.id, company_id=company.id, role="COMPANY_ADMIN", is_active=True))
    offer = Offer(
        offer_trust_id="OT-TEST-000002", candidate_user_id=candidate.id, company_id=company.id,
        company_legal_name_submitted=company.legal_name, candidate_full_name_submitted=candidate.full_name,
        job_title="Software Engineer", issue_date="2026-11-29", submission_source="STRUCTURED",
    )
    db_session.add(offer)
    db_session.commit()
    candidate_headers = authenticate(client, candidate)
    expires_at = (datetime.now(UTC) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    consent = client.post(
        f"/api/v1/offers/{offer.id}/consents",
        headers=candidate_headers,
        json={"expires_at": expires_at, "purpose": "COMPANY_CONTACT", "requested_fields": ["job_title", "issue_date"]},
    )
    assert consent.status_code == 201, consent.text
    created = client.post(
        f"/api/v1/offers/{offer.id}/verification-request",
        headers=candidate_headers,
        json={
            "consent_id": consent.json()["id"],
            "company_id": company.id,
            "requested_fields": ["job_title", "issue_date"],
            "purpose": "Confirm the offer details",
        },
    )
    assert created.status_code == 202, created.text
    hr_events = db_session.query(Notification).filter_by(event_type="VERIFICATION_REQUEST_RECEIVED").all()
    assert len(hr_events) == 1
    assert hr_events[0].user_id == hr.id
    assert hr_events[0].link.startswith("/hr/verification-requests/")

    hr_headers = authenticate(client, hr)
    responded = client.post(
        f"/api/v1/verification-requests/{created.json()['id']}/respond",
        headers=hr_headers,
        json={"outcome": "CONFIRMED", "confirmed_fields": ["job_title", "issue_date"]},
    )
    assert responded.status_code == 200, responded.text
    answered = db_session.query(Notification).filter_by(event_type="VERIFICATION_REQUEST_ANSWERED").all()
    assert len(answered) == 1
    assert answered[0].user_id == candidate.id
    assert answered[0].link.startswith("/candidate/")
    outcomes = db_session.query(Notification).filter_by(event_type="VERIFICATION_OUTCOME").all()
    assert {row.user_id for row in outcomes} == {candidate.id, hr.id}


def test_lifecycle_change_creates_one_notification_per_recipient(client, db_session, candidate, hr):
    company = Company(legal_name="Acme Technologies Private Limited", cin="U72900MP2020PTC123456", website="acmetech.example", enrollment_status="ENROLLED")
    db_session.add(company)
    db_session.flush()
    db_session.add(CompanyMembership(user_id=hr.id, company_id=company.id, role="COMPANY_ADMIN", is_active=True))
    from app.models import Offer
    offer = Offer(
        offer_trust_id="OT-TEST-000001", candidate_user_id=candidate.id, company_id=company.id,
        company_legal_name_submitted=company.legal_name, candidate_full_name_submitted=candidate.full_name,
        job_title="Software Engineer", issue_date="2026-11-29", submission_source="STRUCTURED",
    )
    db_session.add(offer)
    db_session.commit()
    headers = authenticate(client, candidate)
    response = client.post(
        f"/api/v1/offers/{offer.id}/lifecycle",
        headers=headers,
        json={"lifecycle_status": "ACCEPTED"},
    )
    assert response.status_code == 200, response.text
    rows = db_session.query(Notification).filter_by(event_type="LIFECYCLE_CHANGED").all()
    assert len(rows) == 2
    assert {row.user_id for row in rows} == {candidate.id, hr.id}
    assert all(row.link.startswith("/candidate/") if row.user_id == candidate.id else row.link.startswith("/hr/") for row in rows)
    assert all("120000000" not in row.body for row in rows)
