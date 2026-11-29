from fastapi import APIRouter, Depends, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import csrf_required, current_user, get_db, reviewer_required
from app.core.audit import load
from app.core.errors import DomainError
from app.models import Appeal, FraudCase, FraudReport, Offer, ReviewFlag, User
from app.schemas import AppealCreate, FraudDecision, FraudReportCreate, ReviewDecision
from app.services.review import fraud_decision, review_decision, submit_appeal, submit_fraud_report

router = APIRouter(tags=["reviews"])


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


@router.get("/fraud-reports/mine")
def my_reports(limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = db.query(FraudReport).filter(FraudReport.reporter_user_id == user.id)
    total = query.count()
    rows = query.order_by(FraudReport.created_at.desc()).offset(offset).limit(max(1, min(limit, 100))).all()
    return {"items": [{"report_id": row.report_display_id, "id": row.id, "offer_id": row.offer_id, "subject_type": row.subject_type, "subject_id": row.subject_id, "state": row.state, "created_at": row.created_at} for row in rows], "total": total, "limit": max(1, min(limit, 100)), "offset": offset}


@router.get("/reviews")
def reviews(state: str | None = None, reason_code: str | None = None, limit: int = 20, offset: int = 0, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    query = db.query(ReviewFlag)
    if state:
        query = query.filter(ReviewFlag.state == state)
    if reason_code:
        query = query.filter(ReviewFlag.reason_code == reason_code)
    total = query.count()
    rows = query.order_by(ReviewFlag.created_at.desc()).offset(offset).limit(max(1, min(limit, 100))).all()
    return {"items": [{"id": row.id, "offer_id": row.offer_id, "offer_trust_id": db.get(Offer, row.offer_id).offer_trust_id, "reason_code": row.reason_code, "detail": row.detail, "state": row.state, "assignee": None, "current_statuses": {"authenticity": db.get(Offer, row.offer_id).authenticity_status, "lifecycle": db.get(Offer, row.offer_id).lifecycle_status}} for row in rows], "total": total, "limit": max(1, min(limit, 100)), "offset": offset}


@router.post("/reviews/{review_id}/decision", dependencies=[Depends(csrf_required)])
def decide_review(review_id: str, payload: ReviewDecision, request: Request, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    row = db.get(ReviewFlag, review_id)
    if not row:
        raise DomainError(404, "NOT_FOUND", "Review Flag not found.")
    return review_decision(db, user, row, payload, request.state.request_id)


@router.get("/fraud-cases")
def cases(limit: int = 20, offset: int = 0, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    query = db.query(FraudCase)
    if user.role == "REVIEWER":
        query = query.filter(or_(FraudCase.assigned_reviewer_user_id == user.id, FraudCase.assigned_reviewer_user_id.is_(None)))
    total = query.count()
    rows = query.order_by(FraudCase.created_at.desc()).offset(offset).limit(max(1, min(limit, 100))).all()
    return {"items": [{"id": row.id, "case_id": row.case_display_id, "state": row.state, "subject_type": row.subject_type, "subject_id": row.subject_id, "finding": row.finding_text, "assigned_reviewer_user_id": row.assigned_reviewer_user_id, "appeal_state": db.query(Appeal).filter_by(case_id=row.id).first().state if db.query(Appeal).filter_by(case_id=row.id).first() else None} for row in rows], "total": total, "limit": max(1, min(limit, 100)), "offset": offset}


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
    row = get_case(db, case_id, user, require_assigned=False)
    result = submit_appeal(db, user, row, payload, request.state.request_id)
    return {"appeal_id": result.appeal_display_id, "id": result.id, "case_id": row.case_display_id, "state": result.state, "submitted_at": result.submitted_at}


@router.post("/fraud-cases/{case_id}/decision", dependencies=[Depends(csrf_required)])
def decide_case(case_id: str, payload: FraudDecision, request: Request, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    row = get_case(db, case_id, user)
    return fraud_decision(db, user, row, payload, request.state.request_id)
