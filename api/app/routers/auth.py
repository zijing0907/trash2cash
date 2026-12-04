from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import accounts
from ..db import get_db
from ..errors import api_error
from ..models import Role, User
from ..points import new_member_code
from ..ratelimit import client_ip
from ..schemas import ForgotIn, LoginIn, PasswordIn, RegisterIn, ResetIn, UserOut
from ..security import (
    clear_session_cookie,
    current_user,
    hash_password,
    optional_user,
    set_session_cookie,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = User(
        email=body.email.lower(),
        display_name=body.display_name.strip(),
        password_hash=hash_password(body.password),
        role=Role.resident,  # operators and admins are created by an admin, never by sign-up
        member_code=new_member_code(db),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise api_error(409, "email_taken", "An account with this e-mail already exists. Log in instead.") from None
    set_session_cookie(response, request, user)
    return user


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not verify_password(user.password_hash if user else None, body.password):
        raise api_error(401, "bad_credentials", "Wrong e-mail or password.")
    set_session_cookie(response, request, user)
    return user


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    clear_session_cookie(response, request)


@router.get("/me", response_model=UserOut | None)
def me(user: User | None = Depends(optional_user)):
    """The logged-in user, or null for a guest. (A 200 either way: being a guest is not an error, and the
    web app asks this on every page load.)"""
    return user


SENT = {"message": "If an account uses this e-mail, a link to set a new password is on its way. It works for an hour."}


@router.post("/forgot", status_code=202)
def forgot(body: ForgotIn, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """E-mails a link to set a new password. Answers the same whether or not the e-mail has an account."""
    request.app.state.reset_limiter.check(client_ip(request))
    now = datetime.now(UTC)
    user = db.scalar(select(User).where(User.email == body.email.lower(), User.deleted_at.is_(None)))
    if user is None or accounts.recent_email_links(db, user, now) >= accounts.EMAIL_LINKS_PER_HOUR:
        return SENT
    link, _ = accounts.new_reset_link(db, user, now, request.app.state.settings.public_url)
    db.commit()
    tasks.add_task(
        request.app.state.mailer.send,
        user.email,
        "Set a new Trash2Cash password",
        f"Hi {user.display_name},\n\nSomeone (hopefully you) asked to set a new password for Trash2Cash. Open this "
        f"link within an hour to choose one:\n\n{link}\n\nIf it was not you, ignore this e-mail: your password "
        "stays as it is.\n",
    )
    return SENT


@router.get("/reset/{token}")
def check_reset(token: str, db: Session = Depends(get_db)):
    """Whether a reset link still works, so the page can say so before the person types a password."""
    r = accounts.live_reset(db, token, datetime.now(UTC))
    user = db.get(User, r.user_id)
    return {"display_name": user.display_name if user else None, "expires_at": accounts.as_utc(r.expires_at)}


@router.post("/reset", response_model=UserOut)
def reset(body: ResetIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Sets the new password, signs out every other session, and logs this browser in."""
    user = accounts.use_reset(db, body.token, body.password, datetime.now(UTC))
    db.commit()
    set_session_cookie(response, request, user)
    return user


@router.post("/password", response_model=UserOut)
def change_password(
    body: PasswordIn, request: Request, response: Response, user: User = Depends(current_user),
    db: Session = Depends(get_db),
):  # fmt: skip
    """A new password for the logged-in person. Other devices are signed out; this one stays logged in."""
    if not verify_password(user.password_hash, body.current):
        raise api_error(400, "wrong_password", "Your current password is not right.")
    accounts.set_password(db, user, body.password, datetime.now(UTC))
    db.commit()
    set_session_cookie(response, request, user)
    return user
