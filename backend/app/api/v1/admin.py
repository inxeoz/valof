
from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.deps import admin_required, csrf_required, get_db, reviewer_required
from app.models import User
from app.schemas import AdminUserCreate, AdminUserPatch, Role
from app.services.admin import admin_config, create_admin_user, patch_admin_user
from app.services.review import audit_query, audit_response

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users")
def users(role: Role | None = None, is_active: bool | None = None, search: str | None = None, limit: int = 20, offset: int = 0, _user: User = Depends(admin_required), db: Session = Depends(get_db)):
    query = db.query(User)
    if role:
        query = query.filter(User.role == role)
    if is_active is not None:
        query = query.filter(User.is_active.is_(is_active))
    term = (search or "").strip().lower()
    if term:
        query = query.filter(or_(func.lower(User.email).contains(term, autoescape=True), func.lower(User.full_name).contains(term, autoescape=True)))
    effective_limit = max(1, min(limit, 100))
    effective_offset = max(0, offset)
    total = query.count()
    rows = query.order_by(User.created_at.desc()).offset(effective_offset).limit(effective_limit).all()
    items = [{
        "id": row.id, "email": row.email, "full_name": row.full_name, "role": row.role,
        "company_id": row.company_id, "is_active": row.is_active,
        "email_verified_at": row.email_verified_at, "created_at": row.created_at,
    } for row in rows]
    return {"items": items, "total": total, "limit": effective_limit, "offset": effective_offset}


@router.post("/users", status_code=201, dependencies=[Depends(csrf_required)])
def create_user(payload: AdminUserCreate, request: Request, user: User = Depends(admin_required), db: Session = Depends(get_db)):
    return create_admin_user(db, user, payload, request.state.request_id)


@router.patch("/users/{user_id}", dependencies=[Depends(csrf_required)])
def patch_user(user_id: str, payload: AdminUserPatch, request: Request, user: User = Depends(admin_required), db: Session = Depends(get_db)):
    return patch_admin_user(db, user, user_id, payload.is_active, request.state.request_id)


@router.get("/audit-logs")
def audit_logs(actor_user_id: str | None = None, action: str | None = None, subject_type: str | None = None, subject_id: str | None = None, limit: int = 20, offset: int = 0, user: User = Depends(reviewer_required), db: Session = Depends(get_db)):
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    rows, total = audit_query(db, user, assigned_only=True, limit=limit, offset=offset, actor_user_id=actor_user_id, action=action, subject_type=subject_type, subject_id=subject_id)
    return {"items": [audit_response(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/config")
def config(_user: User = Depends(admin_required)):
    return admin_config()
