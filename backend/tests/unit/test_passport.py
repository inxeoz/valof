from app.core.audit import audit
from app.core.security import iso
from app.models import (
    Offer,
    User,
    VerificationCheck,
    VerificationEvidence,
)
from app.rules.serializers import passport


def make_passport_data(db, authenticity="VERIFIED"):
    candidate = User(email="passport@example.com", supabase_auth_user_id="passport", full_name="Asha", role="CANDIDATE")
    db.add(candidate)
    db.flush()
    offer = Offer(
        offer_trust_id="OT-2026-900010",
        candidate_user_id=candidate.id,
        company_legal_name_submitted="Acme Technologies",
        candidate_full_name_submitted="Asha",
        job_title="Engineer",
        currency="INR",
        ctc_paise=120000000,
        fixed_paise=100000000,
        issue_date="2026-11-29",
        submission_source="STRUCTURED",
        authenticity_status=authenticity,
        processing_status="COMPLETED",
    )
    db.add(offer)
    db.flush()
    check = VerificationCheck(
        offer_id=offer.id,
        check_code="ISSUANCE_RECORD_MATCH",
        result="PASSED",
        explanation="Official issuance record matched required fields.",
        created_at=iso(),
    )
    db.add(check)
    db.flush()
    evidence = VerificationEvidence(
        offer_id=offer.id,
        check_id=check.id,
        source_type="ISSUANCE_RECORD",
        source_ref="issuance-1",
        field_name="ctc_paise",
        summary="Issuance record value.",
        limitation="Authenticated issuance record from an enrolled Company.",
        retrieved_at=iso(),
    )
    db.add(evidence)
    audit(
        db,
        actor_type="DECISION_ENGINE",
        action="AUTHENTICITY_CHANGED",
        subject_type="OFFER",
        subject_id=offer.id,
        offer_id=offer.id,
        metadata={"previous_status": "PENDING_VERIFICATION", "new_status": authenticity, "reason_code": "ISSUANCE_RECORD_MATCH"},
        reason="ISSUANCE_RECORD_MATCH",
    )
    db.commit()
    return offer, candidate, check


def test_passport_evidence_contract_and_audit_reason(db_session):
    offer, candidate, check = make_passport_data(db_session)
    report = passport(db_session, offer, candidate)
    assert report["authenticity"] == {
        "status": "VERIFIED",
        "reason_code": "ISSUANCE_RECORD_MATCH",
        "explanation": "Official issuance record matched required fields.",
    }
    row = report["evidence"][0]
    assert row["source"] == "ISSUANCE_RECORD"
    assert row["observed_at"] == row["retrieved_at"]
    assert row["submitted_value"] == 120000000
    assert row["result"] == "PASSED"
    assert row["source_type"] == "ISSUANCE_RECORD"
    assert row["retrieved_at"] == row["observed_at"]
    verified = next(item for item in report["verified"] if item["field"] == check.check_code)
    assert verified["source"] == "ISSUANCE_RECORD"
    assert verified["observed_at"] == check.created_at


def test_passport_hides_evidence_value_for_hr_without_grant(db_session):
    from app.models import Company

    offer, _candidate, _check = make_passport_data(db_session)
    company = Company(legal_name="Acme Technologies", cin="U72900MP2020PTC123456", enrollment_status="ENROLLED")
    db_session.add(company)
    db_session.flush()
    offer.company_id = company.id
    hr = User(email="hr-passport@example.com", supabase_auth_user_id="hr-passport", full_name="HR", role="HR")
    db_session.add(hr)
    db_session.commit()

    report = passport(db_session, offer, hr)
    assert report["evidence"][0]["field"] == "ctc_paise"
    assert report["evidence"][0]["submitted_value"] is None
    assert "ctc_paise" not in report["fields"]
