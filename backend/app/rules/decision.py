import json
import re

from app.core.audit import audit, load
from app.core.security import iso, parse_iso, utcnow
from app.models import (
    AuditLog,
    IssuanceRecord,
    Offer,
    ReviewFlag,
    VerificationCheck,
    VerificationEvidence,
    VerificationRequest,
)

REQUIRED_FIELDS = ("company_legal_name", "candidate_full_name", "job_title", "currency", "issue_date", "offer_trust_id")
MONEY_FIELDS = ("ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise")


def field_value(offer: Offer, field: str):
    if field == "company_legal_name":
        return offer.company_legal_name_submitted
    if field == "candidate_full_name":
        return offer.candidate_full_name_submitted
    if field == "cin":
        return getattr(offer, "cin", None)
    return getattr(offer, field, None)


def normalized(value, kind="text"):
    if value is None:
        return None
    text = str(value).strip()
    if kind == "cin":
        return text.upper().replace(" ", "")
    if kind == "name":
        return re.sub(r"[^a-z0-9]", "", text.lower())
    if kind == "role":
        return re.sub(r"\s+", " ", text.lower()).strip()
    return text


def values_match(submitted, confirmed, field: str) -> bool:
    if submitted is None or confirmed is None:
        return submitted == confirmed
    if field == "cin":
        return normalized(submitted, "cin") == normalized(confirmed, "cin")
    if field in {"company_legal_name"}:
        return normalized(submitted, "name") == normalized(confirmed, "name")
    if field == "job_title":
        return normalized(submitted, "role") == normalized(confirmed, "role")
    if field in {"issue_date", "acceptance_deadline", "joining_date"}:
        return str(submitted) == str(confirmed)
    return submitted == confirmed


def offer_payload(offer: Offer) -> dict:
    payload = {field: field_value(offer, field) for field in REQUIRED_FIELDS}
    payload.update({field: getattr(offer, field) for field in MONEY_FIELDS})
    payload.update({field: getattr(offer, field) for field in ("company_id", "department", "employment_type", "work_mode", "hr_email", "issuer_name", "acceptance_deadline", "joining_date")})
    return payload


def add_check(db, offer: Offer, code: str, result: str, explanation: str, expected=None, observed=None, source="DECISION_ENGINE", source_ref=None, limitation="") -> VerificationCheck:
    existing = db.query(VerificationCheck).filter_by(offer_id=offer.id, check_code=code).order_by(VerificationCheck.created_at.desc()).first()
    previous_result = existing.result if existing else None
    if existing:
        existing.result = result
        existing.explanation = explanation
        existing.expected_json = json.dumps(expected, default=str) if expected is not None else None
        existing.observed_json = json.dumps(observed, default=str) if observed is not None else None
        check = existing
    else:
        check = VerificationCheck(offer_id=offer.id, check_code=code, result=result, explanation=explanation, expected_json=json.dumps(expected, default=str) if expected is not None else None, observed_json=json.dumps(observed, default=str) if observed is not None else None)
        db.add(check)
    db.flush()
    ref = source_ref or f"{offer.id}:{code}:{iso()}"
    evidence = db.query(VerificationEvidence).filter_by(offer_id=offer.id, source_type=source, source_ref=ref).first()
    if evidence:
        evidence.summary = explanation
        evidence.limitation = limitation or "Supporting Evidence only."
        evidence.observed_value = json.dumps(observed, default=str) if observed is not None else None
        if previous_result != result or not evidence.retrieved_at:
            evidence.retrieved_at = iso()
    else:
        db.add(VerificationEvidence(offer_id=offer.id, check_id=check.id, source_type=source, source_ref=ref, field_name=code, summary=explanation, observed_value=json.dumps(observed, default=str) if observed is not None else None, limitation=limitation or "Supporting Evidence only.", retrieved_at=iso()))
    return check


def add_flag(db, offer: Offer, reason: str, detail: str, actor=None):
    existing = db.query(ReviewFlag).filter_by(offer_id=offer.id, reason_code=reason, state="OPEN").first()
    if existing:
        return existing
    flag = ReviewFlag(offer_id=offer.id, reason_code=reason, detail=detail, state="OPEN", created_by=actor.id if actor else None)
    db.add(flag)
    audit(db, actor=actor, actor_type=actor.role if actor else "DECISION_ENGINE", action="REVIEW_FLAG_CREATED", subject_type="OFFER", subject_id=offer.id, offer_id=offer.id, metadata={"reason_code": reason})
    return flag


def latest_issuance(db, offer: Offer) -> IssuanceRecord | None:
    return db.query(IssuanceRecord).filter_by(offer_id=offer.id, revoked_at=None).order_by(IssuanceRecord.version_no.desc()).first()


TIMEOUT_EXPLANATION = "The Company did not respond before the confirmation request expired. Non-response is not a denial."
AUTHORITY_CRITICAL_FIELDS = ("candidate_full_name", "candidate_email", "company_legal_name", "job_title", "issue_date")
RESPONDED_STATES = {"CONFIRMED", "PARTIALLY_CONFIRMED", "DENIED", "UNABLE_TO_VERIFY"}


def _latest_reviewer_decision(db, offer: Offer) -> tuple[str | None, str, str | None]:
    db.flush()
    rows = db.query(AuditLog).filter_by(offer_id=offer.id, action="REVIEW_DECISION_RECORDED").order_by(AuditLog.occurred_at.desc()).all()
    for row in rows:
        metadata = load(row.metadata_json, {})
        decision = metadata.get("decision")
        if decision in {"REJECT_OFFER", "CLEAR_REVIEW_FLAG", "ESCALATE_TO_FRAUD_CASE"}:
            return decision, row.reason or "", metadata.get("review_flag_id")
    return None, "", None


def _request_unexpired(request: VerificationRequest) -> bool:
    return parse_iso(request.expires_at) > utcnow()


def decide(db, offer: Offer, actor=None, request_id=None) -> tuple[str, str, str]:
    previous = offer.authenticity_status
    add_check(db, offer, "DATE_CONSISTENCY", "PASSED" if not offer.acceptance_deadline or offer.issue_date <= offer.acceptance_deadline else "FAILED", "Issue and acceptance dates are consistent." if not offer.acceptance_deadline or offer.issue_date <= offer.acceptance_deadline else "Issue date is after the acceptance deadline.")
    components = [offer.fixed_paise, offer.variable_paise, offer.joining_bonus_paise or 0, offer.other_components_paise or 0]
    arithmetic_ok = offer.ctc_paise is None or offer.fixed_paise is None or offer.variable_paise is None or sum(components) == offer.ctc_paise
    add_check(db, offer, "COMPENSATION_ARITHMETIC", "PASSED" if arithmetic_ok else "FAILED", "Compensation components reconcile." if arithmetic_ok else "Compensation components do not equal CTC.")
    if not arithmetic_ok:
        add_flag(db, offer, "ISSUANCE_FIELD_MISMATCH", "Compensation components do not equal the submitted CTC.", actor)

    issuance = latest_issuance(db, offer)
    requests = db.query(VerificationRequest).filter_by(offer_id=offer.id).order_by(VerificationRequest.created_at.desc()).all()
    response = next((row for row in requests if row.state in RESPONDED_STATES), None)
    outstanding = next((row for row in requests if row.state == "AWAITING_RESPONSE" and _request_unexpired(row)), None)

    if issuance:
        official = json.loads(issuance.fields_json)
        compared = REQUIRED_FIELDS + tuple(field for field in MONEY_FIELDS if official.get(field) is not None)
        matched = [field for field in compared if values_match(field_value(offer, field), official.get(field), field)]
        mismatched = [field for field in compared if field not in matched]
        add_check(db, offer, "ISSUANCE_RECORD_MATCH", "PASSED" if not mismatched else "PARTIALLY_MATCHED", "Official issuance record matched required fields." if not mismatched else "Official issuance record differs in: " + ", ".join(mismatched), expected={field: official.get(field) for field in compared}, observed={field: field_value(offer, field) for field in compared}, source="ISSUANCE_RECORD", source_ref=issuance.id, limitation="Authenticated issuance record from an enrolled Company.")
        if mismatched:
            add_flag(db, offer, "ISSUANCE_FIELD_MISMATCH", "Submitted fields differ from the issuance record: " + ", ".join(mismatched), actor)
            status, reason = ("PENDING_VERIFICATION" if outstanding else "PARTIALLY_VERIFIED"), "ISSUANCE_PARTIAL_MATCH"
            explanation = "Official issuance record differs in: " + ", ".join(mismatched)
        else:
            status, reason, explanation = "VERIFIED", "ISSUANCE_RECORD_MATCH", "Official issuance record matched required fields."
    elif response:
        confirmed = set(load(response.confirmed_fields_json, []))
        if response.state == "CONFIRMED":
            requested = set(load(response.requested_fields_json, []))
            required = set(AUTHORITY_CRITICAL_FIELDS) - {"candidate_email"}
            if offer.candidate_user_id and required.issubset(requested) and required.issubset(confirmed):
                status, reason, explanation = "VERIFIED", "COMPANY_CONFIRMATION", "The Company confirmed every authority-critical field."
            else:
                missing = sorted(required - confirmed)
                status, reason, explanation = "PARTIALLY_VERIFIED", "COMPANY_CONFIRMATION_PARTIAL", "The Company did not confirm: " + ", ".join(missing) + "."
        elif response.state == "PARTIALLY_CONFIRMED":
            status, reason, explanation = "PARTIALLY_VERIFIED", "COMPANY_CONFIRMATION_PARTIAL", "The Company confirmed only some requested fields."
        elif response.state == "DENIED":
            add_flag(db, offer, "AUTHENTICATED_DENIAL", response.response_reason or "The Company denied the request.", actor)
            status, reason, explanation = "PENDING_VERIFICATION", "DENIAL_AWAITING_REVIEW", "The Company denied the request. A Reviewer must decide."
        else:
            if _request_unexpired(response):
                status, reason, explanation = "PENDING_VERIFICATION", "COMPANY_UNABLE_TO_VERIFY", "The Company could not verify the Offer."
            else:
                status, reason, explanation = "UNVERIFIABLE", "CONFIRMATION_TIMEOUT", TIMEOUT_EXPLANATION
    elif outstanding:
        status, reason, explanation = "PENDING_VERIFICATION", "CONFIRMATION_OUTSTANDING", "Company confirmation is outstanding."
    else:
        expired = any(row.state in {"EXPIRED", "AWAITING_RESPONSE"} and not _request_unexpired(row) for row in requests)
        supporting = db.query(VerificationEvidence).filter(VerificationEvidence.offer_id == offer.id, VerificationEvidence.source_type != "DECISION_ENGINE").count()
        if expired:
            status, reason, explanation = "UNVERIFIABLE", "CONFIRMATION_TIMEOUT", TIMEOUT_EXPLANATION
        elif supporting:
            status, reason, explanation = "PENDING_VERIFICATION", "SUPPORTING_EVIDENCE_ONLY", "Supporting evidence is present, but no authority has confirmed the Offer."
        else:
            status, reason, explanation = previous, "NO_AUTHORITY_EVIDENCE", "No authority or supporting evidence is available; the status is unchanged."

    reviewer_decision, reviewer_reason, reviewer_flag_id = _latest_reviewer_decision(db, offer)
    if reviewer_decision == "REJECT_OFFER" and reviewer_reason.strip():
        status, reason, explanation = "REJECTED", "REVIEWER_REJECTION", "A Reviewer recorded a rejection with a reason."
    elif reviewer_decision == "CLEAR_REVIEW_FLAG":
        flag = db.get(ReviewFlag, reviewer_flag_id) if reviewer_flag_id else None
        if flag and flag.state == "OPEN":
            flag.state = "CLEARED"
            flag.cleared_at = iso()

    offer.authenticity_status = status
    offer.updated_at = iso()
    db.flush()
    latest = db.query(AuditLog).filter_by(offer_id=offer.id, action="AUTHENTICITY_CHANGED").order_by(AuditLog.occurred_at.desc()).first()
    latest_reason = load(latest.metadata_json, {}).get("reason_code") if latest else None
    if previous != status or latest_reason != reason:
        audit(db, actor=actor, actor_type=actor.role if actor else "DECISION_ENGINE", action="AUTHENTICITY_CHANGED", subject_type="OFFER", subject_id=offer.id, offer_id=offer.id, metadata={"previous_status": previous, "new_status": status, "previous_reason_code": latest_reason, "reason_code": reason}, reason=reason, request_id=request_id)
    return status, reason, explanation
