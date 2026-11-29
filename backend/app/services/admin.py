from sqlalchemy import select

from app.core.audit import audit
from app.core.errors import DomainError
from app.core.security import iso
from app.integrations.supabase_auth import supabase_auth
from app.models import Company, CompanyMembership, User


def ensure_supabase_user(email: str, password: str, full_name: str) -> str:
    existing = supabase_auth.find_user_by_email(email)
    if existing:
        supabase_auth.confirm_user(existing["id"])
        return existing["id"]
    return supabase_auth.create_confirmed_user(email, password, full_name)["id"]


def create_admin_user(db, actor, payload, request_id=None):
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise DomainError(409, "CONFLICT", "An account with this email already exists.")
    if payload.company_id and not db.get(Company, payload.company_id):
        raise DomainError(404, "NOT_FOUND", "Company not found.")
    membership_role = None
    if payload.role == "HR" and payload.company_id:
        membership_role = payload.membership_role
    elif "membership_role" in payload.model_fields_set:
        raise DomainError(400, "VALIDATION_FAILED", "membership_role requires an HR user with a Company.")
    supabase_id = ensure_supabase_user(payload.email, payload.password, payload.full_name)
    verified_at = iso()
    user = User(email=payload.email.lower(), supabase_auth_user_id=supabase_id, full_name=payload.full_name, role=payload.role, email_verified_at=verified_at)
    db.add(user)
    db.flush()
    if membership_role:
        db.add(CompanyMembership(user_id=user.id, company_id=payload.company_id, role=membership_role, approved_by_user_id=actor.id))
    audit(db, actor=actor, actor_type="ADMIN", action="USER_REGISTERED", subject_type="USER", subject_id=user.id, metadata={"company_id": payload.company_id, "membership_role": membership_role}, request_id=request_id)
    db.commit()
    return {
        "user_id": user.id,
        "email": user.email,
        "role": user.role,
        "company_id": payload.company_id if membership_role else None,
        "created_at": user.created_at,
        "email_verified_at": verified_at,
        "membership_role": membership_role,
    }


def patch_admin_user(db, actor, user_id, is_active, request_id=None):
    user = db.get(User, user_id)
    if not user:
        raise DomainError(404, "NOT_FOUND", "User not found.")
    if user.id == actor.id and not is_active:
        raise DomainError(400, "STATE_CONFLICT", "You cannot deactivate your own account.")
    user.is_active = is_active
    user.updated_at = iso()
    audit(db, actor=actor, actor_type="ADMIN", action="MEMBERSHIP_CHANGED", subject_type="USER", subject_id=user.id, metadata={"is_active": is_active}, request_id=request_id)
    db.commit()
    return {"user_id": user.id, "is_active": user.is_active}


def admin_config():
    from app.core.config import settings
    return {
        "session_ttl_minutes": settings.session_ttl_minutes,
        "verification_request_ttl_hours": settings.verification_request_ttl_hours,
        "verification_request_ttl_seconds": settings.verification_request_ttl_seconds,
        "compensation_grant_ttl_days": settings.compensation_grant_ttl_days,
        "upload_max_bytes": settings.upload_max_bytes,
        "http_timeouts": {"connect_seconds": settings.http_connect_timeout_seconds, "read_seconds": settings.http_read_timeout_seconds},
        "primary_model": settings.opencode_primary_model,
        "fallback_model": settings.opencode_fallback_model,
        "govapi_snapshot_dataset_id": settings.govapi_dataset_id,
    }
