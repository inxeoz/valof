from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import csrf_required, current_user, get_db, reviewer_required
from app.core.audit import audit, load
from app.core.errors import DomainError
from app.core.security import parse_iso, utcnow
from app.models import Appeal, FraudCase, FraudReport, Offer, ReviewFlag, User
from app.schemas import AppealCreate, FraudDecision, FraudReportCreate, ReviewDecision
from app.schemas.registry import FraudCaseOpenRequest, ReviewFlagAssignmentRequest
from app.services.review import (
    fraud_decision,
    open_fraud_case,
    review_decision,
    submit_appeal,
    submit_fraud_report,
)

router = APIRouter(tags=["reviews"])


def not_appealable():
    return DomainError(404, "NOT_FOUND", "Fraud case not found.")


def affected_by_case(db: Session, case: FraudCase, actor: User) -> bool:
    report = db.get(FraudReport, case.report_id) if case.report_id else None
    if not report:
        return False
    offer = db.get(Offer, report.offer_id) if report.offer_id else None
    if offer:
        if actor.role == "CANDIDATE":
            return offer.candidate_user_id == actor.id
        if actor.role == "HR":
            return any(item.company_id == offer.company_id and item.is_active for item in actor.memberships)
        return False
    if case.subject_type in {"CANDIDATE", "HR_USER"} and actor.role in {"CANDIDATE", "HR"}:
        return case.subject_id == actor.id
    if case.subject_type == "COMPANY" and actor.role == "HR":
        return any(item.company_id == case.subject_id and item.is_active for item in actor.memberships)
    return False


@router.post("/fraud-reports", status_code=201, dependencies=[Depends(csrf_required)])
def report(payload: FraudReportCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role not in {"CANDIDATE", "HR"}:
        raise DomainError(403, "AUTH_FORBIDDEN", "Candidate or HR access is required.")
    row = submit_fraud_report(db, user, payload, request_id=request.state.request_id)
    return {"report_id": row.report_display_id, "id": row.id, "state": row.state, "created_at": row.created_at}


@router.post("/offers/{offer_id}/fraud-report", status_code=201, dependencies=[Depends(csrf_required)])
def offer_report(offer_id: str, payload: FraudReportCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = submit_fraud_report(db, user, payload, offer_id=offer_id, request_id=request.state.request_id)
    return {"report_id": row.report_display_id, "id": row.id, "state": row.state, "created_at": row.created_at}


@router.post("/fraud-reports/{report_id}/case", status_code=201, dependencies=[Depends(csrf_required)])
def open_case(report_id: str, payload: FraudCaseOpenRequest, request: Request, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    report = db.get(FraudReport, report_id) or db.scalar(select(FraudReport).where(FraudReport.report_display_id == report_id))
    if not report:
        raise DomainError(404, "NOT_FOUND", "Fraud report not found.")
    case = open_fraud_case(db, user, report, payload.assignee_user_id, request.state.request_id)
    return {"id": case.id, "case_id": case.case_display_id, "report_id": report.report_display_id, "state": case.state, "subject_type": case.subject_type, "subject_id": case.subject_id, "assigned_reviewer_user_id": case.assigned_reviewer_user_id, "created_at": case.created_at}


@router.get("/fraud-reports/mine")
def my_reports(limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    offset = max(0, offset)
    query = db.query(FraudReport).filter(FraudReport.reporter_user_id == user.id)
    total = query.count()
    rows = query.order_by(FraudReport.created_at.desc()).offset(offset).limit(max(1, min(limit, 100))).all()
    return {"items": [{"report_id": row.report_display_id, "id": row.id, "offer_id": row.offer_id, "subject_type": row.subject_type, "subject_id": row.subject_id, "state": row.state, "created_at": row.created_at} for row in rows], "total": total, "limit": max(1, min(limit, 100)), "offset": offset}


@router.get("/reviews")
def reviews(state: str | None = None, reason_code: str | None = None, limit: int = 20, offset: int = 0, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    query = db.query(ReviewFlag)
    if user.role == "REVIEWER":
        query = query.filter(ReviewFlag.assignee_user_id == user.id)
    if state:
        query = query.filter(ReviewFlag.state == state)
    if reason_code:
        query = query.filter(ReviewFlag.reason_code == reason_code)
    offset = max(0, offset)
    total = query.count()
    rows = query.order_by(ReviewFlag.created_at.desc()).offset(offset).limit(max(1, min(limit, 100))).all()
    offer_ids = [row.offer_id for row in rows if row.offer_id]
    offers = {offer.id: offer for offer in db.query(Offer).filter(Offer.id.in_(offer_ids)).all()} if offer_ids else {}
    items = []
    for row in rows:
        offer = offers.get(row.offer_id)
        items.append({"id": row.id, "offer_id": row.offer_id, "offer_trust_id": offer.offer_trust_id if offer else None, "reason_code": row.reason_code, "detail": row.detail, "state": row.state, "assignee": row.assignee_user_id, "assignee_user_id": row.assignee_user_id, "current_statuses": {"authenticity": offer.authenticity_status if offer else None, "lifecycle": offer.lifecycle_status if offer else None}})
    return {"items": items, "total": total, "limit": max(1, min(limit, 100)), "offset": offset}


@router.post("/reviews/{review_id}/assign", dependencies=[Depends(csrf_required)])
def assign_review(review_id: str, payload: ReviewFlagAssignmentRequest, request: Request, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    if user.role != "ADMIN":
        raise DomainError(403, "AUTH_FORBIDDEN", "Only an Admin can assign a Review Flag.")
    flag = db.get(ReviewFlag, review_id)
    if not flag:
        raise DomainError(404, "NOT_FOUND", "Review Flag not found.")
    if flag.state != "OPEN":
        raise DomainError(400, "STATE_CONFLICT", "This Review Flag is no longer open.")
    assignee = db.get(User, payload.assignee_user_id)
    if not assignee or not assignee.is_active or assignee.role not in {"REVIEWER", "ADMIN"}:
        raise DomainError(400, "VALIDATION_FAILED", "Assign an active Reviewer or Admin.")
    flag.assignee_user_id = assignee.id
    audit(db, actor=user, actor_type=user.role, action="REVIEW_FLAG_ASSIGNED", subject_type="REVIEW_FLAG", subject_id=flag.id, offer_id=flag.offer_id, metadata={"assignee_user_id": assignee.id}, request_id=request.state.request_id)
    db.commit()
    return {"review_flag_id": flag.id, "assignee_user_id": flag.assignee_user_id, "state": flag.state}


@router.post("/reviews/{review_id}/decision", dependencies=[Depends(csrf_required)])
def decide_review(review_id: str, payload: ReviewDecision, request: Request, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    row = db.get(ReviewFlag, review_id)
    if not row:
        raise DomainError(404, "NOT_FOUND", "Review Flag not found.")
    return review_decision(db, user, row, payload, request.state.request_id)


@router.get("/fraud-cases")
def cases(limit: int = 20, offset: int = 0, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    offset = max(0, offset)
    query = db.query(FraudCase)
    if user.role == "REVIEWER":
        query = query.filter(FraudCase.assigned_reviewer_user_id == user.id)
    total = query.count()
    rows = query.order_by(FraudCase.created_at.desc()).offset(offset).limit(max(1, min(limit, 100))).all()
    appeals = {appeal.case_id: appeal.state for appeal in db.query(Appeal).filter(Appeal.case_id.in_([row.id for row in rows])).all()} if rows else {}
    return {"items": [{"id": row.id, "case_id": row.case_display_id, "state": row.state, "subject_type": row.subject_type, "subject_id": row.subject_id, "finding": row.finding_text if user.role == "ADMIN" or row.assigned_reviewer_user_id == user.id else None, "assigned_reviewer_user_id": row.assigned_reviewer_user_id, "appeal_state": appeals.get(row.id)} for row in rows], "total": total, "limit": max(1, min(limit, 100)), "offset": offset}


def get_case(db, case_id, user, require_assigned=True):
    row = db.get(FraudCase, case_id) or db.scalar(select(FraudCase).where(FraudCase.case_display_id == case_id))
    if not row or (require_assigned and user.role != "ADMIN" and row.assigned_reviewer_user_id != user.id):
        raise DomainError(403 if row else 404, "REGISTRY_RESTRICTED" if row else "NOT_FOUND", "Fraud case not found or restricted.")
    return row


@router.get("/fraud-cases/{case_id}")
def case_detail(case_id: str, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    row = get_case(db, case_id, user)
    report = db.get(FraudReport, row.report_id)
    appeal = db.query(Appeal).filter_by(case_id=row.id).first()
    return {"id": row.id, "case_id": row.case_display_id, "report_id": report.report_display_id, "state": row.state, "subject_type": row.subject_type, "subject_id": row.subject_id, "evidence_ids": load(row.evidence_json, []), "finding": row.finding_text, "reason": row.reason_text, "decision_history": [{"decision": row.state, "reason": row.reason_text, "decided_at": row.decided_at}] if row.decided_at else [], "appeal": {"appeal_id": appeal.appeal_display_id, "state": appeal.state, "grounds": appeal.grounds, "decision_reason": appeal.decision_reason} if appeal else None}


@router.post("/fraud-cases/{case_id}/appeal", status_code=201, dependencies=[Depends(csrf_required)])
def appeal(case_id: str, payload: AppealCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(FraudCase, case_id) or db.scalar(select(FraudCase).where(FraudCase.case_display_id == case_id))
    if not row or not affected_by_case(db, row, user):
        raise not_appealable()
    window_start = parse_iso(row.notified_at or row.decided_at)
    if row.state != "SUBSTANTIATED" or not window_start or utcnow() > window_start + timedelta(days=30):
        raise not_appealable()
    if db.query(Appeal).filter_by(case_id=row.id).first():
        raise not_appealable()
    result = submit_appeal(db, user, row, payload, request.state.request_id)
    return {"appeal_id": result.appeal_display_id, "id": result.id, "case_id": row.case_display_id, "state": result.state, "submitted_at": result.submitted_at}


@router.post("/fraud-cases/{case_id}/decision", dependencies=[Depends(csrf_required)])
def decide_case(case_id: str, payload: FraudDecision, request: Request, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    row = get_case(db, case_id, user)
    return fraud_decision(db, user, row, payload, request.state.request_id)
