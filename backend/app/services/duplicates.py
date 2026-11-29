"""Duplicate Offer detection for candidate submissions.

A duplicate is only a review signal. It never changes authenticity or lifecycle state.
"""

from app.core.audit import audit
from app.models import Offer, OfferDocument, OfferExtractedField
from app.rules.decision import add_flag, normalized

DUPLICATE_REASON = "DUPLICATE_OFFER"
_TEXT_FIELDS = {
    "company_legal_name": ("company_legal_name", "company_legal_name_submitted", "name"),
    "candidate_full_name": ("candidate_full_name", "candidate_full_name_submitted", "name"),
    "job_title": ("job_title", "job_title", "role"),
    "issue_date": ("issue_date", "issue_date", "text"),
}


def _submitted_values(db, payload, document):
    data = payload.model_dump(mode="json")
    values = {
        field: normalized(data.get(submitted_column), kind)
        for field, (submitted_column, _stored_column, kind) in _TEXT_FIELDS.items()
        if data.get(submitted_column) is not None
    }
    if document:
        for row in db.query(OfferExtractedField).filter_by(document_id=document.id).all():
            if row.field_name in _TEXT_FIELDS and row.value_text and row.field_name not in values:
                values[row.field_name] = normalized(row.value_text, _TEXT_FIELDS[row.field_name][2])
    return values


def _stored_values(db, offer):
    values = {
        field: normalized(getattr(offer, stored_column), kind)
        for field, (_submitted_column, stored_column, kind) in _TEXT_FIELDS.items()
        if getattr(offer, stored_column) is not None
    }
    for row in db.query(OfferExtractedField).filter_by(offer_id=offer.id).all():
        if row.field_name in _TEXT_FIELDS and row.value_text and row.field_name not in values:
            values[row.field_name] = normalized(row.value_text, _TEXT_FIELDS[row.field_name][2])
    return values


def find_related_offers(db, payload, document=None):
    """Return (offer, signal) pairs for offers that match a submission.

    Matching uses an exact document SHA-256 or at least three normalized identity fields.
    """
    related = {}
    if document and document.sha256:
        rows = db.query(OfferDocument).filter_by(sha256=document.sha256).all()
        for row in rows:
            if row.offer_id:
                related[row.offer_id] = "SHA256"
    submitted = _submitted_values(db, payload, document)
    if len(submitted) >= 3:
        for offer in db.query(Offer).all():
            if offer.id in related:
                continue
            stored = _stored_values(db, offer)
            matches = sum(1 for field, value in submitted.items() if stored.get(field) == value)
            if matches >= 3:
                related[offer.id] = "NORMALIZED_TEXT"
    return [(db.get(Offer, offer_id), signal) for offer_id, signal in related.items()]


def flag_duplicate_offer(db, offer, related, actor=None, request_id=None):
    """Create one OPEN DUPLICATE_OFFER flag that links the new Offer to matches."""
    if not related:
        return None
    linked = [(item, signal) for item, signal in related if item and item.id != offer.id]
    if not linked:
        return None
    reference_ids = sorted(item.offer_trust_id or item.id for item, _signal in linked)
    detail = "Possible duplicate of: " + ", ".join(reference_ids) + "."
    flag = add_flag(db, offer, DUPLICATE_REASON, detail, actor)
    if flag.detail != detail:
        flag.detail = detail
    db.flush()
    audit(
        db,
        actor=actor,
        actor_type=actor.role if actor else "CANDIDATE",
        action="DUPLICATE_OFFER_DETECTED",
        subject_type="OFFER",
        subject_id=offer.id,
        offer_id=offer.id,
        metadata={
            "related_offer_ids": sorted(item.id for item, _signal in linked),
            "related_offer_trust_ids": reference_ids,
            "signals": sorted({signal for _item, signal in linked}),
            "review_flag_id": flag.id,
        },
        request_id=request_id,
    )
    return flag
