"""A resident's own impact (Phase 9b): what they have handed in, by bin, and the milestones it has reached.

Everything here is computed from weighed deposits only (drop-off counters and home pickups), the same rows that
earn points, so a milestone can never come from a photo or a guess. Nothing is stored: the numbers and the day
each milestone was reached are read back from the deposits every time, so they cannot drift from the ledger.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Deposit, DepositLine, Stream


@dataclass(frozen=True)
class Milestone:
    key: str
    title: str
    detail: str
    kind: str  # "deposits", "grams" or "bins"
    goal: int


# In the order a resident reaches them, roughly. Weights are in grams, like every weight in the database.
MILESTONES: tuple[Milestone, ...] = (
    Milestone("first_drop", "First drop-off", "Handed in your first weighed recycling.", "deposits", 1),
    Milestone("kg_10", "10 kg", "10 kg of sorted recycling, weighed and counted.", "grams", 10_000),
    Milestone("three_bins", "Three bins", "Sorted into three different bins.", "bins", 3),
    Milestone("ten_drops", "Regular", "Ten drop-offs.", "deposits", 10),
    Milestone("kg_50", "50 kg", "50 kg of sorted recycling, weighed and counted.", "grams", 50_000),
    Milestone("kg_100", "100 kg", "100 kg: about a tenth of a tonne kept out of landfill.", "grams", 100_000),
)


def milestone(key: str) -> Milestone:
    return next(m for m in MILESTONES if m.key == key)


def streams_out(db: Session, by_stream: dict[str, int]) -> list[dict]:
    """Grams per bin as a list, heaviest first, each with the bin's name."""
    names = dict(db.execute(select(Stream.key, Stream.name)).all())
    sort = dict(db.execute(select(Stream.key, Stream.sort)).all())
    ordered = sorted(by_stream.items(), key=lambda kv: (-kv[1], sort.get(kv[0], 99)))
    return [{"stream_key": k, "stream_name": names.get(k, k), "weight_g": g} for k, g in ordered]


def weighed_totals(db: Session, user_id: int, start: datetime | None = None, end: datetime | None = None) -> dict:
    """The resident's weighed deposits from `start` (included) to `end` (excluded), both UTC: how many, how heavy,
    and how heavy per bin. The same rows as impact() and the points ledger: a deposit only exists once staff have
    weighed and confirmed it, so there is no pending or rejected deposit to leave out."""
    where = [Deposit.resident_id == user_id]
    if start is not None:
        where.append(Deposit.created_at >= start)
    if end is not None:
        where.append(Deposit.created_at < end)
    count = db.scalar(select(func.count(Deposit.id)).where(*where)) or 0
    by_stream = dict(
        db.execute(
            select(DepositLine.stream_key, func.sum(DepositLine.weight_g))
            .join(Deposit, Deposit.id == DepositLine.deposit_id)
            .where(*where)
            .group_by(DepositLine.stream_key)
        ).all()
    )
    by_stream = {k: int(v) for k, v in by_stream.items()}
    first_at = db.scalar(select(func.min(Deposit.created_at)).where(*where))
    return {"weight_g": sum(by_stream.values()), "deposits": int(count), "first_at": first_at,
            "streams": streams_out(db, by_stream)}  # fmt: skip


def impact(db: Session, user_id: int) -> dict:
    deposits = db.scalars(
        select(Deposit).where(Deposit.resident_id == user_id).order_by(Deposit.created_at, Deposit.id)
    ).all()
    lines = db.execute(
        select(DepositLine.deposit_id, DepositLine.stream_key, DepositLine.weight_g)
        .join(Deposit, Deposit.id == DepositLine.deposit_id)
        .where(Deposit.resident_id == user_id)
    ).all()
    by_deposit: dict = {}
    for dep_id, stream_key, weight_g in lines:
        by_deposit.setdefault(dep_id, []).append((stream_key, weight_g))

    # Walk the deposits in order, noting the moment each milestone's goal is first met
    reached: dict[str, datetime] = {}
    count, grams, bins = 0, 0, set()
    by_stream: dict[str, int] = {}
    for d in deposits:
        count += 1
        for stream_key, weight_g in by_deposit.get(d.id, []):
            grams += weight_g
            bins.add(stream_key)
            by_stream[stream_key] = by_stream.get(stream_key, 0) + weight_g
        now = {"deposits": count, "grams": grams, "bins": len(bins)}
        for m in MILESTONES:
            if m.key not in reached and now[m.kind] >= m.goal:
                reached[m.key] = d.created_at
    totals = {"deposits": count, "grams": grams, "bins": len(bins)}

    return {
        "weight_g": grams,
        "deposits": count,
        "first_at": deposits[0].created_at if deposits else None,
        "streams": streams_out(db, by_stream),
        "milestones": [
            {
                "key": m.key,
                "title": m.title,
                "detail": m.detail,
                "kind": m.kind,
                "goal": m.goal,
                "current": min(totals[m.kind], m.goal),
                "reached_at": reached.get(m.key),
            }
            for m in MILESTONES
        ],
    }
