"""Your notifications (Phase 9b, part 3): the list, how many are unread, marking them read, and the e-mail switch."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Notification, User
from ..schemas import NotificationPage, NotificationSettings, ReadIn, UnreadOut
from ..security import current_user

router = APIRouter(prefix="/me/notifications", tags=["notifications"])


def unread_count(db: Session, user: User) -> int:
    return db.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    )


@router.get("", response_model=NotificationPage)
def my_notifications(
    before: Annotated[int | None, Query(description="Only those older than this id (the previous page's last)")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Newest first, a page at a time."""
    q = select(Notification).where(Notification.user_id == user.id)
    if before is not None:
        q = q.where(Notification.id < before)
    rows = db.scalars(q.order_by(Notification.id.desc()).limit(limit + 1)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": rows, "unread": unread_count(db, user), "next_before": rows[-1].id if more else None}


@router.get("/unread", response_model=UnreadOut)
def unread(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What the bell shows. The app asks every half minute while it is open, so this is two small queries."""
    latest = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .order_by(Notification.id.desc())
        .limit(1)
    ).first()
    return {"unread": unread_count(db, user) if latest else 0, "latest": latest}


@router.post("/read", response_model=UnreadOut)
def mark_read(body: ReadIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Marks everything up to the newest one the person has seen. One that arrived since stays unread."""
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.id <= body.up_to, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    db.commit()
    return unread(user, db)


@router.put("/settings", response_model=NotificationSettings)
def settings(body: NotificationSettings, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """E-mail a copy of the notifications about things that happen while away (a collector is coming, a new job)."""
    user.email_notifications = body.email
    db.commit()
    return {"email": user.email_notifications}
