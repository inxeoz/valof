from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import candidate_required, csrf_required, current_user, get_csrf_public
from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_csrf_token, create_session_token
from app.models import CandidateProfile, User
from app.schemas import LoginRequest, ProfilePatch, RegisterRequest
from app.services.domain import login, logout, register_candidate, update_profile
from app.services.review import audit_query, audit_response

router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(tags=["identity"])
SESSION_COOKIE = "ot_session"
CSRF_COOKIE = "ot_csrf"


def set_auth_cookies(response: Response, token: str, csrf: str, max_age: int):
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=settings.cookie_secure, samesite=settings.cookie_samesite, path="/", max_age=max_age)
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, secure=settings.cookie_secure, samesite=settings.cookie_samesite, path="/", max_age=max_age)
    response.headers["X-CSRF-Token"] = csrf


@router.get("/csrf")
def csrf(response: Response):
    token = create_csrf_token("public")
    response.set_cookie(CSRF_COOKIE, token, httponly=False, secure=settings.cookie_secure, samesite=settings.cookie_samesite, path="/", max_age=settings.csrf_ttl_minutes * 60)
    response.headers["X-CSRF-Token"] = token
    return {"csrf_token": token}


@router.post("/register/candidate", status_code=201, dependencies=[Depends(get_csrf_public)])
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    user = register_candidate(db, payload, request.state.request_id)
    if user.email_verified_at:
        token, csrf, _expires = create_session_token(user)
        set_auth_cookies(response, token, csrf, settings.session_ttl_minutes * 60)
    return {"user_id": user.id, "email": user.email, "role": user.role, "created_at": user.created_at}


@router.post("/login", dependencies=[Depends(get_csrf_public)])
def sign_in(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    user, token, csrf, expires = login(db, payload, request.state.request_id, request.client.host if request.client else None)
    set_auth_cookies(response, token, csrf, __import__("app.core.config", fromlist=["settings"]).settings.session_ttl_minutes * 60)
    return {"user_id": user.id, "email": user.email, "role": user.role, "company_id": user.company_id, "memberships": [{"company_id": item.company_id, "role": item.role, "is_active": item.is_active} for item in user.memberships], "workspace": "/candidate/offers" if user.role == "CANDIDATE" else "/hr" if user.role == "HR" else "/admin" if user.role == "ADMIN" else "/reviews"}


@router.post("/logout", status_code=204, dependencies=[Depends(csrf_required)])
def sign_out(request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    logout(db, user, request.state.session_claims, request.state.request_id)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    response.status_code = 204
    return response


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "role": user.role, "full_name": user.full_name, "company_id": user.company_id, "memberships": [{"company_id": item.company_id, "role": item.role, "is_active": item.is_active} for item in user.memberships], "is_active": user.is_active}


@router.get("/me/profile")
def profile(user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    row = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    return {"user_id": user.id, "full_name": user.full_name, "phone": user.phone or (row.phone if row else None), "location": user.location or (row.location if row else None), "email_verified": bool(user.email_verified_at)}


@router.patch("/me/profile", dependencies=[Depends(csrf_required)])
def patch_profile(payload: ProfilePatch, request: Request, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    return update_profile(db, user, payload, request.state.request_id)


@router.get("/me/audit-logs")
def my_audit(limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limit = max(1, min(limit, 100))
    company_id = user.company_id if user.role == "HR" else None
    actor_user_id = user.id if user.role == "HR" and not company_id else None
    rows, total = audit_query(db, user, company_id=company_id, actor_user_id=actor_user_id, limit=limit, offset=offset)
    return {"items": [audit_response(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@me_router.get("/me/profile")
def profile_alias(user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    return profile(user, db)


@me_router.patch("/me/profile", dependencies=[Depends(csrf_required)])
def profile_patch_alias(payload: ProfilePatch, request: Request, user: User = Depends(candidate_required), db: Session = Depends(get_db)):
    return patch_profile(payload, request, user, db)


@me_router.get("/me/audit-logs")
def audit_alias(limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return my_audit(limit, offset, user, db)
