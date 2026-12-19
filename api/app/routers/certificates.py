"""Recycling certificates (Phase 9b, part 2): residents issue and download their own, anyone can check one by its
link, and admins revoke one with a reason. The rules live in certificates.py; the PDF in certificate_pdf.py."""

import re
from datetime import UTC, date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .. import certificates as certs
from .. import notifications
from ..certificate_pdf import certificate_pdf
from ..db import get_db
from ..errors import api_error
from ..models import Certificate, Role, User
from ..ratelimit import client_ip
from ..schemas import (
    CertificateAdminOut,
    CertificateIn,
    CertificateIssuedOut,
    CertificateOut,
    CertificatePreviewOut,
    CertificatePublicOut,
    RevokeIn,
    RevokeRequestIn,
)
from ..security import current_user, require_role

router = APIRouter(tags=["certificates"])
admin = require_role(Role.admin)
TOKEN = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
PRIVATE = {"Cache-Control": "no-store"}
PUBLIC_CHECK = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}


def _tz(request: Request) -> ZoneInfo:
    return ZoneInfo(request.app.state.settings.timezone)


def _url(request: Request) -> str:
    return request.app.state.settings.public_url


@router.get("/me/certificates/preview", response_model=CertificatePreviewOut)
def preview_certificate(
    request: Request,
    period: Annotated[str, Query(pattern="^(all|year|month|custom)$")] = "all",
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """What a certificate for this period would say, worked out from weighed deposits. Issues nothing."""
    return certs.preview(db, user, period, start, end, _tz(request), datetime.now(UTC))


@router.post("/me/certificates", response_model=CertificateIssuedOut)
def issue_certificate(
    body: CertificateIn, request: Request, response: Response, user: User = Depends(current_user),
    db: Session = Depends(get_db),
):  # fmt: skip
    """Issues a certificate for the period (201), or hands back the one already issued for exactly the same figures
    (200). Refused with 409 when the period has no weighed drop-off."""
    request.app.state.certificate_limiter.check(f"user:{user.id}")
    cert, created = certs.issue(db, user, body.period, body.start, body.end, _tz(request), datetime.now(UTC))
    response.status_code = 201 if created else 200
    return {**certs.owner_view(cert, _url(request)), "created": created}


@router.get("/me/certificates", response_model=list[CertificateOut])
def my_certificates(
    request: Request,
    hidden: Annotated[bool, Query(description="Also list the ones you hid")] = False,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    q = select(Certificate).where(Certificate.user_id == user.id)
    if not hidden:
        q = q.where(Certificate.hidden_at.is_(None))
    rows = db.scalars(q.order_by(Certificate.issued_at.desc())).all()
    return [certs.owner_view(c, _url(request)) for c in rows]


@router.get(
    "/me/certificates/{code}/pdf", response_class=Response, responses={200: {"content": {"application/pdf": {}}}}
)
def certificate_pdf_download(code: str, request: Request, user: User = Depends(current_user),
                             db: Session = Depends(get_db)):  # fmt: skip
    """The certificate as a PDF, drawn from the stored record, so every download prints what was issued."""
    cert = certs.owned(db, user, code)
    headers = {**PRIVATE, "Content-Disposition": f'attachment; filename="trash2cash-certificate-{cert.code}.pdf"'}
    return Response(certificate_pdf(cert, _url(request), _tz(request)), media_type="application/pdf", headers=headers)


@router.post("/me/certificates/{code}/hide", response_model=CertificateOut)
def hide_certificate(code: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Takes it out of your own list. It still checks as valid: hiding is not revoking."""
    cert = certs.owned(db, user, code)
    cert.hidden_at = cert.hidden_at or datetime.now(UTC)
    db.commit()
    return certs.owner_view(cert, _url(request))


@router.post("/me/certificates/{code}/show", response_model=CertificateOut)
def show_certificate(code: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cert = certs.owned(db, user, code)
    cert.hidden_at = None
    db.commit()
    return certs.owner_view(cert, _url(request))


@router.post("/me/certificates/{code}/revoke-request", response_model=CertificateOut)
def request_revocation(
    code: str, body: RevokeRequestIn, request: Request, user: User = Depends(current_user),
    db: Session = Depends(get_db),
):  # fmt: skip
    """Asks an admin to revoke it. Only an admin can: a resident cannot quietly undo a record others may rely on."""
    cert = certs.owned(db, user, code)
    if cert.revoked_at is not None:
        raise api_error(409, "already_revoked", "This certificate is already revoked.")
    if cert.revoke_requested_at is not None:
        raise api_error(409, "already_requested", "You have already asked for this one to be revoked.")
    cert.revoke_requested_at, cert.revoke_request_reason = datetime.now(UTC), body.reason.strip()
    notifications.revocation_requested(db, cert.code)
    db.commit()
    return certs.owner_view(cert, _url(request))


@router.get("/verify/{token}", response_model=CertificatePublicOut)
def check_certificate(token: str, request: Request, response: Response, db: Session = Depends(get_db)):
    """Public, no login: the certificate behind a QR code, and whether it is still valid. Shows only what is printed
    on it. An unknown or malformed token is a 404, so the page can say the certificate is not genuine."""
    request.app.state.verify_limiter.check(client_ip(request))
    response.headers.update(PUBLIC_CHECK)
    cert = db.scalar(select(Certificate).where(Certificate.token == token)) if TOKEN.match(token) else None
    if cert is None:
        raise api_error(404, "certificate_not_found", "No Trash2Cash certificate matches this link.",
                        headers=PUBLIC_CHECK)  # fmt: skip
    return certs.public_view(cert)


def admin_out(c: Certificate) -> dict:
    return {
        **{k: getattr(c, k) for k in ("code", "name", "period_label", "period_from", "period_to", "weight_g",
                                      "deposits", "issued_at", "revoke_requested_at", "revoke_request_reason",
                                      "revoked_at", "revoke_reason")},
        "level": c.level.value,
        "level_title": certs.TITLES[c.level],
        "owner_email": c.user.email,
        "status": certs.status(c),
        "revoked_by": c.revoked_by.display_name if c.revoked_by else ("System" if c.revoked_at else None),
    }  # fmt: skip


@router.get("/admin/certificates", response_model=list[CertificateAdminOut])
def admin_certificates(
    requested: Annotated[bool, Query(description="Only those waiting on a revocation request")] = False,
    q: Annotated[str, Query(max_length=100, description="Certificate ID, name or e-mail")] = "",
    user: User = Depends(admin),
    db: Session = Depends(get_db),
):
    query = select(Certificate).join(User, User.id == Certificate.user_id)
    if requested:
        query = query.where(Certificate.revoke_requested_at.is_not(None), Certificate.revoked_at.is_(None))
    if q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(Certificate.code == q.strip().upper(), User.email.like(like),
                                Certificate.name.ilike(like)))  # fmt: skip
    rows = db.scalars(
        query.options(selectinload(Certificate.user), selectinload(Certificate.revoked_by))
        .order_by(Certificate.revoke_requested_at.is_(None), Certificate.issued_at.desc())
        .limit(50)
    ).all()
    return [admin_out(c) for c in rows]


def _find(db: Session, code: str) -> Certificate:
    cert = db.scalar(
        select(Certificate)
        .where(Certificate.code == code.strip().upper())
        .options(selectinload(Certificate.user), selectinload(Certificate.revoked_by))
    )
    if cert is None:
        raise api_error(404, "certificate_not_found", "No certificate has that ID.")
    return cert


@router.post("/admin/certificates/{code}/revoke", response_model=CertificateAdminOut)
def revoke_certificate(code: str, body: RevokeIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    """Revokes it for good, with a reason. The row stays, with who revoked it and when; its check page says Revoked."""
    cert = _find(db, code)
    certs.revoke(db, cert, user, body.reason.strip(), datetime.now(UTC))
    notifications.certificate_revoked(db, cert.user, cert.code, cert.revoke_reason)
    db.commit()
    db.refresh(cert, ["revoked_by"])
    return admin_out(cert)


@router.post("/admin/certificates/{code}/dismiss-request", response_model=CertificateAdminOut)
def dismiss_request(code: str, user: User = Depends(admin), db: Session = Depends(get_db)):
    """Turns down a resident's revocation request; the certificate stays valid."""
    cert = _find(db, code)
    if cert.revoke_requested_at is not None and cert.revoked_at is None:
        notifications.revocation_declined(db, cert.user, cert.code)
    cert.revoke_requested_at, cert.revoke_request_reason = None, None
    db.commit()
    return admin_out(cert)
