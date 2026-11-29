from datetime import date

import pytest

from app.models import Company, IssuanceRecord, Offer, User
from app.rules.decision import decide, offer_payload, values_match


def make_offer(db):
    candidate = User(email="c@example.com", supabase_auth_user_id="c", full_name="Asha", role="CANDIDATE")
    company = Company(legal_name="Acme", cin="U72900MP2020PTC123456", enrollment_status="ENROLLED")
    db.add_all([candidate, company])
    db.flush()
    offer = Offer(offer_trust_id="OT-2026-000001", candidate_user_id=candidate.id, company_id=company.id, company_legal_name_submitted="Acme", candidate_full_name_submitted="Asha", job_title="Engineer", currency="INR", ctc_paise=120000000, fixed_paise=100000000, variable_paise=20000000, issue_date="2026-11-29", submission_source="STRUCTURED")
    db.add(offer)
    db.flush()
    return offer, company, candidate


def test_matching_issuance_verifies(db_session):
    offer, company, candidate = make_offer(db_session)
    fields = offer_payload(offer)
    db_session.add(IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=candidate.id, version_no=1, fields_json=__import__("json").dumps(fields)))
    status, reason, _ = decide(db_session, offer)
    assert status == "VERIFIED"
    assert reason == "ISSUANCE_RECORD_MATCH"


def test_mismatched_issuance_is_partially_verified_and_flags(db_session):
    offer, company, candidate = make_offer(db_session)
    fields = offer_payload(offer)
    fields["ctc_paise"] = 125000000
    db_session.add(IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=candidate.id, version_no=1, fields_json=__import__("json").dumps(fields)))
    status, reason, _ = decide(db_session, offer)
    assert status == "PARTIALLY_VERIFIED"
    assert reason == "ISSUANCE_PARTIAL_MATCH"
    assert db_session.query(__import__("app.models", fromlist=["ReviewFlag"]).ReviewFlag).filter_by(reason_code="ISSUANCE_FIELD_MISMATCH").count() == 1


def test_money_and_matching_normalization():
    from app.schemas import StructuredOfferRequest
    payload = StructuredOfferRequest(company_legal_name="Acme", candidate_full_name="Asha", job_title="Engineer", issue_date=date(2026, 11, 29), ctc_paise="1200000.00")
    assert payload.ctc_paise == 120000000
    assert values_match("U72900 MP2020 PTC123456", "u72900mp2020ptc123456", "cin")
    assert values_match("Acme Technologies Pvt. Ltd.", "acme technologies pvt ltd", "company_legal_name")
    with pytest.raises(ValueError):
        StructuredOfferRequest(company_legal_name="Acme", candidate_full_name="Asha", job_title="Engineer", issue_date=date(2026, 11, 29), ctc_paise="1.234")


def test_denial_flag_does_not_override_matching_issuance(db_session):
    from app.models import ReviewFlag

    offer, company, candidate = make_offer(db_session)
    db_session.add(IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=candidate.id, version_no=1, fields_json=__import__("json").dumps(offer_payload(offer))))
    db_session.add(ReviewFlag(offer_id=offer.id, reason_code="AUTHENTICATED_DENIAL", detail="Old denial", state="OPEN"))
    db_session.commit()
    status, reason, _ = decide(db_session, offer)
    assert (status, reason) == ("VERIFIED", "ISSUANCE_RECORD_MATCH")


def _request(db_session, offer, user, state, requested, confirmed, expires_at):
    from app.core.audit import dump
    from app.models import VerificationRequest

    row = VerificationRequest(
        request_display_id=f"VR-{state}-{offer.id[:8]}",
        offer_id=offer.id,
        created_by_user_id=user.id,
        recipient_email="hr@example.com",
        channel_source="CANDIDATE_PROVIDED",
        requested_fields_json=dump(requested),
        purpose="Confirmation",
        state=state,
        confirmed_fields_json=dump(confirmed) if confirmed else None,
        expires_at=expires_at,
    )
    db_session.add(row)
    db_session.flush()
    return row


def test_partial_issuance_with_outstanding_request_stays_pending(db_session):
    from datetime import timedelta

    from app.core.security import iso, utcnow

    offer, company, candidate = make_offer(db_session)
    fields = offer_payload(offer)
    fields["ctc_paise"] = 125000000
    db_session.add(IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=candidate.id, version_no=1, fields_json=__import__("json").dumps(fields)))
    _request(db_session, offer, candidate, "AWAITING_RESPONSE", ["job_title"], [], iso(utcnow() + timedelta(hours=1)))
    db_session.commit()
    assert decide(db_session, offer)[0] == "PENDING_VERIFICATION"


def test_expired_unable_to_verify_is_unverifiable(db_session):
    from datetime import timedelta

    from app.core.security import iso, utcnow

    offer, _company, candidate = make_offer(db_session)
    _request(db_session, offer, candidate, "UNABLE_TO_VERIFY", ["job_title"], [], iso(utcnow() - timedelta(seconds=1)))
    db_session.commit()
    status, reason, explanation = decide(db_session, offer)
    assert (status, reason) == ("UNVERIFIABLE", "CONFIRMATION_TIMEOUT")
    assert "Non-response is not a denial" in explanation


def test_later_awaiting_request_does_not_downgrade_confirmation(db_session):
    from datetime import timedelta

    from app.core.security import iso, utcnow
    from app.rules.decision import AUTHORITY_CRITICAL_FIELDS

    offer, _company, candidate = make_offer(db_session)
    critical = [field for field in AUTHORITY_CRITICAL_FIELDS if field != "candidate_email"]
    _request(db_session, offer, candidate, "CONFIRMED", critical, critical, iso(utcnow() + timedelta(hours=1)))
    _request(db_session, offer, candidate, "AWAITING_RESPONSE", ["job_title"], [], iso(utcnow() + timedelta(hours=1)))
    db_session.commit()
    assert decide(db_session, offer)[0] == "VERIFIED"


def test_confirmation_needs_authority_critical_fields(db_session):
    from datetime import timedelta

    from app.core.security import iso, utcnow

    offer, _company, candidate = make_offer(db_session)
    _request(db_session, offer, candidate, "CONFIRMED", ["job_title"], ["job_title"], iso(utcnow() + timedelta(hours=1)))
    db_session.commit()
    assert decide(db_session, offer)[:2] == ("PARTIALLY_VERIFIED", "COMPANY_CONFIRMATION_PARTIAL")


def test_reviewer_rejection_survives_later_decides(db_session):
    from app.core.audit import audit
    from app.models import AuditLog, IssuanceRecord, ReviewFlag

    offer, company, candidate = make_offer(db_session)
    fields_json = __import__("json").dumps(offer_payload(offer))
    db_session.add(IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=candidate.id, version_no=1, fields_json=fields_json))
    flag = ReviewFlag(offer_id=offer.id, reason_code="AUTHENTICATED_DENIAL", detail="Denied CTC", state="OPEN")
    db_session.add(flag)
    db_session.flush()
    audit(db_session, actor_type="REVIEWER", action="REVIEW_DECISION_RECORDED", subject_type="REVIEW_FLAG", subject_id=flag.id, offer_id=offer.id, metadata={"decision": "REJECT_OFFER", "review_flag_id": flag.id}, reason="Authenticated issuer denied the CTC.")
    db_session.commit()
    assert decide(db_session, offer)[0] == "REJECTED"
    assert offer.authenticity_status == "REJECTED"
    assert db_session.query(AuditLog).filter_by(action="AUTHENTICITY_CHANGED").count() == 1
    db_session.add(IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=candidate.id, version_no=2, fields_json=fields_json))
    db_session.commit()
    assert decide(db_session, offer)[0] == "REJECTED"


def test_no_authority_keeps_current_status(db_session):
    offer, _company, _candidate = make_offer(db_session)
    offer.authenticity_status = "UNVERIFIABLE"
    db_session.commit()
    status, reason, _ = decide(db_session, offer)
    assert (status, reason) == ("UNVERIFIABLE", "NO_AUTHORITY_EVIDENCE")
