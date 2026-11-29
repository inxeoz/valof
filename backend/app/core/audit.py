import hashlib
import json
import uuid

from sqlalchemy import text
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


_UPDATE_COUNTER = "UPDATE id_counters SET next_value = next_value + 1 WHERE name = :name"
_INSERT_COUNTER = "INSERT INTO id_counters (name, next_value) VALUES (:name, 1) ON CONFLICT (name) DO NOTHING"


def _next_counter_value(session: Session, name: str) -> int:
    params = {"name": name}
    if session.bind.dialect.name == "postgresql":
        row = session.execute(text(_UPDATE_COUNTER + " RETURNING next_value - 1"), params).first()
        if row is None:
            session.execute(text(_INSERT_COUNTER), params)
            row = session.execute(text(_UPDATE_COUNTER + " RETURNING next_value - 1"), params).first()
        return int(row[0])
    session.execute(text(_INSERT_COUNTER), params)
    session.execute(text(_UPDATE_COUNTER), params)
    return int(session.execute(text("SELECT next_value - 1 FROM id_counters WHERE name = :name"), params).scalar_one())


def next_display_id(session: Session, name: str, prefix: str) -> str:
    session.flush()
    value = _next_counter_value(session, name)
    return f"{prefix}-{utcnow().year}-{value:06d}"


def dump(value) -> str:
    return json.dumps(value, separators=(",", ":"), default=str)


def load(value: str | None, default=None):
    return json.loads(value) if value else default


EXTRACTION_RAW_REF_PREFIX = "raw_ref:"


def extraction_raw_ref(key: str) -> str:
    return EXTRACTION_RAW_REF_PREFIX + key


def parse_extraction_raw_ref(value: str | None) -> str | None:
    return value.removeprefix(EXTRACTION_RAW_REF_PREFIX) if value and value.startswith(EXTRACTION_RAW_REF_PREFIX) else None


def constant_time_equal(left: str, right: str) -> bool:
    import hmac
    return hmac.compare_digest(left, right)
