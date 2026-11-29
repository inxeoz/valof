import logging

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.security import iso
from app.models import CompanyMembership, Offer, OfferVersion, User
from app.models.base import new_id
from app.models.notifications import Notification

logger = logging.getLogger(__name__)

ROLE_HOME = {
    "CANDIDATE": "/candidate/offers",
    "HR": "/hr",
    "REVIEWER": "/reviewer/cases",
    "ADMIN": "/admin/audit",
}

ROUTE_TEMPLATES = {
    "CANDIDATE": {
        "offer": "/candidate/offers/{id}",
        "consent": "/candidate/consents/{id}",
        "case": "/candidate/reports/appeals/{id}",
        "report": "/candidate/reports",
    },
    "HR": {
        "offer": "/hr/offers/{id}",
        "request": "/hr/verification-requests/{id}",
        "consent": "/hr/consents",
        "report": "/hr",
    },
    "REVIEWER": {"case": "/reviewer/cases/{id}", "offer": "/reviewer/offers/{id}"},
    "ADMIN": {"audit": "/admin/audit"},
}


def app_link(user: User, resource: str, subject_id: str | None = None) -> str:
    template = ROUTE_TEMPLATES.get(user.role, {}).get(resource)
    if template is None:
        return ROLE_HOME.get(user.role, "/")
    return template.format(id=subject_id)


def event_key(event_type: str, domain_id: str) -> str:
    return f"{event_type}:{domain_id}"


def notification_response(row: Notification) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "body": row.body,
        "link": row.link,
        "event_type": row.event_type,
        "subject_id": row.subject_id,
        "read": row.read,
        "created_at": row.created_at,
    }


def company_hr_users(db: Session, company_id: str | None) -> list[User]:
    if not company_id:
        return []
    return list(
        db.query(User)
        .join(CompanyMembership, CompanyMembership.user_id == User.id)
        .filter(
            CompanyMembership.company_id == company_id,
            CompanyMembership.is_active.is_(True),
            User.is_active.is_(True),
            User.role == "HR",
        )
        .all()
    )


def offer_audience(db: Session, offer: Offer) -> list[User]:
    users = []
    candidate = db.get(User, offer.candidate_user_id)
    if candidate and candidate.is_active:
        users.append(candidate)
    for member in company_hr_users(db, offer.company_id):
        if member.id not in {item.id for item in users}:
            users.append(member)
    return users


def notify(
    db: Session,
    user: User,
    *,
    event_key: str,
    event_type: str,
    subject_id: str,
    title: str,
    body: str,
    link: str,
    offer_id: str | None = None,
    request_id: str | None = None,
    actor_type: str = "SYSTEM",
) -> Notification | None:
    if not user or not user.is_active:
        return None
    prefix = f"/{user.role.lower()}"
    if not (link == prefix or link.startswith(prefix + "/")):
        logger.warning(
            "Skipped notification with invalid link",
            extra={"request_id": request_id, "event_type": event_type},
        )
        return None
    dialect = db.bind.dialect.name
    if dialect == "sqlite":
        insert = sqlite_insert
    elif dialect == "postgresql":
        insert = pg_insert
    else:
        logger.error(
            "Skipped notification for unsupported database",
            extra={"request_id": request_id, "dialect": dialect},
        )
        return None
    values = {
        "id": new_id(),
        "user_id": user.id,
        "event_key": event_key,
        "event_type": event_type,
        "subject_id": subject_id,
        "title": title,
        "body": body,
        "link": link,
        "read": False,
        "created_at": iso(),
    }
    result = db.execute(
        insert(Notification).values(**values).on_conflict_do_nothing(index_elements=["user_id", "event_key"])
    )
    if result.rowcount != 1:
        return None
    row = db.scalar(select(Notification).where(Notification.user_id == user.id, Notification.event_key == event_key))
    audit(
        db,
        actor_type=actor_type,
        action="NOTIFICATION_CREATED",
        subject_type="NOTIFICATION",
        subject_id=row.id,
        offer_id=offer_id,
        metadata={"event_type": event_type, "subject_id": subject_id},
        request_id=request_id,
    )
    return row


def notify_users(db: Session, users: list[User], **kwargs) -> list[Notification]:
    created = []
    for user in users:
        row = notify(db, user, **kwargs)
        if row:
            created.append(row)
    return created


def latest_offer_version_id(db: Session, offer: Offer) -> str:
    db.flush()
    version = db.scalar(
        select(OfferVersion.id)
        .where(OfferVersion.offer_id == offer.id)
        .order_by(OfferVersion.version_no.desc())
    )
    return version or offer.id


def on_offer_submitted(db: Session, offer: Offer, request_id: str | None = None) -> list[Notification]:
    key = event_key("OFFER_SUBMITTED", latest_offer_version_id(db, offer))
    created = []
    for user in offer_audience(db, offer):
        created.extend(
            notify_users(
                db,
                [user],
                event_key=f"{key}:{user.role}",
                event_type="OFFER_SUBMITTED",
                subject_id=offer.id,
                title="Offer submitted",
                body=f"Offer {offer.offer_trust_id} was submitted for verification.",
                link=app_link(user, "offer", offer.id),
                offer_id=offer.id,
                request_id=request_id,
            )
        )
    return created


def on_evidence_status_changed(db: Session, offer: Offer, job_id: str, request_id: str | None = None) -> list[Notification]:
    body = f"New evidence was recorded for offer {offer.offer_trust_id}. Authenticity status: {offer.authenticity_status}."
    created = []
    for user in offer_audience(db, offer):
        created.extend(
            notify_users(
                db,
                [user],
                event_key=event_key("EVIDENCE_STATUS_CHANGED", f"{job_id}:{user.role}"),
                event_type="EVIDENCE_STATUS_CHANGED",
                subject_id=offer.id,
                title="Verification evidence updated",
                body=body,
                link=app_link(user, "offer", offer.id),
                offer_id=offer.id,
                request_id=request_id,
            )
        )
    return created


def on_verification_outcome(db: Session, offer: Offer, outcome: str, domain_id: str, request_id: str | None = None) -> list[Notification]:
    created = []
    body = f"Verification outcome for offer {offer.offer_trust_id}: {outcome}."
    for user in offer_audience(db, offer):
        created.extend(
            notify_users(
                db,
                [user],
                event_key=event_key("VERIFICATION_OUTCOME", f"{domain_id}:{user.role}"),
                event_type="VERIFICATION_OUTCOME",
                subject_id=offer.id,
                title="Verification outcome",
                body=body,
                link=app_link(user, "offer", offer.id),
                offer_id=offer.id,
                request_id=request_id,
            )
        )
    return created


def on_verification_request_received(db: Session, row, offer: Offer, request_id: str | None = None) -> list[Notification]:
    users = company_hr_users(db, row.company_id)
    return notify_users(
        db,
        users,
        event_key=event_key("VERIFICATION_REQUEST_RECEIVED", row.id),
        event_type="VERIFICATION_REQUEST_RECEIVED",
        subject_id=row.id,
        title="Verification request received",
        body=f"Offer {offer.offer_trust_id} has a verification request that needs attention.",
        link=app_link(users[0], "request", row.id) if users else "/hr",
        offer_id=offer.id,
        request_id=request_id,
    ) if users else []


def on_verification_request_answered(db: Session, row, offer: Offer, request_id: str | None = None) -> list[Notification]:
    user = db.get(User, row.created_by_user_id)
    if not user or not user.is_active:
        return []
    return notify_users(
        db,
        [user],
        event_key=event_key("VERIFICATION_REQUEST_ANSWERED", row.id),
        event_type="VERIFICATION_REQUEST_ANSWERED",
        subject_id=row.id,
        title="Verification request answered",
        body=f"The verification request for offer {offer.offer_trust_id} has been answered.",
        link=app_link(user, "offer", offer.id),
        offer_id=offer.id,
        request_id=request_id,
    )


def on_consent_event(db: Session, consent, event_type: str, request_id: str | None = None) -> list[Notification]:
    if event_type == "CONSENT_REQUEST_RECEIVED":
        users = [db.get(User, consent.candidate_user_id)]
        title, body = "Consent request received", "A company asked for your Consent to verify an offer."
    else:
        users = [db.get(User, consent.requester_user_id)]
        title = "Consent decision recorded" if event_type == "CONSENT_DECIDED" else "Consent revoked"
        body = "A Consent decision was recorded." if event_type == "CONSENT_DECIDED" else "An approved Consent was revoked."
    users = [user for user in users if user and user.is_active]
    created = []
    for user in users:
        resource = "consent"
        subject = consent.id if user.role == "CANDIDATE" else None
        created.extend(
            notify_users(
                db,
                [user],
                event_key=event_key(event_type, f"{consent.id}:{user.role}"),
                event_type=event_type,
                subject_id=consent.id,
                title=title,
                body=body,
                link=app_link(user, resource, subject),
                offer_id=consent.offer_id,
                request_id=request_id,
            )
        )
    return created


def on_lifecycle_changed(db: Session, offer: Offer, status: str, domain_id: str, request_id: str | None = None) -> list[Notification]:
    created = []
    body = f"Offer {offer.offer_trust_id} is now {status}."
    for user in offer_audience(db, offer):
        created.extend(
            notify_users(
                db,
                [user],
                event_key=event_key("LIFECYCLE_CHANGED", f"{domain_id}:{user.role}"),
                event_type="LIFECYCLE_CHANGED",
                subject_id=offer.id,
                title="Offer lifecycle changed",
                body=body,
                link=app_link(user, "offer", offer.id),
                offer_id=offer.id,
                request_id=request_id,
            )
        )
    return created


def affected_users(db: Session, case, offer: Offer | None) -> list[User]:
    if offer:
        return offer_audience(db, offer)
    user = db.get(User, case.subject_id) if case.subject_type in {"CANDIDATE", "HR_USER"} else None
    if user and user.is_active and user.role in {"CANDIDATE", "HR"}:
        return [user]
    if case.subject_type == "COMPANY":
        return company_hr_users(db, case.subject_id)
    return []


def on_fraud_report_state_changed(db: Session, report, offer: Offer | None, state: str, domain_id: str, request_id: str | None = None) -> list[Notification]:
    user = db.get(User, report.reporter_user_id)
    if not user or not user.is_active:
        return []
    resource = "report" if user.role in {"CANDIDATE", "HR"} else "case"
    subject = report.id if resource == "report" else None
    return notify_users(
        db,
        [user],
        event_key=event_key("FRAUD_REPORT_STATE_CHANGED", f"{domain_id}:{user.id}"),
        event_type="FRAUD_REPORT_STATE_CHANGED",
        subject_id=report.id,
        title="Fraud report updated",
        body=f"Your fraud report is now {state}.",
        link=app_link(user, resource, subject),
        offer_id=offer.id if offer else None,
        request_id=request_id,
    )


def on_registry_finding(db: Session, case, offer: Offer | None, domain_id: str, request_id: str | None = None) -> list[Notification]:
    created = []
    body = f"A fraud finding was recorded in case {case.case_display_id}. You can appeal from your workspace."
    for user in affected_users(db, case, offer):
        resource = "case" if user.role == "CANDIDATE" else "offer"
        subject = case.id if resource == "case" else offer.id if offer else None
        created.extend(
            notify_users(
                db,
                [user],
                event_key=event_key("REGISTRY_FINDING", f"{domain_id}:{user.id}"),
                event_type="REGISTRY_FINDING",
                subject_id=case.id,
                title="Fraud finding recorded",
                body=body,
                link=app_link(user, resource, subject),
                offer_id=offer.id if offer else None,
                request_id=request_id,
            )
        )
    return created


def on_appeal_state_changed(db: Session, appeal, case, offer: Offer | None, state: str, domain_id: str, request_id: str | None = None) -> list[Notification]:
    user = db.get(User, appeal.appellant_user_id)
    if not user or not user.is_active:
        return []
    resource = "case" if user.role == "CANDIDATE" else "offer"
    subject = case.id if resource == "case" else offer.id if offer else None
    return notify_users(
        db,
        [user],
        event_key=event_key("APPEAL_STATE_CHANGED", f"{domain_id}:{user.id}"),
        event_type="APPEAL_STATE_CHANGED",
        subject_id=appeal.id,
        title="Appeal updated",
        body=f"Your appeal is now {state}.",
        link=app_link(user, resource, subject),
        offer_id=offer.id if offer else None,
        request_id=request_id,
    )


def on_review_decision(db: Session, offer: Offer, decision: str, domain_id: str, request_id: str | None = None) -> list[Notification]:
    created = []
    body = f"A review decision was recorded for offer {offer.offer_trust_id}."
    for user in offer_audience(db, offer):
        created.extend(
            notify_users(
                db,
                [user],
                event_key=event_key("REVIEW_DECISION", f"{domain_id}:{user.role}"),
                event_type="REVIEW_DECISION",
                subject_id=offer.id,
                title="Review decision recorded",
                body=body,
                link=app_link(user, "offer", offer.id),
                offer_id=offer.id,
                request_id=request_id,
            )
        )
    return created
