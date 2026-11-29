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


def _issuer_with_membership(db_session, company):
    from app.models import CompanyMembership

    issuer = User(email="issuer@example.com", supabase_auth_user_id="issuer", full_name="Issuer", role="HR")
    db_session.add(issuer)
    db_session.flush()
    db_session.add(CompanyMembership(user_id=issuer.id, company_id=company.id, role="ISSUER", is_active=True))
    db_session.flush()
    return issuer


def test_issuance_revision_translates_aliases_validates_and_audits_diff(db_session):
    import json

    from app.core.audit import load
    from app.models import AuditLog, IssuanceRecord, Offer
    from app.schemas import IssuanceVersionRequest
    from app.services.domain import issuance_version

    offer, company, _candidate = make_offer(db_session)
    issuer = _issuer_with_membership(db_session, company)
    db_session.add(IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=issuer.id, version_no=1, fields_json=json.dumps(offer_payload(offer))))
    db_session.commit()
    revision = issuance_version(db_session, issuer, company.id, offer.id, IssuanceVersionRequest(
        fields={
            "company_legal_name": "Acme Technologies LLP",
            "candidate_full_name": "Asha R",
            "ctc_paise": "1300000.00",
            "acceptance_deadline": "2026-12-20",
            "work_mode": "HYBRID",
        },
        reason="Corrected issued terms",
    ))
    db_session.expire_all()
    updated = db_session.get(Offer, offer.id)
    assert updated.company_legal_name_submitted == "Acme Technologies LLP"
    assert updated.candidate_full_name_submitted == "Asha R"
    assert updated.ctc_paise == 130000000
    assert updated.work_mode == "HYBRID"
    official = json.loads(db_session.get(IssuanceRecord, revision.id).fields_json)
    assert official["company_legal_name"] == "Acme Technologies LLP"
    assert official["candidate_full_name"] == "Asha R"
    assert updated.authenticity_status == "VERIFIED"
    row = db_session.query(AuditLog).filter_by(action="ISSUANCE_VERSION_CREATED").one()
    diff = load(row.metadata_json)
    assert diff["before"]["company_legal_name_submitted"] == "Acme"
    assert diff["after"]["company_legal_name_submitted"] == "Acme Technologies LLP"
    assert "ctc_paise" in diff["changed_fields"]


def test_issuance_revision_rejects_company_id_and_invalid_values(db_session):
    import json

    from app.core.errors import DomainError
    from app.models import IssuanceRecord, Offer
    from app.schemas import IssuanceVersionRequest
    from app.services.domain import issuance_version

    offer, company, _candidate = make_offer(db_session)
    issuer = _issuer_with_membership(db_session, company)
    db_session.add(IssuanceRecord(offer_id=offer.id, company_id=company.id, issuer_user_id=issuer.id, version_no=1, fields_json=json.dumps(offer_payload(offer))))
    db_session.commit()
    for fields in (
        {"company_id": "another-company"},
        {"authenticity_status": "VERIFIED"},
        {"ctc_paise": "1.234"},
        {"issue_date": "29-11-2026"},
        {"work_mode": "ONSITE"},
    ):
        with pytest.raises(DomainError) as raised:
            issuance_version(db_session, issuer, company.id, offer.id, IssuanceVersionRequest(fields=fields, reason="Invalid revision"))
        assert raised.value.status == 400
        assert raised.value.code == "VALIDATION_FAILED"
    db_session.expire_all()
    assert db_session.get(Offer, offer.id).company_id == company.id


def test_add_check_refreshes_existing_evidence_and_keeps_provenance(db_session):
    import json

    from app.models import VerificationEvidence
    from app.rules.decision import add_check

    offer, _company, _candidate = make_offer(db_session)
    check = add_check(db_session, offer, "COMPANY_CONFIRMATION", "PENDING_EXTERNAL_CONFIRMATION", "Company confirmation is outstanding.", source="COMPANY_CONFIRMATION", source_ref="VR-evidence-refresh")
    db_session.flush()
    evidence = db_session.query(VerificationEvidence).filter_by(offer_id=offer.id, source_type="COMPANY_CONFIRMATION", source_ref="VR-evidence-refresh").one()
    evidence.raw_ref = "evidence/raw.json"
    evidence.model_name = "beam-free"
    evidence.snapshot_at = "2026-11-28T00:00:00Z"
    evidence.retrieved_at = "2026-01-01T00:00:00Z"
    db_session.flush()

    updated = add_check(db_session, offer, "COMPANY_CONFIRMATION", "PASSED", "Company confirmed every field.", observed=["job_title"], source="COMPANY_CONFIRMATION", source_ref="VR-evidence-refresh", limitation="Authenticated HR response.")
    db_session.flush()
    db_session.refresh(evidence)
    assert updated.id == check.id
    assert evidence.summary == "Company confirmed every field."
    assert evidence.limitation == "Authenticated HR response."
    assert json.loads(evidence.observed_value) == ["job_title"]
    assert evidence.retrieved_at != "2026-01-01T00:00:00Z"
    assert evidence.raw_ref == "evidence/raw.json"
    assert evidence.model_name == "beam-free"
    assert evidence.snapshot_at == "2026-11-28T00:00:00Z"
    stable_at = evidence.retrieved_at
    add_check(
        db_session, offer, "COMPANY_CONFIRMATION", "PASSED", "Company confirmed every field.",
        observed=["job_title"], source="COMPANY_CONFIRMATION", source_ref="VR-evidence-refresh",
        limitation="Authenticated HR response.",
    )
    db_session.flush()
    db_session.refresh(evidence)
    assert evidence.retrieved_at == stable_at


def test_same_status_reason_change_updates_passport_and_audits_once(db_session):
    from datetime import timedelta

    from app.core.audit import load
    from app.core.security import iso, utcnow
    from app.models import AuditLog
    from app.rules.serializers import authenticity_projection

    offer, _company, candidate = make_offer(db_session)
    offer.authenticity_status = "PENDING_VERIFICATION"
    request = _request(db_session, offer, candidate, "AWAITING_RESPONSE", ["company_legal_name", "candidate_full_name", "job_title", "issue_date"], [], iso(utcnow() + timedelta(hours=1)))
    db_session.commit()

    assert decide(db_session, offer)[:2] == ("PENDING_VERIFICATION", "CONFIRMATION_OUTSTANDING")
    audits = db_session.query(AuditLog).filter_by(action="AUTHENTICITY_CHANGED").all()
    assert len(audits) == 1
    assert load(audits[0].metadata_json)["reason_code"] == "CONFIRMATION_OUTSTANDING"

    request.state = "DENIED"
    request.response_reason = "The company denied this offer with a clear reason."
    db_session.commit()

    assert decide(db_session, offer)[:2] == ("PENDING_VERIFICATION", "DENIAL_AWAITING_REVIEW")
    latest = db_session.query(AuditLog).filter_by(action="AUTHENTICITY_CHANGED").order_by(AuditLog.occurred_at.desc()).first()
    changed = load(latest.metadata_json)
    assert db_session.query(AuditLog).filter_by(action="AUTHENTICITY_CHANGED").count() == 2
    assert changed["previous_status"] == "PENDING_VERIFICATION" == changed["new_status"]
    assert changed["previous_reason_code"] == "CONFIRMATION_OUTSTANDING"
    assert changed["reason_code"] == "DENIAL_AWAITING_REVIEW"
    assert authenticity_projection(db_session, offer)["reason_code"] == "DENIAL_AWAITING_REVIEW"

    decide(db_session, offer)
    assert db_session.query(AuditLog).filter_by(action="AUTHENTICITY_CHANGED").count() == 2
