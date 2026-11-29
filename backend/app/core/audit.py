import hashlib
import json
import uuid

from sqlalchemy.orm import Session

from app.models import AuditLog

from .security import iso, utcnow


def audit(
    session: Session,
    *,
    actor=None,
    actor_type: str = "SYSTEM",
    action: str,
    subject_type: str,
    subject_id: str,
    offer_id: str | None = None,
    metadata: dict | None = None,
    reason: str | None = None,
    request_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
):
    row = AuditLog(
        id=str(uuid.uuid4()),
        actor_user_id=actor.id if actor else None,
        actor_type=actor_type,
        action=action,
        subject_type=subject_type,
        subject_id=subject_id,
        offer_id=offer_id,
        metadata_json=json.dumps(metadata or {}, separators=(",", ":")),
        reason=reason,
        occurred_at=iso(),
        request_id=request_id or str(uuid.uuid4()),
        ip_hash=hashlib.sha256(ip.encode()).hexdigest() if ip else None,
        user_agent_hash=hashlib.sha256(user_agent.encode()).hexdigest() if user_agent else None,
    )
    session.add(row)
    return row


def next_display_id(session: Session, name: str, prefix: str) -> str:
    counter = session.get(IdCounterLike(name), name)
    if counter is None:
        from app.models import IdCounter
        counter = IdCounter(name=name, next_value=1)
        session.add(counter)
    value = counter.next_value
    counter.next_value = value + 1
    return f"{prefix}-{utcnow().year}-{value:06d}"


def IdCounterLike(name):
    from app.models import IdCounter
    return IdCounter


def dump(value) -> str:
    return json.dumps(value, separators=(",", ":"), default=str)


def load(value: str | None, default=None):
    return json.loads(value) if value else default


def constant_time_equal(left: str, right: str) -> bool:
    import hmac
    return hmac.compare_digest(left, right)
