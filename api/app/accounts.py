"""A person's own account (Phase 9a): password reset links, a download of their data, and deleting the account.

Reset links: a random token goes in the link; only its SHA-256 is stored, it works once, and it expires (an hour
when sent by e-mail, a day when an admin hands it over in person). Asking for a link never says whether the e-mail
has an account. Setting a new password signs the person out everywhere else.

Deleting an account (Malaysia's PDPA: a person may withdraw consent and ask for their data): the photos they gave
are deleted from disk, their scans and reports are detached from them, open home pickups are cancelled and their
address removed, their notifications are deleted, and the account row is kept but anonymised, so the weights already
weighed in still add up on the pickup board, the forecast and the community page. Nothing that names them is left.
"""

import csv
import hashlib
import io
import json
import secrets
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, selectinload

from . import notifications
from .certificates import TITLES as CERTIFICATE_TITLES
from .certificates import revoke_all_for_deleted_account
from .errors import api_error
from .home import OPEN as OPEN_HOME
from .models import (
    BinReport,
    Certificate,
    Deposit,
    HomePickup,
    HomeStatus,
    Job,
    JobStatus,
    LedgerEntry,
    Notification,
    PasswordReset,
    Redemption,
    Role,
    Scan,
    User,
)
from .points import balance, new_member_code
from .security import hash_password

EMAIL_LINK_TTL = timedelta(hours=1)
ADMIN_LINK_TTL = timedelta(days=1)
EMAIL_LINKS_PER_HOUR = 3  # per account: enough to retry, too few to flood someone's inbox


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_reset_link(
    db: Session, user: User, now: datetime, public_url: str, by: User | None = None
) -> tuple[str, datetime]:
    """A fresh single-use link for `user`. Returns (link, expires_at)."""
    token = secrets.token_urlsafe(32)
    expires = now + (ADMIN_LINK_TTL if by else EMAIL_LINK_TTL)
    db.add(PasswordReset(user_id=user.id, token_hash=token_hash(token), created_at=now, expires_at=expires,
                         created_by_id=by.id if by else None))  # fmt: skip
    return f"{public_url}/reset?token={token}", expires


def recent_email_links(db: Session, user: User, now: datetime) -> int:
    return db.scalar(
        select(func.count(PasswordReset.id)).where(
            PasswordReset.user_id == user.id,
            PasswordReset.created_by_id.is_(None),
            PasswordReset.created_at > now - timedelta(hours=1),
        )
    )


def live_reset(db: Session, token: str, now: datetime) -> PasswordReset:
    r = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == token_hash(token)))
    if r is None or r.used_at is not None or as_utc(r.expires_at) <= now:
        raise api_error(410, "link_expired", "This link has expired or was already used. Ask for a new one.")
    return r


def as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite returns naive datetimes


def set_password(db: Session, user: User, password: str, now: datetime) -> None:
    """New password; every session issued before now stops working, and unused reset links are spent."""
    user.password_hash = hash_password(password)
    user.password_changed_at = now
    db.execute(
        update(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
        .values(used_at=now)
    )


def use_reset(db: Session, token: str, password: str, now: datetime) -> User:
    r = live_reset(db, token, now)
    # Conditional, so two clicks on the same link cannot both set a password
    if not db.execute(
        update(PasswordReset).where(PasswordReset.id == r.id, PasswordReset.used_at.is_(None)).values(used_at=now)
    ).rowcount:
        raise api_error(410, "link_expired", "This link has expired or was already used. Ask for a new one.")
    user = db.get(User, r.user_id)
    if user is None or user.deleted_at is not None:
        raise api_error(410, "link_expired", "This link has expired or was already used. Ask for a new one.")
    set_password(db, user, password, now)
    return user


# ---- download my data --------------------------------------------------------------------------------------------


def _csv(rows: list[dict], fields: list[str]) -> str:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()


def _iso(dt: datetime | None) -> str:
    return as_utc(dt).isoformat() if dt else ""


def export_zip(db: Session, user: User, media_dir: Path, now: datetime) -> bytes:
    """Everything stored about the person, readable without the app: CSV files, their photos and a README."""
    scans = db.scalars(select(Scan).where(Scan.user_id == user.id).order_by(Scan.created_at)).all()
    deposits = db.scalars(
        select(Deposit).where(Deposit.resident_id == user.id).options(selectinload(Deposit.lines),
                                                                       selectinload(Deposit.point))
        .order_by(Deposit.created_at)
    ).all()  # fmt: skip
    ledger = db.scalars(select(LedgerEntry).where(LedgerEntry.user_id == user.id).order_by(LedgerEntry.id)).all()
    vouchers = db.scalars(select(Redemption).where(Redemption.user_id == user.id).order_by(Redemption.created_at)).all()
    reports = db.scalars(select(BinReport).where(BinReport.user_id == user.id).order_by(BinReport.created_at)).all()
    home = db.scalars(select(HomePickup).where(HomePickup.resident_id == user.id).order_by(HomePickup.created_at)).all()
    certificates = db.scalars(
        select(Certificate).where(Certificate.user_id == user.id).order_by(Certificate.issued_at)
    ).all()
    notes = db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.id)).all()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:

        def photo(folder: str, name: str | None) -> str:
            path = media_dir / name if name else None
            if path is None or not path.is_file():
                return ""
            z.write(path, f"{folder}/{path.name}")
            return f"{folder}/{path.name}"

        z.writestr("account.json", json.dumps({
            "email": user.email, "name": user.display_name, "role": user.role.value, "member_code": user.member_code,
            "created_at": _iso(user.created_at), "points_balance": balance(db, user.id),
        }, indent=2))  # fmt: skip
        z.writestr(
            "scans.csv",
            _csv(
                [
                    {
                        "at": _iso(s.created_at),
                        "model_said": s.predicted_class,
                        "confidence": f"{s.confidence:.3f}",
                        "bin": s.top_bin or s.predicted_bin or "",
                        "your_label": s.user_label or "",
                        "donated_photo": photo("donated_photos", s.photo_path),
                        "model_version": s.model_version,
                    }
                    for s in scans
                ],
                ["at", "model_said", "confidence", "bin", "your_label", "donated_photo", "model_version"],
            ),
        )
        z.writestr(
            "drop_offs.csv",
            _csv(
                [
                    {
                        "at": _iso(d.created_at),
                        "where": d.point.name if d.point else "home pickup",
                        "bin": ln.stream_key,
                        "kg": f"{ln.weight_g / 1000:.3f}",
                        "points": ln.points,
                    }
                    for d in deposits
                    for ln in d.lines
                ],
                ["at", "where", "bin", "kg", "points"],
            ),
        )
        z.writestr(
            "points.csv",
            _csv(
                [{"at": _iso(e.created_at), "change": e.delta, "why": e.reason.value} for e in ledger],
                ["at", "change", "why"],
            ),
        )
        z.writestr(
            "vouchers.csv",
            _csv(
                [
                    {
                        "at": _iso(v.created_at),
                        "reward": v.reward.name,
                        "points": v.cost_points,
                        "code": v.code,
                        "collected_at": _iso(v.used_at),
                    }
                    for v in vouchers
                ],
                ["at", "reward", "points", "code", "collected_at"],
            ),
        )
        z.writestr(
            "bin_reports.csv",
            _csv(
                [
                    {
                        "at": _iso(r.created_at),
                        "level": r.level.value,
                        "photo": photo("report_photos", r.photo_path),
                    }
                    for r in reports
                ],
                ["at", "level", "photo"],
            ),
        )
        z.writestr(
            "home_pickups.csv",
            _csv(
                [
                    {
                        "booked_at": _iso(h.created_at),
                        "day": h.day.isoformat(),
                        "slot": h.slot.value,
                        "status": h.status.value,
                        "address": h.address,
                        "lat": h.lat,
                        "lng": h.lng,
                        "note": h.note,
                        "rough_kg": h.rough_kg,
                        "photo": photo("home_pickup_photos", h.photo_path),
                    }
                    for h in home
                ],
                ["booked_at", "day", "slot", "status", "address", "lat", "lng", "note", "rough_kg", "photo"],
            ),
        )
        z.writestr(
            "certificates.csv",
            _csv(
                [
                    {
                        "issued_at": _iso(c.issued_at),
                        "certificate_id": c.code,
                        "level": CERTIFICATE_TITLES[c.level],
                        "name_on_it": c.name,
                        "from": c.period_from.isoformat(),
                        "to": c.period_to.isoformat(),
                        "kg": f"{c.weight_g / 1000:.3f}",
                        "drop_offs": c.deposits,
                        "revoked_at": _iso(c.revoked_at),
                    }
                    for c in certificates
                ],
                ["issued_at", "certificate_id", "level", "name_on_it", "from", "to", "kg", "drop_offs", "revoked_at"],
            ),
        )
        z.writestr(
            "notifications.csv",
            _csv(
                [
                    {"at": _iso(n.created_at), "title": n.title, "message": n.body, "read_at": _iso(n.read_at)}
                    for n in notes
                ],
                ["at", "title", "message", "read_at"],
            ),
        )
        z.writestr("README.txt", "\n".join([
            f"Your Trash2Cash data, downloaded {now:%Y-%m-%d %H:%M} UTC.",
            "",
            "account.json      your account",
            "scans.csv         every scan you made while logged in, with the photos you chose to donate",
            "drop_offs.csv     what was weighed for you, at a drop-off point or at your door",
            "points.csv        every change to your points",
            "vouchers.csv      rewards you claimed",
            "bin_reports.csv   bins you reported full, with your photos",
            "home_pickups.csv  home pickups you booked, with your photos",
            "certificates.csv  recycling certificates you were issued",
            "notifications.csv the notifications in your account, and when you read them",
            "",
            "Scans made without logging in cannot be linked to you, so they are not here. Records you made as",
            "staff (weighing other people's items, collecting bins) belong to the service and are not included.",
        ]) + "\n")  # fmt: skip
    return buf.getvalue()


# ---- delete my account -------------------------------------------------------------------------------------------


def delete_account(db: Session, user: User, media_dir: Path, now: datetime) -> None:
    if user.role == Role.admin:
        admins = db.scalar(select(func.count(User.id)).where(User.role == Role.admin, User.deleted_at.is_(None)))
        if admins <= 1:
            raise api_error(409, "last_admin", "You are the only admin. Make someone else an admin first.")

    def unlink(name: str | None) -> None:
        if name:
            (media_dir / name).unlink(missing_ok=True)

    for s in db.scalars(select(Scan).where(Scan.user_id == user.id)):
        unlink(s.photo_path)
        s.photo_path, s.user_id = None, None
    for r in db.scalars(select(BinReport).where(BinReport.user_id == user.id)):
        unlink(r.photo_path)
        r.photo_path, r.user_id = None, None
    for h in db.scalars(select(HomePickup).where(HomePickup.resident_id == user.id)):
        unlink(h.photo_path)
        if h.status in OPEN_HOME:
            h.status, h.finished_at = HomeStatus.cancelled, now
        # The weights stay (they were weighed); the address and the exact spot go. The area stays as rough as
        # what collectors see before taking a pickup.
        h.photo_path, h.address, h.note = "", "", ""
        h.lat, h.lng = round(h.lat, 2), round(h.lng, 2)
    # A voucher nobody can now collect for them is closed, so its code cannot be used by anyone else
    db.execute(
        update(Redemption).where(Redemption.user_id == user.id, Redemption.used_at.is_(None)).values(used_at=now)
    )
    # Work they had taken as staff goes back to the others
    for job in db.scalars(select(Job).where(Job.collector_id == user.id, Job.status == JobStatus.taken)):
        job.status, job.collector_id, job.taken_at = JobStatus.open, None, None
    for h in db.scalars(
        select(HomePickup).where(HomePickup.collector_id == user.id, HomePickup.status == HomeStatus.taken)
    ):
        h.status, h.collector_id, h.taken_at = HomeStatus.requested, None, None
        notifications.home_pickup_released(db, h)  # the resident hears it needs a new collector
    db.execute(update(PasswordReset).where(PasswordReset.user_id == user.id).values(used_at=now))
    db.execute(delete(Notification).where(Notification.user_id == user.id))
    # Certificates stop checking as valid and lose the name; the rows stay for the audit trail
    revoke_all_for_deleted_account(db, user, now)

    user.email = f"deleted-{user.id}@deleted.invalid"
    user.display_name = "Deleted account"
    user.password_hash = hash_password(secrets.token_urlsafe(32))  # nobody knows it
    user.member_code = new_member_code(db)  # the old card no longer works at a counter
    user.role, user.drop_point_id = Role.resident, None
    user.email_notifications = False
    user.password_changed_at = user.deleted_at = now  # every session ends
