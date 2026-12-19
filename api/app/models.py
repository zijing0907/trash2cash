"""Database tables. Milestone 2: users and scans. Milestone 3: drop-off points, deposits weighed by an operator,
the points ledger and rewards. Milestone 4: pickups, which the admin board forecasts. Phase 4: pickup jobs that
collectors take. Phase 6: reports from the public that a bin is full, and home pickup requests."""

import enum
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Role(enum.StrEnum):
    resident = "resident"  # scans items, earns points (Milestone 3)
    operator = "operator"  # weighs and verifies deposits at a drop-off point (Milestone 3)
    admin = "admin"  # sees every drop-off point and the pickup forecast (Milestone 4)
    collector = "collector"  # takes pickup jobs, empties bins, weighs what they took (Phase 4)
    reviewer = "reviewer"  # checks donated photos and their labels before they train a model (Phase 5)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)  # stored lower-case
    display_name: Mapped[str] = mapped_column(String(60))
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="user_role", native_enum=False, length=20), default=Role.resident
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Shown as a QR code on the member card; an operator scans or types it. Random, so it reveals nothing.
    member_code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    # Operators only: the drop-off point they weigh deposits at
    drop_point_id: Mapped[int | None] = mapped_column(ForeignKey("drop_points.id", ondelete="SET NULL"))
    # Sessions issued before this are no longer accepted (a new password, or a deleted account, signs out everywhere)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the person deleted their account: the row stays, anonymised, so weighed totals still add up
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 9b, part 3: also e-mail the notifications about things that happen while the person is away. Off until
    # they turn it on
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    scans: Mapped[list["Scan"]] = relationship(back_populates="user", foreign_keys="Scan.user_id")
    drop_point: Mapped["DropPoint | None"] = relationship()


class ReviewStatus(enum.StrEnum):
    accepted = "accepted"
    relabelled = "relabelled"
    rejected = "rejected"


class Scan(Base):
    """One photo classified by the model. Guests can scan too (user_id is then NULL).

    The photo itself is stored only if the user ticked "donate this photo" (photo_path); otherwise only
    the model's answer and a 64-bit difference hash are kept, so the photo cannot be rebuilt.
    """

    __tablename__ = "scans"
    __table_args__ = (Index("ix_scans_user_created", "user_id", "created_at"),)

    # A random UUID, not a counter: scan ids appear in URLs and must not be guessable
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    # The model's answer, exactly as ml-service returned it
    model_version: Mapped[str] = mapped_column(String(80))
    predicted_class: Mapped[str] = mapped_column(String(40))
    predicted_bin: Mapped[str | None] = mapped_column(String(40))
    confidence: Mapped[float] = mapped_column(Float)
    unsure: Mapped[bool] = mapped_column(Boolean)
    zoomed: Mapped[bool] = mapped_column(Boolean, default=False)
    top3: Mapped[list[dict]] = mapped_column(JSON)
    dhash: Mapped[str] = mapped_column(String(16))
    latency_ms: Mapped[float] = mapped_column(Float)
    # Bin-level answer (Phase 2): the likeliest bin, its probability, and whether that is below the threshold.
    # When unsure is true but bin_unsure is false, the app named the bin without naming the item.
    # NULL for scans made before it existed.
    top_bin: Mapped[str | None] = mapped_column(String(40))
    bin_confidence: Mapped[float | None] = mapped_column(Float)
    bin_unsure: Mapped[bool | None] = mapped_column(Boolean)

    # What the user said the item really is: a class name, or "other" for items outside the 12 classes.
    # These labels (with donated photos) are the material for retraining.
    user_label: Mapped[str | None] = mapped_column(String(40))
    labelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    photo_path: Mapped[str | None] = mapped_column(String(200))  # file name inside MEDIA_DIR
    # Generated by the demo seed (Phase 7), so the community page can say its confusion figures are demo data
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    # Phase 5: a reviewer's decision on a donated photo and its label, before it may train a model.
    # accepted: the person's label is right; relabelled: reviewed_label is; rejected: not usable (blurry, two
    # items, not waste). NULL: not reviewed yet.
    review_status: Mapped[ReviewStatus | None] = mapped_column(
        Enum(ReviewStatus, name="review_status", native_enum=False, length=20), index=True
    )
    reviewed_label: Mapped[str | None] = mapped_column(String(40))
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(String(200))

    user: Mapped[User | None] = relationship(back_populates="scans", foreign_keys=[user_id])


# ---- Milestone 3 and 4: drop-off points, deposits, points, rewards, pickups -------------------------------


class Stream(Base):
    """A recycling stream: one per bin that a drop-off point can hold (blue, brown, orange, e-waste, textile).
    `key` is the bin name the model's meta.json uses. Points and buy-back price are set by an admin."""

    __tablename__ = "streams"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))  # what goes in it, e.g. "Paper and cardboard"
    points_per_kg: Mapped[int] = mapped_column(Integer)
    price_sen_per_kg: Mapped[int] = mapped_column(Integer)  # buy-back price in sen (RM 0.01) per kg
    sort: Mapped[int] = mapped_column(Integer, default=0)


class DropPoint(Base):
    __tablename__ = "drop_points"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    address: Mapped[str] = mapped_column(String(200))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)  # created by the demo seed; the UI says so

    containers: Mapped[list["Container"]] = relationship(back_populates="point", order_by="Container.id")


class Container(Base):
    """One bin at a drop-off point. Its fill is the weight deposited since it was last emptied."""

    __tablename__ = "containers"
    __table_args__ = (UniqueConstraint("point_id", "stream_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("drop_points.id", ondelete="CASCADE"))
    stream_key: Mapped[str] = mapped_column(ForeignKey("streams.key"))
    capacity_kg: Mapped[int] = mapped_column(Integer)
    emptied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    point: Mapped[DropPoint] = relationship(back_populates="containers")
    stream: Mapped[Stream] = relationship()


class Deposit(Base):
    """Items a resident handed in, weighed and confirmed by an operator. Only this earns points."""

    __tablename__ = "deposits"
    __table_args__ = (Index("ix_deposits_point_created", "point_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Empty for a home pickup (Phase 6b): weighed by the collector at the resident's door, not at a point
    point_id: Mapped[int | None] = mapped_column(ForeignKey("drop_points.id"))
    resident_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    points: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    lines: Mapped[list["DepositLine"]] = relationship(back_populates="deposit", order_by="DepositLine.id")
    point: Mapped[DropPoint | None] = relationship()
    resident: Mapped[User] = relationship(foreign_keys=[resident_id])


class DepositLine(Base):
    __tablename__ = "deposit_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    deposit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deposits.id", ondelete="CASCADE"), index=True)
    stream_key: Mapped[str] = mapped_column(ForeignKey("streams.key"))
    weight_g: Mapped[int] = mapped_column(Integer)  # grams, so no rounding drifts in sums
    points: Mapped[int] = mapped_column(Integer)

    deposit: Mapped[Deposit] = relationship(back_populates="lines")


class LedgerReason(enum.StrEnum):
    deposit = "deposit"
    redemption = "redemption"
    adjustment = "adjustment"


class LedgerEntry(Base):
    """Append-only: a balance is the sum of a user's entries, never a number that is overwritten."""

    __tablename__ = "points_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[LedgerReason] = mapped_column(Enum(LedgerReason, name="ledger_reason", native_enum=False, length=20))
    deposit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deposits.id"))
    redemption_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("redemptions.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Reward(Base):
    __tablename__ = "rewards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(200), default="")
    cost_points: Mapped[int] = mapped_column(Integer)
    stock: Mapped[int | None] = mapped_column(Integer)  # None = unlimited
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class Redemption(Base):
    """A reward claimed with points. The code is what the resident shows to collect it."""

    __tablename__ = "redemptions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    reward_id: Mapped[int] = mapped_column(ForeignKey("rewards.id"))
    cost_points: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Set once, when staff hand the reward over; a code can never be collected twice
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    reward: Mapped[Reward] = relationship()
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class Pickup(Base):
    """A container emptied by the collection truck.

    An admin's one-tap pickup records what the deposits add up to (measured false). A collector's pickup records
    what the truck's scale said (measured true), next to what the deposits added up to (expected_g); the gap is
    what people left without weighing, which Phase 6 uses to correct the forecast.
    """

    __tablename__ = "pickups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    container_id: Mapped[int] = mapped_column(ForeignKey("containers.id", ondelete="CASCADE"), index=True)
    collected_g: Mapped[int] = mapped_column(Integer)
    by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    measured: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    expected_g: Mapped[int | None] = mapped_column(Integer)  # weighed deposits since the bin was last emptied
    photo_path: Mapped[str | None] = mapped_column(String(200))  # the collector's photo, inside MEDIA_DIR


class JobStatus(enum.StrEnum):
    open = "open"  # offered to every collector
    taken = "taken"  # one collector has it
    done = "done"  # every bin collected or skipped
    cancelled = "cancelled"  # withdrawn by an admin


class Job(Base):
    """A pickup at one drop-off point, offered to collectors, who take it like a ride on Grab (Phase 4)."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("drop_points.id", ondelete="CASCADE"), index=True)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status", native_enum=False, length=20), default=JobStatus.open, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    collector_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    point: Mapped[DropPoint] = relationship()
    collector: Mapped[User | None] = relationship(foreign_keys=[collector_id])
    items: Mapped[list["JobItem"]] = relationship(back_populates="job", order_by="JobItem.id")


class JobItem(Base):
    """One bin in a job: collected (with a pickup), skipped (with the reason), or still to do."""

    __tablename__ = "job_items"
    __table_args__ = (UniqueConstraint("job_id", "container_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    container_id: Mapped[int] = mapped_column(ForeignKey("containers.id", ondelete="CASCADE"))
    expected_kg: Mapped[float] = mapped_column(Float)  # the board's fill when the job was offered
    pickup_id: Mapped[int | None] = mapped_column(ForeignKey("pickups.id", ondelete="SET NULL"))
    skipped_reason: Mapped[str | None] = mapped_column(String(200))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    job: Mapped[Job] = relationship(back_populates="items")
    container: Mapped[Container] = relationship()
    pickup: Mapped[Pickup | None] = relationship()


class ReportLevel(enum.StrEnum):
    full = "full"
    overflowing = "overflowing"


class BinReport(Base):
    """Someone signed in says a bin is full or overflowing (Phase 6). Counts only until the bin is next emptied."""

    __tablename__ = "bin_reports"
    __table_args__ = (Index("ix_bin_reports_container_created", "container_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    container_id: Mapped[int] = mapped_column(ForeignKey("containers.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    level: Mapped[ReportLevel] = mapped_column(Enum(ReportLevel, name="report_level", native_enum=False, length=20))
    photo_path: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class HomeStatus(enum.StrEnum):
    requested = "requested"  # waiting for a collector
    taken = "taken"  # a collector is coming
    done = "done"  # weighed at the door; the resident got points
    missed = "missed"  # the collector came but could not collect (the reason says why)
    cancelled = "cancelled"  # the resident withdrew it before a collector took it


class Slot(enum.StrEnum):
    morning = "morning"  # 8 am to 12 pm
    afternoon = "afternoon"  # 12 to 5 pm
    evening = "evening"  # 5 to 8 pm


class HomePickup(Base):
    """A resident asks a collector to come to their home for a large amount of recyclables (Phase 6b).

    The address, the exact position, the note and the photo are shown only to the resident, admins and the collector
    who takes it; other collectors see the area, the day and the rough weight.
    """

    __tablename__ = "home_pickups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resident_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[HomeStatus] = mapped_column(
        Enum(HomeStatus, name="home_status", native_enum=False, length=20), default=HomeStatus.requested, index=True
    )
    streams: Mapped[list[str]] = mapped_column(JSON)  # the bins the items belong in, e.g. ["blue bin"]
    rough_kg: Mapped[float] = mapped_column(Float)
    address: Mapped[str] = mapped_column(String(200))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(String(200), default="")
    day: Mapped[date] = mapped_column(Date)
    slot: Mapped[Slot] = mapped_column(Enum(Slot, name="pickup_slot", native_enum=False, length=20))
    photo_path: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    collector_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    missed_reason: Mapped[str | None] = mapped_column(String(200))
    deposit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deposits.id", ondelete="SET NULL"))

    resident: Mapped[User] = relationship(foreign_keys=[resident_id])
    collector: Mapped[User | None] = relationship(foreign_keys=[collector_id])
    deposit: Mapped[Deposit | None] = relationship()


class ModelCheck(Base):
    """A retrained model tested against the served one on the holdout photos (Phase 5b). Kept, so the decision to
    swap models, or not, has its evidence."""

    __tablename__ = "model_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    current_version: Mapped[str] = mapped_column(String(80))
    candidate_version: Mapped[str] = mapped_column(String(80))
    photos: Mapped[int] = mapped_column(Integer)
    verdict: Mapped[str] = mapped_column(String(20))  # pass, fail or not_enough
    report: Mapped[dict] = mapped_column(JSON)  # scores, the rules and what each found, photos that changed

    by: Mapped[User | None] = relationship()


class PasswordReset(Base):
    """A single-use link to set a new password (Phase 9a). Only a hash of the token is stored, so a copy of the
    database cannot be used to reset anyone's password."""

    __tablename__ = "password_resets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # sha256 hex of the token in the link
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # An admin who made the link to hand over in person (no e-mail needed); empty when the person asked by e-mail
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class CertificateLevel(enum.StrEnum):
    participation = "participation"  # at least one weighed drop-off in the period
    achievement = "achievement"  # at least 10 kg
    champion = "champion"  # at least 50 kg


class Certificate(Base):
    """A recycling certificate (Phase 9b, part 2): a frozen copy of a resident's weighed totals for a period.

    Everything printed on the PDF and shown on the public check page is stored here when the certificate is issued
    and never changes afterwards, so the paper copy and the page always agree. A new certificate for the same period,
    after more recycling, is a new row; the old one stays valid. Rows are never deleted: revoking keeps them, with who
    revoked them and why, so the record can be audited.
    """

    __tablename__ = "certificates"
    __table_args__ = (Index("ix_certificates_user_period", "user_id", "period_from", "period_to"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Printed on the certificate, e.g. T2C-7K4M-9QXD. Random, so it reveals nothing about how many exist
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    # The secret part of the check link in the QR code (secrets.token_urlsafe: 256 bits). Not a database id
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    level: Mapped[CertificateLevel] = mapped_column(
        Enum(CertificateLevel, name="certificate_level", native_enum=False, length=20)
    )
    # The display name when it was issued: changing it later does not change a certificate already given out
    name: Mapped[str] = mapped_column(String(60))
    period_label: Mapped[str] = mapped_column(String(40))  # "All time", "2026", "December 2026" or "Custom range"
    period_from: Mapped[date] = mapped_column(Date)  # local days, both included
    period_to: Mapped[date] = mapped_column(Date)
    weight_g: Mapped[int] = mapped_column(Integer)
    deposits: Mapped[int] = mapped_column(Integer)
    streams: Mapped[list] = mapped_column(JSON)  # [{stream_key, stream_name, weight_g}], heaviest first
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # The resident tidied it out of their own list. It still checks as valid: hiding is not revoking
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The resident asked an admin to revoke it (they cannot revoke it themselves)
    revoke_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_request_reason: Mapped[str | None] = mapped_column(String(300))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revoke_reason: Mapped[str | None] = mapped_column(String(300))

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    revoked_by: Mapped[User | None] = relationship(foreign_keys=[revoked_by_id])


class Notification(Base):
    """A message in a person's notifications (Phase 9b, part 3): their pickup was taken, points were credited, a new
    job is waiting. The words are written when it is made and never change. They never name another person: the
    page a notification links to shows who, so deleting an account leaves no name behind in someone else's list."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_id_id", "user_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))  # see notifications.Kind
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String(400))
    link: Mapped[str] = mapped_column(String(200))  # a page in the app, e.g. /pickup
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
