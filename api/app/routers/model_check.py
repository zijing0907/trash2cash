"""Testing a retrained model against the served one, before anyone swaps them (Phase 5b). For admins.

The rule is in gate.py. The test photos are the reviewed holdout photos (review.holdout_photos): neither model has
trained on them. Swapping is done by hand (docs/decisions.md 11.5), so a model that fails never goes live by itself.
"""

from collections import Counter
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import gate, review
from ..db import get_db
from ..errors import api_error
from ..models import ModelCheck, Role, User
from ..security import require_role
from .review import MEDIA

router = APIRouter(prefix="/admin/model", tags=["admin"])
admin = require_role(Role.admin)

# ml-service refuses uploads over its MAX_UPLOAD_MB (8 MB by default) per request, and /evaluate takes 64 photos
BATCH_PHOTOS = 32
BATCH_BYTES = 6 * 1024 * 1024


def batches(photos: list[review.Labelled]) -> Iterator[list[tuple[review.Labelled, bytes]]]:
    batch, size = [], 0
    for p in photos:
        data = p.path.read_bytes()
        if batch and (len(batch) == BATCH_PHOTOS or size + len(data) > BATCH_BYTES):
            yield batch
            batch, size = [], 0
        batch.append((p, data))
        size += len(data)
    if batch:
        yield batch


def summary(c: ModelCheck) -> dict:
    return {
        "id": c.id,
        "created_at": c.created_at,
        "by": c.by.display_name if c.by else None,
        "current_version": c.current_version,
        "candidate_version": c.candidate_version,
        "photos": c.photos,
        "verdict": c.verdict,
    }


@router.get("")
def overview(request: Request, user: User = Depends(admin), db: Session = Depends(get_db)):
    """The served model, the candidate waiting (if any), the holdout photos ready for a test, and the last tests."""
    ml = request.app.state.ml
    info = ml.model_info()
    try:
        candidate = ml.candidate()
    except HTTPException as e:  # an ml-service from before Phase 5b has no /candidate: say so instead of failing
        candidate = {"present": False, "problem": e.detail["message"] if isinstance(e.detail, dict) else None}
    photos, skipped = review.holdout_photos(db, request.app.state.settings.media_dir)
    checks = db.scalars(select(ModelCheck).order_by(ModelCheck.created_at.desc()).limit(10)).all()
    return {
        "current": {"version": info["version"], "run": info["run"], "metrics": info.get("metrics", {})},
        "candidate": candidate,
        "holdout": {
            "photos": len(photos),
            "by_class": dict(Counter(p.label for p in photos).most_common()),
            "skipped": dict(skipped),
        },
        "rule": {
            "min_photos": gate.MIN_PHOTOS,
            "min_gain": gate.MIN_GAIN,
            "min_class_photos": gate.MIN_CLASS_PHOTOS,
            "max_class_drop": gate.MAX_CLASS_DROP,
        },  # fmt: skip
        "checks": [summary(c) for c in checks],
    }


@router.get("/checks/{check_id}")
def one_check(check_id: int, user: User = Depends(admin), db: Session = Depends(get_db)):
    c = db.get(ModelCheck, check_id)
    if c is None:
        raise api_error(404, "check_not_found", "No such test.")
    return {**summary(c), "report": c.report}


@router.post("/check")
def run_check(request: Request, user: User = Depends(admin), db: Session = Depends(get_db)):
    """Both models answer every holdout photo; the answers are scored against the reviewed labels and judged.
    The result is kept. It can take a minute: the first test of a new candidate also loads it."""
    ml = request.app.state.ml
    photos, _ = review.holdout_photos(db, request.app.state.settings.media_dir)
    if not photos:
        raise api_error(409, "no_holdout_photos", "No reviewed photos are kept back for testing yet. Review more.")
    candidate = ml.candidate()
    bins = ml.model_info()["bins"]

    scored, versions = [], set()
    for batch in batches(photos):
        r = ml.evaluate([(data, p.path.name, MEDIA.get(p.path.suffix.lower(), "")) for p, data in batch])
        versions.add((r["current_version"], r["candidate_version"]))
        scored += [(p, a) for (p, _), a in zip(batch, r["results"], strict=True)]
    if len(versions) > 1:
        raise api_error(409, "models_changed", "A model changed during the test. Run it again.")
    (current_version, candidate_version) = versions.pop()

    ok = [(p, a) for p, a in scored if not a.get("error")]
    truth = [p.label for p, _ in ok]
    cur = gate.scores(truth, [a["current"] for _, a in ok], bins)
    cand = gate.scores(truth, [a["candidate"] for _, a in ok], bins)
    support = Counter(truth)
    verdict, rules = gate.judge(cur, cand, support, quick_run=bool(candidate.get("quick_run")))
    right = [(a["current"]["class"] == p.label, a["candidate"]["class"] == p.label) for p, a in ok]
    changed = [
        {"scan_id": str(p.scan.id), "label": p.label, "current": a["current"]["class"],
         "candidate": a["candidate"]["class"], "fixed": c_ok}
        for (p, a), (cur_ok, c_ok) in zip(ok, right, strict=True)
        if cur_ok != c_ok
    ]  # fmt: skip
    report = {
        "current": cur,
        "candidate": cand,
        "support": dict(support),
        "rules": rules,
        "unreadable": len(scored) - len(ok),
        "fixed": sum(c and not k for k, c in right),
        "broken": sum(k and not c for k, c in right),
        "changed": changed[: gate.CHANGED_SHOWN],
        "candidate_info": {k: candidate.get(k) for k in ("run", "retrained", "quick_run", "same_file")},
    }
    check = ModelCheck(by_id=user.id, current_version=current_version, candidate_version=candidate_version,
                       photos=len(ok), verdict=verdict, report=report)  # fmt: skip
    db.add(check)
    db.commit()
    return {**summary(check), "report": report}
