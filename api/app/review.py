"""The learning loop (Phase 5): donated photos and their labels are reviewed before they may train a model.

- Every donated photo waits in a queue. Suspicious ones come first (flags below).
- Near-identical photos (difference hashes at most NEAR_BITS apart, the rule notebook 01 used) form a group; their
  labels are combined by a weighted vote, so one wrong label does not decide.
- Each person earns trust as reviewers confirm their labels. Labels from trusted people can be exported without a
  review, marked as such.
- One group in HOLDOUT_EVERY is kept back from every export: those photos are for testing a new model against the
  current one (Phase 5b), so neither has trained on them. A whole group goes one way, so a near copy of a test photo
  is never in the training data.
"""

import csv
import hashlib
import io
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .errors import api_error
from .models import ReviewStatus, Scan, User

NEAR_BITS = 4  # notebook 01: a Hamming distance of 4 or less between dHashes is a copy
TRUST_MIN_REVIEWED = 10  # a person is trusted after at least this many reviewed labels...
TRUST_MIN_SCORE = 0.9  # ...with at least this share confirmed
SURE = 0.9  # a model this sure, contradicted by the person, is worth a look first
NEW_ACCOUNT_DAYS = 7
HOLDOUT_EVERY = 5  # one group in five is kept back for testing
UNDO_MINUTES = 10
OTHER = "other"
REVIEWED_WEIGHT = 3.0  # a reviewer's label counts this much in a group's vote; a person's counts their trust

FLAG_WEIGHT = {
    "group_disagrees": 4,  # near-identical photos with different labels
    "contradicts_sure_model": 3,
    "low_trust": 3,
    "no_label": 2,
    "new_account": 1,
    "something_else": 1,
}


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def as_utc(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)  # SQLite keeps times without a zone; they are UTC


@dataclass
class Trust:
    reviewed: int
    confirmed: int

    @property
    def score(self) -> float:
        """Confirmed share, pulled towards a half for people with few reviews (Laplace's rule)."""
        return (self.confirmed + 1) / (self.reviewed + 2)

    @property
    def trusted(self) -> bool:
        return self.reviewed >= TRUST_MIN_REVIEWED and self.score >= TRUST_MIN_SCORE


def trust_by_user(scans: list[Scan]) -> dict[int, Trust]:
    """A label is confirmed when the reviewer accepted it; relabelled or rejected ones count against it."""
    counts: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for s in scans:
        if s.user_id is None or s.user_label is None or s.review_status is None:
            continue
        counts[s.user_id][0] += 1
        counts[s.user_id][1] += s.review_status == ReviewStatus.accepted
    return {uid: Trust(n, k) for uid, (n, k) in counts.items()}


def groups_of(scans: list[Scan]) -> dict[str, list[Scan]]:
    """Near-identical photos, joined transitively (connected components). Key: the group's smallest scan id."""
    parent = {s.id: s.id for s in scans}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(scans):
        for b in scans[i + 1 :]:
            if hamming(a.dhash, b.dhash) <= NEAR_BITS:
                ra, rb = find(a.id), find(b.id)
                if ra != rb:
                    parent[max(ra, rb, key=str)] = min(ra, rb, key=str)
    out: dict[str, list[Scan]] = defaultdict(list)
    for s in scans:
        out[str(find(s.id))].append(s)
    return out


def final_label(s: Scan) -> str | None:
    if s.review_status == ReviewStatus.accepted:
        return s.user_label
    if s.review_status == ReviewStatus.relabelled:
        return s.reviewed_label
    return None


def vote(group: list[Scan], trust: dict[int, Trust]) -> tuple[str | None, dict[str, float]]:
    """The group's label: reviewed labels weigh REVIEWED_WEIGHT, unreviewed ones their author's trust score.
    Rejected photos do not vote. A tie has no winner."""
    votes: Counter[str] = Counter()
    for s in group:
        if s.review_status == ReviewStatus.rejected:
            continue
        label = final_label(s)
        if label is not None:
            votes[label] += REVIEWED_WEIGHT
        elif s.user_label is not None:
            votes[s.user_label] += trust[s.user_id].score if s.user_id in trust else 0.5
    if not votes:
        return None, {}
    ranked = votes.most_common()
    winner = ranked[0][0] if len(ranked) == 1 or ranked[0][1] > ranked[1][1] else None
    return winner, {k: round(v, 2) for k, v in ranked}


def people_said(group: list[Scan]) -> dict[str, int]:
    """How many photos in the group carry each label, checked or not, for the reviewer to read. Rejected ones do
    not count."""
    said = Counter(final_label(s) or s.user_label for s in group if s.review_status != ReviewStatus.rejected)
    said.pop(None, None)
    return dict(said.most_common())


def is_holdout(group_key: str) -> bool:
    return int(hashlib.sha256(group_key.encode()).hexdigest(), 16) % HOLDOUT_EVERY == 0


def donated(db: Session) -> list[Scan]:
    return list(db.scalars(select(Scan).where(Scan.photo_path.is_not(None)).order_by(Scan.created_at)))


def flags_for(s: Scan, group: list[Scan], trust: dict[int, Trust], users: dict[int, User], now: datetime) -> list[str]:
    out = []
    labels = {final_label(g) or g.user_label for g in group if g.review_status != ReviewStatus.rejected} - {None}
    if len(labels) > 1:
        out.append("group_disagrees")
    if s.user_label and s.user_label not in (s.predicted_class, OTHER) and not s.unsure and s.confidence >= SURE:
        out.append("contradicts_sure_model")
    t = trust.get(s.user_id) if s.user_id else None
    if t and t.reviewed >= 3 and t.score < 0.5:
        out.append("low_trust")
    if s.user_label is None:
        out.append("no_label")
    u = users.get(s.user_id) if s.user_id else None
    if u is None or now - as_utc(u.created_at) < timedelta(days=NEW_ACCOUNT_DAYS):
        out.append("new_account")  # guests count as new: nobody can vouch for them
    if s.user_label == OTHER:
        out.append("something_else")
    return out


def queue(db: Session, now: datetime, limit: int = 20) -> dict:
    scans = donated(db)
    trust = trust_by_user(scans)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({s.user_id for s in scans if s.user_id})))}
    groups = groups_of(scans)
    group_of = {s.id: key for key, members in groups.items() for s in members}

    items = []
    for s in scans:
        if s.review_status is not None:
            continue
        key = group_of[s.id]
        members = groups[key]
        flags = flags_for(s, members, trust, users, now)
        winner, votes = vote(members, trust)
        t = trust.get(s.user_id) if s.user_id else None
        items.append(
            {
                "scan_id": s.id,
                "created_at": s.created_at,
                "predicted_class": s.predicted_class,
                "confidence": s.confidence,
                "unsure": s.unsure,
                "user_label": s.user_label,
                "model_version": s.model_version,
                "is_demo": s.is_demo,
                "flags": flags,
                "priority": sum(FLAG_WEIGHT[f] for f in flags),
                "author": {
                    "guest": s.user_id is None,
                    "reviewed": t.reviewed if t else 0,
                    "trust": round(t.score, 2) if t else None,
                    "trusted": bool(t and t.trusted),
                },
                "group": {
                    "size": len(members),
                    "majority": winner,
                    "votes": votes,
                    "said": people_said(members),
                    "checked": sum(
                        m.review_status in (ReviewStatus.accepted, ReviewStatus.relabelled) for m in members
                    ),
                    "holdout": is_holdout(key),
                },
            }
        )
    items.sort(key=lambda i: (-i["priority"], as_utc(i["created_at"])))
    return {"stats": stats(scans, trust, groups), "items": items[:limit], "waiting": len(items)}


def stats(scans: list[Scan], trust: dict[int, Trust], groups: dict[str, list[Scan]]) -> dict:
    by_status = Counter(s.review_status.value if s.review_status else "waiting" for s in scans)
    usable = Counter()
    for key, members in groups.items():
        if is_holdout(key):
            continue
        for s in members:
            label = final_label(s)
            if label and label != OTHER:
                usable[label] += 1
    return {
        "donated": len(scans),
        "waiting": by_status["waiting"],
        "accepted": by_status["accepted"],
        "relabelled": by_status["relabelled"],
        "rejected": by_status["rejected"],
        "trusted_people": sum(t.trusted for t in trust.values()),
        "ready_by_class": dict(sorted(usable.items(), key=lambda kv: -kv[1])),
        "holdout_groups": sum(is_holdout(k) for k in groups),
        "groups": len(groups),
    }


def decide(db: Session, scan: Scan, reviewer: User, decision: str, label: str | None, note: str, classes: set[str]):
    if scan.photo_path is None:
        raise api_error(404, "photo_not_found", "This photo was withdrawn by the person who donated it.")
    if decision == "accept":
        if scan.user_label is None:
            raise api_error(422, "no_label_to_accept", "Nobody labelled this photo. Choose the right label instead.")
        status, final = ReviewStatus.accepted, None
    elif decision == "relabel":
        if label not in classes | {OTHER}:
            raise api_error(422, "bad_label", "Pick one of the model's classes, or 'other'.")
        status, final = ReviewStatus.relabelled, label
        if label == scan.user_label:
            status, final = ReviewStatus.accepted, None  # the same label is an acceptance
    elif decision == "reject":
        status, final = ReviewStatus.rejected, None
    else:
        raise api_error(422, "bad_decision", "Accept, relabel or reject.")
    scan.review_status, scan.reviewed_label = status, final
    scan.reviewed_by_id, scan.reviewed_at, scan.review_note = reviewer.id, datetime.now(UTC), note.strip() or None


def undo(scan: Scan, reviewer: User) -> None:
    """Take a decision back, shortly after, by the person who made it."""
    if scan.review_status is None:
        raise api_error(409, "not_reviewed", "This photo has not been reviewed.")
    late = scan.reviewed_at is None or datetime.now(UTC) - as_utc(scan.reviewed_at) > timedelta(minutes=UNDO_MINUTES)
    if scan.reviewed_by_id != reviewer.id or late:
        raise api_error(409, "cannot_undo", "Only a decision you made in the last few minutes can be taken back.")
    scan.review_status = scan.reviewed_label = scan.reviewed_by_id = scan.reviewed_at = scan.review_note = None


@dataclass(frozen=True)
class Labelled:
    """A donated photo with the label it trains or tests with."""

    scan: Scan
    label: str
    source: str  # "reviewed", or "trusted, not reviewed"; ", set by the group's vote" when the vote overruled it
    group: str
    path: Path


def sort_out(
    groups: dict[str, list[Scan]], trust: dict[int, Trust], media_dir: Path, include_trusted: bool, holdout: bool
) -> tuple[list[Labelled], Counter]:
    """The photos with their labels, from the training groups (holdout=False) or the holdout groups (holdout=True),
    and how many were left out, and why. Near copies are one item, so they get one label: the reviewed one, or the
    group's vote when reviewers differ; a tie leaves the group out."""
    out, skipped = [], Counter()
    for key, members in groups.items():
        if is_holdout(key) != holdout:
            if not holdout:
                skipped["kept back for testing (holdout)"] += len(members)
            continue
        reviewed = {final_label(s) for s in members if final_label(s)}
        group_label = next(iter(reviewed)) if len(reviewed) == 1 else None
        if len(reviewed) > 1:
            group_label, _ = vote(members, trust)
            if group_label is None:
                skipped["near-identical photos whose reviewed labels tie"] += len(members)
                continue
        for s in members:
            label, source = final_label(s), "reviewed"
            if label is None and include_trusted and s.review_status is None and s.user_label:
                t = trust.get(s.user_id) if s.user_id else None
                if t and t.trusted:
                    label, source = s.user_label, "trusted, not reviewed"
            if s.review_status == ReviewStatus.rejected:
                skipped["rejected by a reviewer"] += 1
                continue
            if label is None:
                skipped["not reviewed yet"] += 1
                continue
            if group_label is not None and label != group_label:
                label, source = group_label, f"{source}, set by the group's vote"
            if label == OTHER:
                skipped["something else (not one of the classes)"] += 1
                continue
            path = media_dir / s.photo_path
            if not path.is_file():
                skipped["photo file missing"] += 1
                continue
            out.append(Labelled(s, label, source, key, path))
    return out, skipped


def holdout_photos(db: Session, media_dir: Path) -> tuple[list[Labelled], Counter]:
    """The reviewed photos kept back for testing a new model (Phase 5b). Only reviewed labels: a test needs them."""
    scans = donated(db)
    return sort_out(groups_of(scans), trust_by_user(scans), media_dir, include_trusted=False, holdout=True)


def export_zip(db: Session, media_dir: Path, include_trusted: bool, now: datetime) -> tuple[bytes, dict]:
    """Training data: train/<class>/<scan id>.<ext> and labels.csv. Holdout groups, "other" items, rejected photos,
    withdrawn photos and groups whose reviewed labels tie are left out, and counted in README.txt."""
    scans = donated(db)
    photos, skipped = sort_out(groups_of(scans), trust_by_user(scans), media_dir, include_trusted, holdout=False)
    rows = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in photos:
            s = p.scan
            name = f"train/{p.label}/{s.id}{p.path.suffix}"
            z.write(p.path, name)
            rows.append(
                {
                    "file": name,
                    "label": p.label,
                    "source": p.source,
                    "group": p.group,
                    "scan_id": str(s.id),
                    "user_label": s.user_label or "",
                    "model_said": s.predicted_class,
                    "model_confidence": f"{s.confidence:.4f}",
                    "model_version": s.model_version,
                    "dhash": s.dhash,
                    "donated_at": as_utc(s.created_at).isoformat(),
                    "demo": "yes" if s.is_demo else "no",
                }
            )
        out = io.StringIO()
        fields = ["file", "label", "source", "group", "scan_id", "user_label", "model_said", "model_confidence",
                  "model_version", "dhash", "donated_at", "demo"]  # fmt: skip
        w = csv.DictWriter(out, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
        z.writestr("labels.csv", out.getvalue())
        counts = Counter(r["label"] for r in rows)
        z.writestr("README.txt", readme(now, rows, counts, skipped, include_trusted))
    return buf.getvalue(), {"photos": len(rows), "by_class": dict(counts), "skipped": dict(skipped)}


def readme(now: datetime, rows: list[dict], counts: Counter, skipped: Counter, include_trusted: bool) -> str:
    lines = [
        "Trash2Cash training data, exported " + now.strftime("%Y-%m-%d %H:%M UTC"),
        "",
        "Photos residents chose to donate, with labels checked by a reviewer"
        + (
            ", and labels from trusted people that were not reviewed (labels.csv, column source)."
            if include_trusted
            else "."
        ),
        "Withdrawn photos are not here. Keep this file private: it holds people's photos.",
        "",
        f"{len(rows)} photos in train/<class>/:",
        *[f"  {label}: {n}" for label, n in counts.most_common()],
        "",
        "Left out:",
        *([f"  {why}: {n}" for why, n in skipped.most_common()] or ["  nothing"]),
        "",
        "One group of near-identical photos in five is kept back for testing a new model against the current one",
        "(Phase 5b), so neither model has trained on it. When you split this data further, keep each 'group'",
        "(labels.csv) on one side, so near copies of a photo never land in both training and validation.",
        "",
        "Notebook 04 (ml/notebooks) retrains the model from this zip.",
    ]
    return "\n".join(lines) + "\n"
