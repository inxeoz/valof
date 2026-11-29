from fastapi import APIRouter, Depends, Request
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import admin_required, csrf_required, current_user, get_db
from app.core.errors import DomainError
from app.models import Company, CompanyMembership, Offer, User
from app.rules.serializers import company_response, membership_response, offer_list_item
from app.schemas import CompanyCreate, CompanyPatch, MemberCreate, MemberPatch
from app.services.domain import add_member, create_company, patch_company, patch_member
from app.services.review import audit_query, audit_response

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("")
def list_companies(search: str | None = None, legal_name: str | None = None, cin: str | None = None, limit: int = 20, offset: int = 0, _user: User = Depends(admin_required), db: Session = Depends(get_db)):
    query = db.query(Company)
    term = (search or "").strip().lower()
    if term:
        query = query.filter(or_(
            func.lower(Company.legal_name).contains(term, autoescape=True),
            func.lower(Company.brand_name).contains(term, autoescape=True),
            func.lower(Company.cin).contains(term, autoescape=True),
        ))
    if legal_name:
        query = query.filter(func.lower(Company.legal_name).contains(legal_name.strip().lower(), autoescape=True))
    if cin:
        query = query.filter(func.lower(Company.cin).contains(cin.strip().lower(), autoescape=True))
    effective_limit = max(1, min(limit, 100))
    effective_offset = max(0, offset)
    total = query.count()
    rows = query.order_by(Company.created_at.desc()).offset(effective_offset).limit(effective_limit).all()
    counts = {}
    if rows:
        counts = {
            row[0]: (int(row[1]), int(row[2] or 0))
            for row in db.query(
                CompanyMembership.company_id,
                func.count(CompanyMembership.id),
                func.sum(case((CompanyMembership.is_active.is_(True), 1), else_=0)),
            ).filter(CompanyMembership.company_id.in_([row.id for row in rows])).group_by(CompanyMembership.company_id).all()
        }
    items = []
    for row in rows:
        item = company_response(row)
        item["membership_count"], item["active_membership_count"] = counts.get(row.id, (0, 0))
        items.append(item)
    return {"items": items, "total": total, "limit": effective_limit, "offset": effective_offset}


def company_access(db, user, company_id, admin=False):
    company = db.get(Company, company_id)
    if not company:
        raise DomainError(404, "NOT_FOUND", "Company not found.")
    if user.role != "ADMIN":
        membership = next((item for item in user.memberships if item.company_id == company_id and item.is_active and (not admin or item.role == "COMPANY_ADMIN")), None)
        if not membership:
            raise DomainError(404, "NOT_FOUND", "Company not found.")
    return company


@router.post("", status_code=201, dependencies=[Depends(csrf_required)])
def create(payload: CompanyCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role not in {"ADMIN", "HR"}:
        raise DomainError(403, "AUTH_FORBIDDEN", "Admin or HR access is required.")
    return company_response(create_company(db, user, payload, request.state.request_id))


@router.get("/{company_id}")
def detail(company_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return company_response(company_access(db, user, company_id))


@router.patch("/{company_id}", dependencies=[Depends(csrf_required)])
def patch(company_id: str, payload: CompanyPatch, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return company_response(patch_company(db, user, company_id, payload, request.state.request_id))


@router.post("/{company_id}/members", status_code=201, dependencies=[Depends(csrf_required)])
def add_company_member(company_id: str, payload: MemberCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return membership_response(add_member(db, user, company_id, payload, request.state.request_id))


@router.get("/{company_id}/members")
def members(company_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    company_access(db, user, company_id)
    rows = db.scalars(select(CompanyMembership).where(CompanyMembership.company_id == company_id)).all()
    return {"items": [{"user_id": row.user_id, "email": row.user.email, "full_name": row.user.full_name, "role": row.role, "is_active": row.is_active} for row in rows], "total": len(rows), "limit": len(rows) or 20, "offset": 0}


@router.patch("/{company_id}/members/{user_id}", dependencies=[Depends(csrf_required)])
def patch_company_member(company_id: str, user_id: str, payload: MemberPatch, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return membership_response(patch_member(db, user, company_id, user_id, payload, request.state.request_id))


@router.get("/{company_id}/offers")
def company_offers(company_id: str, authenticity_status: str | None = None, lifecycle_status: str | None = None, limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    company_access(db, user, company_id)
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    query = db.query(Offer).filter(Offer.company_id == company_id)
    if authenticity_status:
        query = query.filter(Offer.authenticity_status == authenticity_status)
    if lifecycle_status:
        query = query.filter(Offer.lifecycle_status == lifecycle_status)
    total = query.count()
    rows = query.order_by(Offer.created_at.desc()).offset(offset).limit(limit).all()
    items = []
    for offer in rows:
        item = offer_list_item(offer)
        candidate = db.get(User, offer.candidate_user_id)
        item["candidate_name"] = candidate.full_name if candidate else offer.candidate_full_name_submitted
        item["issued_at"] = offer.created_at
        items.append(item)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{company_id}/audit-logs")
def company_audit(company_id: str, limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    company_access(db, user, company_id)
    limit = max(1, min(limit, 100))
    rows, total = audit_query(db, user, company_id=company_id, limit=limit, offset=offset)
    return {"items": [audit_response(row) for row in rows], "total": total, "limit": limit, "offset": offset}
