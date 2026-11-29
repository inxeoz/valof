from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.core.audit import audit, load
from app.core.errors import DomainError
from app.models import FraudCase, FraudRegistryFinding, User

router = APIRouter(prefix="/admin", tags=["registry"])


@router.get("/registry-findings")
def registry_findings(
    request: Request,
    active: bool | None = None,
    case_id: str | None = None,
    limit: int = 20,
    offset: int = 0,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    effective_limit = max(1, min(limit, 100))
    effective_offset = max(0, offset)
    granted = user.role in {"REVIEWER", "ADMIN"}
    query = db.query(FraudRegistryFinding)
    if user.role == "REVIEWER":
        query = query.filter(FraudRegistryFinding.case_id.in_(select(FraudCase.id).where(FraudCase.assigned_reviewer_user_id == user.id)))
    if active is not None:
        query = query.filter(FraudRegistryFinding.active.is_(active))
    if case_id:
        query = query.filter(FraudRegistryFinding.case_id == case_id)
    total = query.count() if granted else 0
    rows = query.order_by(FraudRegistryFinding.created_at.desc()).offset(effective_offset).limit(effective_limit).all() if granted else []
    audit(
        db,
        actor=user,
        actor_type=user.role,
        action="REGISTRY_FINDINGS_ACCESSED",
        subject_type="FRAUD_REGISTRY",
        subject_id="LIST",
        metadata={"case_id": case_id, "active": active, "granted": granted, "returned": len(rows), "total": total},
        request_id=request.state.request_id,
    )
    db.commit()
    if not granted:
        raise DomainError(403, "AUTH_FORBIDDEN", "Reviewer access is required.")
    return {
        "items": [
            {
                "id": row.id,
                "case_id": row.case_id,
                "subject_type": row.subject_type,
                "subject_id": row.subject_id,
                "finding": row.finding,
                "evidence_references": load(row.evidence_references, []),
                "reviewer_user_id": row.reviewer_user_id,
                "reason": row.reason,
                "active": row.active,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "total": total,
        "limit": effective_limit,
        "offset": effective_offset,
    }
