"""Notifications (Phase 9b, part 3): news about your pickup, your points or your certificate, and new work for
collectors and admins.

- Each notification is a row for one person, added in the same transaction as the change it reports, so it exists
  exactly when that change was saved.
- The words are written when it is made and never change. No notification names another person (not the collector
  who is coming, not the resident who asked): the page it links to shows that. So deleting an account leaves
  nothing in anyone else's list that names them.
- E-mail is a copy, off until the person turns it on, and only for news that happens while they are away (a
  collector took the pickup, a new job is waiting). Points weighed at a counter or at the door stay in the app:
  the person is standing there.
- E-mails are queued on the database session and sent after the commit, from a background thread, so a failed save
  sends nothing and a slow mail server never slows a request.
- Read notifications older than three months are removed as new ones arrive.
"""

import enum
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from .certificates import LEVELS
from .impact import MILESTONES, Milestone, weighed_totals
from .models import Deposit, Job, LedgerEntry, Notification, Reward, Role, Slot, User


class Kind(enum.StrEnum):
    # Residents
    deposit = "deposit"  # weighed at a drop-off point: points credited
    milestone = "milestone"  # a new milestone on "Your impact"
    pickup_taken = "pickup_taken"  # a collector took their home pickup
    pickup_released = "pickup_released"  # the collector handed it back; it waits for another
    pickup_done = "pickup_done"  # weighed at the door: points credited
    pickup_missed = "pickup_missed"  # the collector came but could not collect
    certificate_revoked = "certificate_revoked"
    revoke_declined = "revoke_declined"  # an admin turned down their request to revoke a certificate
    # Collectors
    new_job = "new_job"
    new_home_pickup = "new_home_pickup"
    job_withdrawn = "job_withdrawn"  # an admin withdrew a job they had taken
    # Admins
    revoke_requested = "revoke_requested"


# News that happens while the person is away: the only kinds also sent by e-mail, to those who turned it on
BY_EMAIL = frozenset({
    Kind.pickup_taken, Kind.pickup_released, Kind.pickup_missed, Kind.certificate_revoked, Kind.revoke_declined,
    Kind.new_job, Kind.new_home_pickup, Kind.job_withdrawn, Kind.revoke_requested,
})  # fmt: skip
KEEP_READ = timedelta(days=90)
OUTBOX = "notification_mail"  # key in Session.info: e-mails waiting for the commit

SLOTS = {Slot.morning: "morning (8 am to 12 pm)", Slot.afternoon: "afternoon (12 to 5 pm)",
         Slot.evening: "evening (5 to 8 pm)"}  # fmt: skip
CERTIFICATE_AT = {lv.milestone_key: lv.title for lv in LEVELS}


def notify(db: Session, people: Iterable[User], kind: Kind, title: str, body: str, link: str) -> None:
    now = datetime.now(UTC)
    people = [p for p in people if p.deleted_at is None]
    for p in people:
        db.add(Notification(user_id=p.id, kind=kind.value, title=title, body=body, link=link, created_at=now))
        if p.email_notifications and kind in BY_EMAIL:
            db.info.setdefault(OUTBOX, []).append((p.email, p.display_name, title, body, link))
    if people:
        db.execute(
            delete(Notification).where(
                Notification.user_id.in_([p.id for p in people]),
                Notification.read_at.is_not(None),
                Notification.created_at < now - KEEP_READ,
            )
        )


def everyone(db: Session, role: Role, *, but: User | None = None) -> list[User]:
    """Every active account with this role, except `but`."""
    where = [User.role == role, User.deleted_at.is_(None)]
    if but is not None:
        where.append(User.id != but.id)
    return list(db.scalars(select(User).where(*where).order_by(User.id)))


def send_queued(state: Any, db: Session) -> None:
    """After a commit: hand the session's queued e-mails to the mail thread. `state` is app.state."""
    queued = db.info.pop(OUTBOX, None)
    for email, name, title, body, link in queued or ():
        url = state.settings.public_url
        text = (
            f"Hi {name},\n\n{title}\n\n{body}\n\nOpen it in Trash2Cash: {url}{link}\n\n"
            f"You get these e-mails because you turned them on. Turn them off on {url}/notifications\n"
        )
        state.mail_pool.submit(state.mailer.send, email, f"Trash2Cash: {title}", text)


# ---- the words -----------------------------------------------------------------------------------------------------


def kg(grams: float) -> str:
    return f"{grams / 1000:.1f} kg"


def when(day: date, slot: Slot) -> str:
    return f"{day:%A} {day.day} {day:%B}, {SLOTS[slot]}"


def listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def sentence(text: str) -> str:
    """Free text someone typed, ending in one full stop."""
    text = text.strip()
    return text if text.endswith((".", "!", "?")) else f"{text}."


@dataclass(frozen=True)
class Standing:
    """A resident's balance and milestone measures just before a deposit, to see what the deposit changed."""

    balance: int
    totals: dict[str, int]


def standing(db: Session, user_id: int) -> Standing:
    bal = db.scalar(select(func.coalesce(func.sum(LedgerEntry.delta), 0)).where(LedgerEntry.user_id == user_id))
    t = weighed_totals(db, user_id)  # the same rows "Your impact" counts
    return Standing(int(bal), {"deposits": t["deposits"], "grams": t["weight_g"], "bins": len(t["streams"])})


def reached(totals: dict[str, int]) -> list[Milestone]:
    return [m for m in MILESTONES if totals[m.kind] >= m.goal]


def points_credited(db: Session, resident: User, deposit: Deposit, before: Standing, *, at_door: bool) -> None:
    """After a deposit is saved: the points, a reward now within reach, and any milestone it crossed."""
    after = standing(db, resident.id)
    grams = sum(ln.weight_g for ln in deposit.lines)
    where = "at your door" if at_door else f"at {deposit.point.name}" if deposit.point else "for you"
    body = f"{kg(grams)} weighed {where}. You now have {after.balance:,} points."
    reward = db.scalars(
        select(Reward)
        .where(
            Reward.active,
            Reward.cost_points > before.balance,
            Reward.cost_points <= after.balance,
            or_(Reward.stock.is_(None), Reward.stock > 0),
        )
        .order_by(Reward.cost_points.desc(), Reward.id)
    ).first()
    if reward is not None:
        body += f" That is enough for {reward.name}."
    kind = Kind.pickup_done if at_door else Kind.deposit
    notify(db, [resident], kind, f"+{deposit.points:,} points", body, "/rewards" if reward else "/me")

    had = {m.key for m in reached(before.totals)}
    for m in reached(after.totals):
        if m.key in had:
            continue
        text = m.detail
        if m.key in CERTIFICATE_AT:
            text += f" You can now get a {CERTIFICATE_AT[m.key]} certificate on your account page."
        notify(db, [resident], Kind.milestone, f"Milestone: {m.title}", text, "/me")


def home_pickup_booked(db: Session, req: Any, resident: User) -> None:
    """To every collector: the area-level facts only, as on their list. The address shows once one takes it."""
    bins = listed(list(req.streams))
    body = f"About {req.rough_kg:g} kg ({bins}) on {when(req.day, req.slot)}. The address shows once you take it."
    notify(db, everyone(db, Role.collector, but=resident), Kind.new_home_pickup, "New home pickup", body, "/collect")


def home_pickup_taken(db: Session, req: Any) -> None:
    body = f"Your pickup on {when(req.day, req.slot)} has a collector. They will weigh it at your door."
    notify(db, [req.resident], Kind.pickup_taken, "A collector is coming", body, "/pickup")


def home_pickup_released(db: Session, req: Any) -> None:
    body = (
        f"The collector who took your pickup on {when(req.day, req.slot)} handed it back. "
        "It is open to other collectors again."
    )
    notify(db, [req.resident], Kind.pickup_released, "Your pickup needs a new collector", body, "/pickup")


def home_pickup_missed(db: Session, req: Any) -> None:
    body = f"The collector could not collect it: {sentence(req.missed_reason)} You can book again."
    notify(db, [req.resident], Kind.pickup_missed, "Your pickup was not collected", body, "/pickup")


def jobs_offered(db: Session, jobs: list[Job]) -> None:
    if not jobs:
        return
    if len(jobs) == 1:
        job = jobs[0]
        weight = sum(it.expected_kg for it in job.items)
        n = len(job.items)
        title = f"New job at {job.point.name}"
        body = f"{n} {'bin' if n == 1 else 'bins'}, about {weight:.0f} kg. {job.point.address}"
    else:
        title = f"{len(jobs)} new jobs"
        body = f"At {listed([j.point.name for j in jobs])}."
    notify(db, everyone(db, Role.collector), Kind.new_job, title, body, "/collect")


def job_withdrawn(db: Session, job: Job) -> None:
    if job.collector is None:
        return
    body = "An admin withdrew this job. Bins you already collected stay recorded."
    notify(db, [job.collector], Kind.job_withdrawn, f"Job at {job.point.name} withdrawn", body, "/collect")


def revocation_requested(db: Session, code: str) -> None:
    body = f"A resident asked to revoke certificate {code}. Decide on the Setup page, under Certificates."
    notify(db, everyone(db, Role.admin), Kind.revoke_requested, "Certificate revocation request", body, "/admin/setup")


def certificate_revoked(db: Session, owner: User, code: str, reason: str) -> None:
    body = f"It no longer checks as valid. Reason given: {sentence(reason)}"
    notify(db, [owner], Kind.certificate_revoked, f"Certificate {code} revoked", body, "/me")


def revocation_declined(db: Session, owner: User, code: str) -> None:
    body = "An admin turned down your request to revoke it. You can ask again with more detail."
    notify(db, [owner], Kind.revoke_declined, f"Certificate {code} stays valid", body, "/me")
