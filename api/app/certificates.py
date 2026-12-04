"""Recycling certificates (Phase 9b, part 2): a frozen, checkable record of what a resident handed in over a period.

The rules, in one place:
- Only weighed deposits count (the same rows as the points ledger and impact.py). A deposit only exists once a
  drop-off operator or a collector has weighed and confirmed it, so nothing pending or unchecked can slip in.
- Every number is worked out here on the server from those rows. The browser only says which period it wants.
- The level is the highest one the period reaches, and the thresholds are the existing milestones (first drop-off,
  10 kg, 50 kg), so a certificate and the milestone list can never disagree.
- An issued certificate never changes. Asking again for the same period with nothing new hands back the same
  certificate; asking after more recycling issues a new one and leaves the old one valid.
- The check link carries a random 256-bit token, never a database id, and the public page shows only what is
  printed on the certificate.
"""

import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .errors import api_error
from .impact import milestone, weighed_totals
from .models import Certificate, CertificateLevel, User


@dataclass(frozen=True)
class Level:
    level: CertificateLevel
    title: str
    milestone_key: str  # the milestone whose goal is this level's threshold


# Highest first: a certificate gets the first level its totals reach
LEVELS: tuple[Level, ...] = (
    Level(CertificateLevel.champion, "Sustainability Champion", "kg_50"),
    Level(CertificateLevel.achievement, "Recycling Achievement", "kg_10"),
    Level(CertificateLevel.participation, "Participation", "first_drop"),
)
TITLES = {lv.level: lv.title for lv in LEVELS}
PERIODS = ("all", "year", "month", "custom")
EARLIEST = date(2020, 1, 1)  # no deposits exist before this; keeps a custom range sensible
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no 0/O, 1/I/L or U, so a code read aloud cannot be misheard
STATEMENT = (
    "This certificate is based on recycling deposits that Trash2Cash drop-off staff and collectors weighed and "
    "recorded at the time. It is a record of recycling activity, not a certification of volunteer hours. The name "
    "is the one the account holder gave and has not been checked against an identity document."
)


def _reached(lv: Level, totals: dict) -> bool:
    m = milestone(lv.milestone_key)
    have = totals["deposits"] if m.kind == "deposits" else totals["weight_g"]
    return have >= m.goal


def level_for(totals: dict) -> Level | None:
    """The highest level these totals reach, or None with nothing weighed."""
    return next((lv for lv in LEVELS if _reached(lv, totals)), None)


def next_level(totals: dict) -> dict | None:
    """The next level up and the grams still needed for it, or None at the top."""
    for lv in reversed(LEVELS):
        if not _reached(lv, totals):
            m = milestone(lv.milestone_key)
            if m.kind != "grams":
                return {"level": lv.level.value, "title": lv.title, "grams_to_go": None}
            return {"level": lv.level.value, "title": lv.title, "grams_to_go": m.goal - totals["weight_g"]}
    return None


def today_local(tz: ZoneInfo, now: datetime) -> date:
    return now.astimezone(tz).date()


def resolve_period(
    db: Session, user: User, period: str, start: date | None, end: date | None, tz: ZoneInfo, now: datetime
) -> tuple[str, date, date]:
    """(label, first day, last day) for a period, in local days with both ends included. Never in the future."""
    today = today_local(tz, now)
    if period == "all":
        first = weighed_totals(db, user.id)["first_at"]
        first_day = _as_utc(first).astimezone(tz).date() if first else today
        return "All time", min(first_day, today), today
    if period == "year":
        return str(today.year), date(today.year, 1, 1), today
    if period == "month":
        return f"{today:%B %Y}", today.replace(day=1), today
    if period == "custom":
        if start is None or end is None:
            raise api_error(422, "invalid_period", "Choose both a start and an end date.")
        if start > end:
            raise api_error(422, "invalid_period", "The start date must be on or before the end date.")
        if end > today:
            raise api_error(422, "invalid_period", "The end date cannot be in the future.")
        if start < EARLIEST:
            raise api_error(422, "invalid_period", f"The start date cannot be before {EARLIEST:%d %b %Y}.")
        return "Custom range", start, end
    raise api_error(422, "invalid_period", "Choose all time, this year, this month or a custom range.")


def _as_utc(dt: datetime) -> datetime:
    """SQLite hands back stored UTC times without a zone; PostgreSQL with one."""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def bounds(first: date, last: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Local midnight at the start of `first` to local midnight after `last`, in UTC (stored times are UTC)."""
    start = datetime.combine(first, time.min, tzinfo=tz).astimezone(UTC)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
    return start, end


def preview(db: Session, user: User, period: str, start: date | None, end: date | None, tz: ZoneInfo,
            now: datetime) -> dict:  # fmt: skip
    label, first, last = resolve_period(db, user, period, start, end, tz, now)
    totals = weighed_totals(db, user.id, *bounds(first, last, tz))
    lv = level_for(totals)
    return {
        "eligible": lv is not None,
        "level": lv.level.value if lv else None,
        "level_title": lv.title if lv else None,
        "next_level": next_level(totals),
        "period": period,
        "period_label": label,
        "period_from": first,
        "period_to": last,
        "weight_g": totals["weight_g"],
        "deposits": totals["deposits"],
        "streams": totals["streams"],
    }


def _new_code(db: Session) -> str:
    while True:
        raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        code = f"T2C-{raw[:4]}-{raw[4:]}"
        if db.scalar(select(Certificate.id).where(Certificate.code == code)) is None:
            return code


def issue(db: Session, user: User, period: str, start: date | None, end: date | None, tz: ZoneInfo,
          now: datetime) -> tuple[Certificate, bool]:  # fmt: skip
    """Issues a certificate for the period, or returns the one already issued for exactly the same figures.
    Returns (certificate, newly issued)."""
    p = preview(db, user, period, start, end, tz, now)
    if not p["eligible"]:
        raise api_error(
            409, "not_eligible", "There is no weighed recycling in this period yet, so there is nothing to certify."
        )
    same = db.scalar(
        select(Certificate)
        .where(
            Certificate.user_id == user.id,
            Certificate.period_from == p["period_from"],
            Certificate.period_to == p["period_to"],
            Certificate.weight_g == p["weight_g"],
            Certificate.deposits == p["deposits"],
            Certificate.name == user.display_name,
            Certificate.revoked_at.is_(None),
        )
        .order_by(Certificate.issued_at.desc())
    )
    if same is not None:
        if same.hidden_at is not None:  # asking again brings it back into their list
            same.hidden_at = None
            db.commit()
        return same, False
    cert = Certificate(
        code=_new_code(db),
        token=secrets.token_urlsafe(32),
        user_id=user.id,
        level=CertificateLevel(p["level"]),
        name=user.display_name,
        period_label=p["period_label"],
        period_from=p["period_from"],
        period_to=p["period_to"],
        weight_g=p["weight_g"],
        deposits=p["deposits"],
        streams=p["streams"],
        issued_at=now,
    )
    db.add(cert)
    db.commit()
    return cert, True


def check_url(public_url: str, token: str) -> str:
    return f"{public_url.rstrip('/')}/verify/{token}"


def status(cert: Certificate) -> str:
    return "revoked" if cert.revoked_at else "valid"


def public_view(cert: Certificate) -> dict:
    """Only what is printed on the certificate. No e-mail, member code, user id or individual deposits."""
    return {
        "status": status(cert),
        "issuer": "Trash2Cash",
        "code": cert.code,
        "level": cert.level.value,
        "level_title": TITLES[cert.level],
        "name": cert.name,
        "name_note": "Name as given by the account holder; not checked against an identity document.",
        "period_label": cert.period_label,
        "period_from": cert.period_from,
        "period_to": cert.period_to,
        "weight_g": cert.weight_g,
        "deposits": cert.deposits,
        "streams": cert.streams,
        "issued_at": cert.issued_at,
        "revoked_at": cert.revoked_at,
        "statement": STATEMENT,
    }


def owner_view(cert: Certificate, public_url: str) -> dict:
    return {
        **public_view(cert),
        "check_url": check_url(public_url, cert.token),
        "hidden": cert.hidden_at is not None,
        "revoke_requested_at": cert.revoke_requested_at,
        "revoke_reason": cert.revoke_reason,
    }


def owned(db: Session, user: User, code: str) -> Certificate:
    """The user's own certificate by its code. Someone else's answers exactly like one that does not exist."""
    cert = db.scalar(
        select(Certificate).where(Certificate.code == code.strip().upper(), Certificate.user_id == user.id)
    )
    if cert is None:
        raise api_error(404, "certificate_not_found", "No certificate of yours has that ID.")
    return cert


def revoke(db: Session, cert: Certificate, by: User | None, reason: str, now: datetime) -> None:
    if cert.revoked_at is not None:
        raise api_error(409, "already_revoked", "This certificate is already revoked.")
    cert.revoked_at, cert.revoked_by_id, cert.revoke_reason = now, by.id if by else None, reason


def revoke_all_for_deleted_account(db: Session, user: User, now: datetime) -> None:
    """A deleted account's certificates stop checking as valid, and the name on them goes with the account."""
    db.execute(
        update(Certificate)
        .where(Certificate.user_id == user.id, Certificate.revoked_at.is_(None))
        .values(revoked_at=now, revoke_reason="Account deleted")
    )
    db.execute(update(Certificate).where(Certificate.user_id == user.id).values(name="Deleted account"))
