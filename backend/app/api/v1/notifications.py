from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import csrf_required, current_user, get_db
from app.core.errors import DomainError
from app.models import User
from app.models.notifications import Notification
from app.services.notifications import notification_response

router = APIRouter(tags=["notifications"])


class NotificationReadPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    read: bool


@router.get("/notifications")
def inbox(limit: int = 20, offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    query = select(Notification).where(Notification.user_id == user.id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Notification.created_at.desc(), Notification.id).limit(limit).offset(offset)).all()
    return {"items": [notification_response(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.patch("/notifications/{notification_id}/read", dependencies=[Depends(csrf_required)])
def set_read(
    notification_id: str,
    payload: NotificationReadPatch,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    row = db.get(Notification, notification_id)
    if not row or row.user_id != user.id:
        raise DomainError(404, "NOT_FOUND", "Notification not found.")
    row.read = payload.read
    db.commit()
    return {"id": row.id, "read": row.read}
