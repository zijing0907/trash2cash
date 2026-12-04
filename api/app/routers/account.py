"""Residents: member card, points history, rewards. Public: the bins and the drop-off points."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import accounts
from ..db import get_db
from ..errors import api_error
from ..impact import impact
from ..models import Deposit, DropPoint, LedgerEntry, LedgerReason, Redemption, Reward, Stream, User
from ..points import balance, redeem
from ..schemas import (
    CardOut,
    ConfirmIn,
    DropPointOut,
    ImpactOut,
    LedgerItem,
    LineOut,
    PointsPage,
    RedemptionOut,
    RewardOut,
    StreamOut,
)
from ..security import clear_session_cookie, current_user, verify_password

router = APIRouter(tags=["points"])


def redemption_out(r: Redemption) -> dict:
    return {
        "id": r.id,
        "reward_name": r.reward.name,
        "cost_points": r.cost_points,
        "code": r.code,
        "created_at": r.created_at,
        "used_at": r.used_at,
    }


@router.get("/streams", response_model=list[StreamOut])
def streams(db: Session = Depends(get_db)):
    return db.scalars(select(Stream).order_by(Stream.sort)).all()


@router.get("/points", response_model=list[DropPointOut])
def drop_points(db: Session = Depends(get_db)):
    """Where residents can hand in recycling, and which bins each place holds."""
    rows = db.scalars(
        select(DropPoint).where(DropPoint.active).options(selectinload(DropPoint.containers)).order_by(DropPoint.name)
    ).all()
    return [
        {**{k: getattr(p, k) for k in ("id", "name", "address", "lat", "lng", "is_demo")},
         "streams": [c.stream_key for c in p.containers]}
        for p in rows
    ]  # fmt: skip


@router.get("/me/card", response_model=CardOut)
def my_card(user: User = Depends(current_user), db: Session = Depends(get_db)):
    since = datetime.now(UTC) - timedelta(days=7)
    earned = db.scalar(
        select(func.coalesce(func.sum(LedgerEntry.delta), 0)).where(
            LedgerEntry.user_id == user.id, LedgerEntry.reason == LedgerReason.deposit, LedgerEntry.created_at >= since
        )
    )
    return {"display_name": user.display_name, "member_code": user.member_code, "balance": balance(db, user.id),
            "week_points": int(earned)}  # fmt: skip


@router.get("/me/impact", response_model=ImpactOut)
def my_impact(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What the resident has handed in, by bin, and the milestones it has reached (weighed deposits only)."""
    return impact(db, user.id)


@router.get("/me/points", response_model=PointsPage)
def my_points(
    before: Annotated[int | None, Query(description="Only entries older than this id")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """The balance and every change to it, newest first: deposits (with what was weighed) and rewards."""
    q = select(LedgerEntry).where(LedgerEntry.user_id == user.id)
    if before is not None:
        q = q.where(LedgerEntry.id < before)
    rows = db.scalars(q.order_by(LedgerEntry.id.desc()).limit(limit + 1)).all()
    page = rows[:limit]
    dep_ids = [e.deposit_id for e in page if e.deposit_id]
    red_ids = [e.redemption_id for e in page if e.redemption_id]
    deps = {
        d.id: d
        for d in db.scalars(
            select(Deposit)
            .where(Deposit.id.in_(dep_ids))
            .options(selectinload(Deposit.lines), selectinload(Deposit.point))
        )
    }
    reds = {
        r.id: r
        for r in db.scalars(
            select(Redemption).where(Redemption.id.in_(red_ids)).options(selectinload(Redemption.reward))
        )
    }
    items = []
    for e in page:
        item = LedgerItem(id=e.id, delta=e.delta, reason=e.reason.value, created_at=e.created_at)
        if e.deposit_id in deps:
            d = deps[e.deposit_id]
            item.point_name = d.point.name if d.point else "Home pickup"
            item.lines = [LineOut(stream_key=ln.stream_key, weight_g=ln.weight_g, points=ln.points) for ln in d.lines]
        if e.redemption_id in reds:
            item.reward_name = reds[e.redemption_id].reward.name
        items.append(item)
    return {"balance": balance(db, user.id), "items": items, "next_before": page[-1].id if len(rows) > limit else None}


@router.get("/rewards", response_model=list[RewardOut])
def rewards(db: Session = Depends(get_db)):
    return db.scalars(select(Reward).where(Reward.active).order_by(Reward.cost_points)).all()


@router.post("/rewards/{reward_id}/redeem", response_model=RedemptionOut, status_code=201)
def redeem_reward(reward_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    red = redeem(db, user=user, reward_id=reward_id)
    db.refresh(red, ["reward"])
    return redemption_out(red)


@router.get("/me/redemptions", response_model=list[RedemptionOut])
def my_redemptions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Redemption)
        .where(Redemption.user_id == user.id)
        .options(selectinload(Redemption.reward))
        .order_by(Redemption.created_at.desc())
    ).all()
    return [redemption_out(r) for r in rows]


@router.get("/me/export", response_class=Response, responses={200: {"content": {"application/zip": {}}}})
def export_my_data(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Everything stored about the logged-in person, as a zip of CSV files and their photos (PDPA access)."""
    now = datetime.now(UTC)
    data = accounts.export_zip(db, user, request.app.state.settings.media_dir, now)
    name = f"my-trash2cash-data-{now:%Y%m%d}.zip"
    headers = {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"}
    return Response(data, media_type="application/zip", headers=headers)


@router.post("/me/delete", status_code=204)
def delete_me(
    body: ConfirmIn, request: Request, response: Response, user: User = Depends(current_user),
    db: Session = Depends(get_db),
):  # fmt: skip
    """Deletes the account: photos removed, open home pickups cancelled, the account anonymised (accounts.py).
    Asks for the password, so a borrowed phone left logged in cannot do it."""
    if not verify_password(user.password_hash, body.password):
        raise api_error(400, "wrong_password", "That password is not right.")
    accounts.delete_account(db, user, request.app.state.settings.media_dir, datetime.now(UTC))
    db.commit()
    clear_session_cookie(response, request)
