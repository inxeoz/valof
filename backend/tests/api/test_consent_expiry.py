from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.core.security import parse_iso, utcnow
from app.models import Company, CompanyMembership, Consent, Offer
from app.schemas import ConsentRequestCreate
from app.services.domain import create_consent
from app.services.verification import create_candidate_contact_consent


def _offer(db_session, candidate, company_id=None, trust_id="OT-CAP-001"):
    offer = Offer(
        offer_trust_id=trust_id,
        candidate_user_id=candidate.id,
        company_id=company_id,
        company_legal_name_submitted="Acme Technologies Private Limited",
        candidate_full_name_submitted=candidate.full_name,
        job_title="Software Engineer",
        issue_date="2026-11-29",
        submission_source="STRUCTURED",
    )
    db_session.add(offer)
    db_session.commit()
    return offer


def test_company_contact_consent_expiry_is_capped_at_creation(db_session, candidate):
    offer = _offer(db_session, candidate)
    requested = datetime(2030, 1, 1, tzinfo=UTC)

    result = create_candidate_contact_consent(db_session, candidate, offer, ["job_title"], requested)
    row = db_session.get(Consent, result["id"])
    maximum = utcnow() + timedelta(days=settings.compensation_grant_ttl_days)

    assert parse_iso(result["expires_at"]) <= maximum + timedelta(seconds=1)
    assert parse_iso(row.expires_at) <= maximum + timedelta(seconds=1)


def test_compensation_consent_expiry_is_capped_at_creation(db_session, candidate, hr):
    company = Company(legal_name="Acme Technologies Private Limited", cin="U72900MP2020PTC123456", website="acmetech.example", enrollment_status="ENROLLED")
    db_session.add(company)
    db_session.flush()
    db_session.add(CompanyMembership(user_id=hr.id, company_id=company.id, role="COMPANY_ADMIN", is_active=True))
    offer = _offer(db_session, candidate, company_id=company.id, trust_id="OT-CAP-002")
    payload = ConsentRequestCreate(
        offer_trust_id=offer.offer_trust_id,
        purpose="COMPENSATION_SHARING",
        requested_fields=["ctc_paise"],
        expires_at=datetime(2030, 1, 1, tzinfo=UTC),
    )

    consent = create_consent(db_session, hr, payload)
    maximum = utcnow() + timedelta(days=settings.compensation_grant_ttl_days)

    assert parse_iso(consent.expires_at) <= maximum + timedelta(seconds=1)
