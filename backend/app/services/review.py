
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import joinedload

from app.api.deps import offer_visible
from app.core.audit import audit, dump, load, next_display_id
from app.core.errors import DomainError
from app.core.security import iso, parse_iso, utcnow
from app.models import (
    Appeal,
    AuditLog,
    FraudCase,
    FraudRegistryFinding,
    FraudReport,
    Offer,
    User,
    VerificationEvidence,
)
from app.models import FraudCase as FraudReportCase
from app.rules.decision import decide
from app.services.notifications import (
    on_appeal_state_changed,
    on_fraud_report_state_changed,
    on_registry_finding,
    on_review_decision,
)


def submit_fraud_report(db, actor, payload, offer_id=None, request_id=None):
    offer_id = offer_id or payload.offer_id
    offer = db.get(Offer, offer_id) if offer_id else None
    if offer_id and not offer:
        raise DomainError(404, "NOT_FOUND", "Offer not found.")
    if offer:
        visible = actor.role == "ADMIN" or (actor.role == "CANDIDATE" and offer.candidate_user_id == actor.id) or (actor.role == "HR" and any(item.company_id == offer.company_id and item.is_active for item in actor.memberships))
        if not visible:
            raise DomainError(404, "NOT_FOUND", "Offer not found.")
    subject_id = payload.subject_id or offer_id
    if not subject_id:
        raise DomainError(400, "VALIDATION_FAILED", "A report subject is required.")
    if not offer and payload.subject_type == "OFFER":
        offer_visible(db, actor, subject_id)
    for evidence_id in payload.evidence_ids:
        evidence = db.get(VerificationEvidence, evidence_id)
        if not evidence or (offer and evidence.offer_id != offer.id) or (not offer and not evidence.offer_id):
            raise DomainError(404, "NOT_FOUND", "Evidence not found.")
        if not offer:
            offer_visible(db, actor, evidence.offer_id)
    report = FraudReport(report_display_id=next_display_id(db, "FRAUD_REPORT", "FR"), offer_id=offer_id, reporter_user_id=actor.id, subject_type=payload.subject_type, subject_id=subject_id, allegation=payload.allegation, evidence_json=dump(payload.evidence_ids))
    db.add(report)
    db.flush()
    audit(db, actor=actor, actor_type=actor.role, action="FRAUD_REPORT_SUBMITTED", subject_type="FRAUD_REPORT", subject_id=report.id, offer_id=offer_id, metadata={"subject_type": payload.subject_type, "subject_id": subject_id}, request_id=request_id)
    on_fraud_report_state_changed(db, report, offer, "REPORTED", report.id, request_id)
    db.commit()
    return report


APPEAL_OUTCOME_STATES = {"UPHELD": "CLOSED_UPHELD", "OVERTURNED": "CLOSED_OVERTURNED"}


def open_fraud_case(db, actor, report, assignee_user_id, request_id=None):
    if actor.role not in {"REVIEWER", "ADMIN"}:
        raise DomainError(403, "AUTH_FORBIDDEN", "Reviewer or Admin access is required.")
    if db.query(FraudCase).filter_by(report_id=report.id).first():
        raise DomainError(409, "CONFLICT", "A case already exists for this report.")
    if report.state != "REPORTED":
        raise DomainError(400, "STATE_CONFLICT", "This report is not awaiting review.")
    assignee_id = assignee_user_id or (actor.id if actor.role == "REVIEWER" else None)
    if not assignee_id:
        raise DomainError(400, "VALIDATION_FAILED", "Assign an active Reviewer or Admin to this case.")
    assignee = db.get(User, assignee_id)
    if not assignee or not assignee.is_active or assignee.role not in {"REVIEWER", "ADMIN"}:
        raise DomainError(400, "VALIDATION_FAILED", "Assign an active Reviewer or Admin to this case.")
    offer = db.get(Offer, report.offer_id) if report.offer_id else None
    case = FraudReportCase(
        report_id=report.id,
        case_display_id=next_display_id(db, "FRAUD_CASE", "FC"),
        subject_type=report.subject_type,
        subject_id=report.subject_id,
        assigned_reviewer_user_id=assignee.id,
        state="UNDER_REVIEW",
        evidence_json=report.evidence_json,
    )
    db.add(case)
    report.state = "UNDER_REVIEW"
    report.updated_at = iso()
    db.flush()
    audit(db, actor=actor, actor_type=actor.role, action="FRAUD_CASE_OPENED", subject_type="FRAUD_CASE", subject_id=case.id, offer_id=offer.id if offer else None, metadata={"report_id": report.id, "report_display_id": report.report_display_id, "assigned_reviewer_user_id": assignee.id, "subject_type": report.subject_type, "subject_id": report.subject_id}, request_id=request_id)
    on_fraud_report_state_changed(db, report, offer, "UNDER_REVIEW", case.id, request_id)
    db.commit()
    return case


def review_decision(db, actor, flag, payload, request_id=None):
    if actor.role not in {"REVIEWER", "ADMIN"}:
        raise DomainError(403, "AUTH_FORBIDDEN", "Only a Reviewer or Admin can decide a Review Flag.")
    if not payload.reason or not payload.reason.strip():
        raise DomainError(422, "REVIEW_REASON_REQUIRED", "A reason is required.")
    if flag.state != "OPEN":
        raise DomainError(400, "STATE_CONFLICT", "This Review Flag is no longer open.")
    if actor.role != "ADMIN" and flag.assignee_user_id != actor.id:
        raise DomainError(403, "REGISTRY_RESTRICTED", "This Review Flag is not assigned to you.")
    offer = db.get(Offer, flag.offer_id)
    if not offer:
        raise DomainError(404, "NOT_FOUND", "Offer not found.")
    fraud_case_id = None
    if payload.decision == "CLEAR_REVIEW_FLAG":
        flag.state = "CLEARED"
        flag.cleared_at = iso()
    elif payload.decision == "REJECT_OFFER":
        flag.state = "CLEARED"
        flag.cleared_at = iso()
    else:
        flag.state = "ESCALATED"
        report = FraudReport(reporter_user_id=actor.id, report_display_id=next_display_id(db, "FRAUD_REPORT", "FR"), offer_id=offer.id, subject_type="OFFER", subject_id=offer.id, allegation=payload.reason, evidence_json=dump([flag.source_evidence_id] if flag.source_evidence_id else []), state="UNDER_REVIEW")
        db.add(report)
        db.flush()
        case = FraudReportCase(report_id=report.id, case_display_id=next_display_id(db, "FRAUD_CASE", "FC"), subject_type="OFFER", subject_id=offer.id, assigned_reviewer_user_id=actor.id, evidence_json=report.evidence_json)
        db.add(case)
        db.flush()
        fraud_case_id = case.id
    audit(db, actor=actor, actor_type=actor.role, action="REVIEW_DECISION_RECORDED", subject_type="REVIEW_FLAG", subject_id=flag.id, offer_id=offer.id, metadata={"decision": payload.decision, "fraud_case_id": fraud_case_id, "review_flag_id": flag.id}, reason=payload.reason, request_id=request_id)
    on_review_decision(db, offer, payload.decision, flag.id, request_id)
    db.flush()
    status, _reason_code, _explanation = decide(db, offer, actor, request_id)
    db.commit()
    return {"review_flag_id": flag.id, "decision": payload.decision, "authenticity_status": status, "fraud_case_id": fraud_case_id, "recorded_at": iso()}



def fraud_decision(db, actor, case, payload, request_id=None):
    if actor.role not in {"REVIEWER", "ADMIN"}:
        raise DomainError(403, "REGISTRY_RESTRICTED", "Reviewer or Admin access is required.")
    if actor.role != "ADMIN" and case.assigned_reviewer_user_id != actor.id:
        raise DomainError(403, "REGISTRY_RESTRICTED", "This fraud case is not assigned to you.")
    if payload.decision not in {"SUBSTANTIATED", "NOT_SUBSTANTIATED", "DISMISSED", "UPHELD", "OVERTURNED"}:
        raise DomainError(400, "VALIDATION_FAILED", "Invalid fraud decision.")
    if not payload.reason or not payload.reason.strip():
        raise DomainError(422, "REVIEW_REASON_REQUIRED", "A reason is required.")
    if payload.decision in {"SUBSTANTIATED", "NOT_SUBSTANTIATED", "DISMISSED"} and case.state != "UNDER_REVIEW":
        raise DomainError(400, "STATE_CONFLICT", "This case is no longer under review.")
    if payload.decision in APPEAL_OUTCOME_STATES and case.state not in {"SUBSTANTIATED", "APPEALED"}:
        raise DomainError(400, "STATE_CONFLICT", "No substantiated finding is available to decide on appeal.")
    if payload.decision == "SUBSTANTIATED" and not load(case.evidence_json, []):
        raise DomainError(400, "STATE_CONFLICT", "A substantiated finding requires Evidence.")
    appeal = db.query(Appeal).filter_by(case_id=case.id).first() if payload.decision in APPEAL_OUTCOME_STATES else None
    if payload.decision in APPEAL_OUTCOME_STATES and not appeal:
        raise DomainError(400, "STATE_CONFLICT", "No appeal is pending for this decision.")
    report = db.get(FraudReport, case.report_id)
    case.reason_text = payload.reason
    case.decided_by_user_id = actor.id
    case.decided_at = iso()
    report.state = payload.decision
    report.updated_at = iso()
    if payload.decision == "SUBSTANTIATED":
        case.state = payload.decision
        case.finding_text = payload.reason
        case.notified_at = iso()
        for finding in db.query(FraudRegistryFinding).filter_by(case_id=case.id, active=True).all():
            finding.active = False
        db.add(FraudRegistryFinding(case_id=case.id, subject_type=case.subject_type, subject_id=case.subject_id, finding=case.finding_text, evidence_references=case.evidence_json or dump([]), reviewer_user_id=actor.id, reason=payload.reason, active=True, created_at=iso()))
    elif payload.decision in APPEAL_OUTCOME_STATES:
        final_state = APPEAL_OUTCOME_STATES[payload.decision]
        case.state = final_state
        report.state = final_state
        appeal.state = final_state
        appeal.decided_by_user_id = actor.id
        appeal.decision_reason = payload.reason
        appeal.decided_at = iso()
        active_findings = db.query(FraudRegistryFinding).filter_by(case_id=case.id, active=True).all()
        if payload.decision == "OVERTURNED":
            for finding in active_findings:
                finding.active = False
        elif not active_findings:
            db.add(FraudRegistryFinding(case_id=case.id, subject_type=case.subject_type, subject_id=case.subject_id, finding=case.finding_text or payload.reason, evidence_references=case.evidence_json or dump([]), reviewer_user_id=actor.id, reason=payload.reason, active=True, created_at=iso()))
    else:
        case.state = payload.decision
    db.flush()
    audit(db, actor=actor, actor_type=actor.role, action="FRAUD_DECISION_RECORDED", subject_type="FRAUD_CASE", subject_id=case.id, offer_id=report.offer_id, metadata={"decision": payload.decision, "case_state": case.state}, reason=payload.reason, request_id=request_id)
    offer = db.get(Offer, report.offer_id) if report.offer_id else None
    on_fraud_report_state_changed(db, report, offer, payload.decision, f"{case.id}:{payload.decision}", request_id)
    if payload.decision == "SUBSTANTIATED":
        on_registry_finding(db, case, offer, case.id, request_id)
    if appeal:
        on_appeal_state_changed(db, appeal, case, offer, appeal.state, appeal.id, request_id)
        audit(db, actor=actor, actor_type=actor.role, action="APPEAL_DECIDED", subject_type="APPEAL", subject_id=appeal.id, offer_id=report.offer_id, metadata={"decision": payload.decision, "state": appeal.state}, reason=payload.reason, request_id=request_id)
    registry_visible = bool(db.query(FraudRegistryFinding).filter_by(case_id=case.id, active=True).first())
    db.commit()
    return {"case_id": case.case_display_id, "state": case.state, "appeal_state": appeal.state if appeal else None, "registry_visible": registry_visible, "decided_by_user_id": actor.id, "reason": payload.reason, "decided_at": case.decided_at}


def submit_appeal(db, actor, case, payload, request_id=None):
    if case.state != "SUBSTANTIATED":
        raise DomainError(400, "STATE_CONFLICT", "Only a substantiated case can be appealed.")
    report = db.get(FraudReport, case.report_id)
    window_start = parse_iso(case.notified_at or case.decided_at)
    if not window_start or utcnow() > window_start + timedelta(days=30):
        audit(db, actor=actor, actor_type=actor.role, action="APPEAL_REJECTED", subject_type="FRAUD_CASE", subject_id=case.id, offer_id=report.offer_id, reason="The 30-day appeal window has closed.", request_id=request_id)
        db.commit()
        raise DomainError(400, "STATE_CONFLICT", "The 30-day appeal window has closed. This case can no longer be appealed.")
    offer = db.get(Offer, report.offer_id) if report.offer_id else None
    affected = bool(offer and ((actor.role == "CANDIDATE" and offer.candidate_user_id == actor.id) or (actor.role == "HR" and any(item.company_id == offer.company_id and item.is_active for item in actor.memberships))))
    if not affected:
        raise DomainError(403, "AUTH_FORBIDDEN", "Only an affected Candidate or HR user can appeal.")
    if db.query(Appeal).filter_by(case_id=case.id).first():
        raise DomainError(409, "CONFLICT", "This case already has an appeal.")
    for evidence_id in payload.evidence_ids:
        evidence = db.get(VerificationEvidence, evidence_id)
        if not evidence or evidence.offer_id != offer.id:
            raise DomainError(404, "NOT_FOUND", "Evidence not found.")
    appeal = Appeal(appeal_display_id=next_display_id(db, "APPEAL", "AP"), case_id=case.id, appellant_user_id=actor.id, grounds=payload.grounds, evidence_json=dump(payload.evidence_ids))
    db.add(appeal)
    case.state = "APPEALED"
    report.state = "APPEALED"
    db.flush()
    audit(db, actor=actor, actor_type=actor.role, action="APPEAL_SUBMITTED", subject_type="APPEAL", subject_id=appeal.id, offer_id=offer.id, request_id=request_id)
    on_appeal_state_changed(db, appeal, case, offer, "APPEALED", appeal.id, request_id)
    db.commit()
    return appeal


def audit_query(db, actor, *, company_id=None, assigned_only=False, limit=20, offset=0, actor_user_id=None, action=None, subject_type=None, subject_id=None):
    query = db.query(AuditLog)
    if actor.role == "CANDIDATE":
        query = query.filter(AuditLog.actor_user_id == actor.id)
    elif company_id:
        offer_ids = select(Offer.id).where(Offer.company_id == company_id)
        query = query.filter(or_(AuditLog.offer_id.in_(offer_ids), AuditLog.actor_user_id.in_(select(User.id).join(User.memberships).where(__import__("app.models", fromlist=["CompanyMembership"]).CompanyMembership.company_id == company_id))))
    if assigned_only and actor.role == "REVIEWER":
        case_ids = select(FraudCase.id).where(FraudCase.assigned_reviewer_user_id == actor.id)
        query = query.filter(AuditLog.subject_id.in_(case_ids))
    if actor_user_id:
        query = query.filter(AuditLog.actor_user_id == actor_user_id)
    if action:
        query = query.filter(AuditLog.action == action)
    if subject_type:
        query = query.filter(AuditLog.subject_type == subject_type)
    if subject_id:
        query = query.filter(AuditLog.subject_id == subject_id)
    total = query.count()
    rows = query.options(joinedload(AuditLog.actor)).order_by(AuditLog.occurred_at.desc()).offset(max(0, offset)).limit(limit).all()
    return rows, total


def audit_response(row):
    actor = row.actor
    return {"id": row.id, "actor": {"user_id": row.actor_user_id, "full_name": actor.full_name if actor else None, "role": row.actor_type}, "action": row.action, "subject_type": row.subject_type, "subject_id": row.subject_id, "reason": row.reason, "occurred_at": row.occurred_at, "request_id": row.request_id, "metadata": load(row.metadata_json, {})}
