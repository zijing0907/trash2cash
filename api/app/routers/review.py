"""Reviewing donated photos before they train a model (Phase 5). For reviewers and admins."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import review
from ..db import get_db
from ..errors import api_error
from ..models import Role, Scan, User
from ..security import require_role

router = APIRouter(prefix="/review", tags=["review"])
reviewer = require_role(Role.reviewer, Role.admin)
MEDIA = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".heic": "image/heic"}


class DecisionIn(BaseModel):
    decision: Literal["accept", "relabel", "reject"]
    label: str | None = Field(default=None, description="For relabel: one of the model's classes, or 'other'")
    note: str = Field(default="", max_length=200)


def donated_scan(db: Session, scan_id: uuid.UUID) -> Scan:
    scan = db.get(Scan, scan_id)
    if scan is None or scan.photo_path is None:
        raise api_error(404, "photo_not_found", "No donated photo with this id (it may have been withdrawn).")
    return scan


@router.get("/queue")
def queue(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    user: User = Depends(reviewer),
    db: Session = Depends(get_db),
):
    """Donated photos waiting for a review, the suspicious first, with the figures for the page."""
    return review.queue(db, datetime.now(UTC), limit)


@router.post("/{scan_id}")
def decide(
    request: Request,
    scan_id: uuid.UUID,
    body: DecisionIn,
    user: User = Depends(reviewer),
    db: Session = Depends(get_db),
):
    classes = set(request.app.state.ml.model_info()["class_names"])
    scan = donated_scan(db, scan_id)
    review.decide(db, scan, user, body.decision, body.label, body.note, classes)
    db.commit()
    # What was saved, which can differ from what was asked: a "relabel" to the person's own label is an acceptance
    return {"scan_id": scan_id, "status": scan.review_status, "label": review.final_label(scan)}


@router.post("/{scan_id}/undo")
def undo(scan_id: uuid.UUID, user: User = Depends(reviewer), db: Session = Depends(get_db)):
    review.undo(donated_scan(db, scan_id), user)
    db.commit()
    return {"scan_id": scan_id}


@router.get("/{scan_id}/photo", response_class=FileResponse)
def photo(request: Request, scan_id: uuid.UUID, user: User = Depends(reviewer), db: Session = Depends(get_db)):
    path = request.app.state.settings.media_dir / donated_scan(db, scan_id).photo_path
    if not path.is_file():
        raise api_error(404, "photo_not_found", "The photo file is missing.")
    return FileResponse(path, media_type=MEDIA.get(path.suffix.lower(), "application/octet-stream"),
                        headers={"Cache-Control": "private, max-age=3600"})  # fmt: skip


@router.get("/export.zip", response_class=Response, responses={200: {"content": {"application/zip": {}}}})
def export(
    request: Request,
    include_trusted: Annotated[bool, Query(description="Also unreviewed labels from trusted people")] = False,
    user: User = Depends(reviewer),
    db: Session = Depends(get_db),
):
    """The reviewed photos as training data: train/<class>/..., labels.csv and README.txt."""
    now = datetime.now(UTC)
    data, summary = review.export_zip(db, request.app.state.settings.media_dir, include_trusted, now)
    name = f"trash2cash-training-{now:%Y%m%d-%H%M}.zip"
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "X-Photos": str(summary["photos"]),
        "Cache-Control": "no-store",
    })  # fmt: skip
