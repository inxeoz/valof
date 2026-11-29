import time
from collections import defaultdict, deque

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.errors import DomainError, error_response, normalize_request_id
from app.core.security import csrf_valid, decode_session_token
from app.models import SessionRevocation, User


class RateLimiter:
    """In-process limiter keyed by the socket peer address.

    Callers pass ``request.client.host`` only. An untrusted X-Forwarded-For
    header is never used to select a bucket, so a client cannot rotate keys
    by spoofing proxy headers. Keys with no recent requests are pruned.
    """

    def __init__(self):
        self.requests = defaultdict(deque)

    def check(self, key: str):
        now = time.monotonic()
        queue = self.requests.get(key)
        if queue is not None:
            while queue and queue[0] <= now - 60:
                queue.popleft()
            if not queue:
                del self.requests[key]
                queue = None
        if queue is None:
            queue = deque()
            self.requests[key] = queue
        if len(queue) >= settings.rate_limit_per_minute:
            raise DomainError(429, "RATE_LIMITED", "Too many requests. Try again later.")
        queue.append(now)


rate_limiter = RateLimiter()


async def request_context(request: Request, call_next=None):
    request.state.request_id = normalize_request_id(request.headers.get("X-Request-ID"))
    try:
        rate_limiter.check(request.client.host if request.client else "unknown")
    except DomainError as error:
        return error_response(request, error.status, error.code, error.message)
    if call_next is not None:
        return await call_next(request)


def get_csrf_public(request: Request):
    if not csrf_valid(request.headers.get("X-CSRF-Token"), request.cookies.get("ot_csrf"), "public"):
        raise DomainError(403, "CSRF_FAILED", "A valid CSRF token is required.")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get("ot_session")
    if not token:
        raise DomainError(401, "AUTH_UNAUTHORIZED", "Sign in to continue.")
    try:
        claims = decode_session_token(token)
    except Exception as error:
        raise DomainError(401, "AUTH_UNAUTHORIZED", "Your session has expired. Sign in again.") from error
    if db.get(SessionRevocation, claims["jti"]):
        raise DomainError(401, "AUTH_UNAUTHORIZED", "Your session has expired. Sign in again.")
    user = db.get(User, claims["sub"])
    if not user or not user.is_active or user.role != claims["role"]:
        raise DomainError(401, "AUTH_UNAUTHORIZED", "Your session is no longer valid.")
    request.state.actor = user
    request.state.session_claims = claims
    return user


def csrf_required(request: Request, _user: User = Depends(current_user)):
    if not csrf_valid(request.headers.get("X-CSRF-Token"), request.cookies.get("ot_csrf"), request.state.session_claims["jti"]):
        raise DomainError(403, "CSRF_FAILED", "A valid CSRF token is required.")


def candidate_required(user: User = Depends(current_user)) -> User:
    if user.role != "CANDIDATE":
        raise DomainError(403, "AUTH_FORBIDDEN", "Candidate access is required.")
    return user


def admin_required(user: User = Depends(current_user)) -> User:
    if user.role != "ADMIN":
        raise DomainError(403, "AUTH_FORBIDDEN", "Administrator access is required.")
    return user


def reviewer_required(user: User = Depends(current_user)) -> User:
    if user.role not in {"REVIEWER", "ADMIN"}:
        raise DomainError(403, "AUTH_FORBIDDEN", "Reviewer access is required.")
    return user


def active_membership(db: Session, user: User, company_id: str, roles: set[str] | None = None):
    membership = next((item for item in user.memberships if item.company_id == company_id and item.is_active), None)
    if not membership or (roles and membership.role not in roles):
        raise DomainError(403, "AUTH_FORBIDDEN", "You do not have access to this Company.")
    return membership


def offer_visible(db: Session, user: User, offer_id: str):
    from app.models import FraudCase, FraudReport, Offer
    offer = db.get(Offer, offer_id)
    if not offer:
        raise DomainError(404, "NOT_FOUND", "Offer not found.")
    allowed = user.role == "ADMIN" or (user.role == "CANDIDATE" and offer.candidate_user_id == user.id)
    if user.role == "HR" and offer.company_id:
        allowed = any(item.company_id == offer.company_id and item.is_active for item in user.memberships)
    if user.role == "REVIEWER":
        cases = db.query(FraudCase).filter_by(assigned_reviewer_user_id=user.id).all()
        for case in cases:
            report = db.get(FraudReport, case.report_id) if case.report_id else None
            if report and report.offer_id == offer_id:
                allowed = True
                break
    if not allowed:
        raise DomainError(404, "NOT_FOUND", "Offer not found.")
    return offer
