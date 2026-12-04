"""Phase 9a: forgot password, admin reset links, changing a password, downloading your data, deleting your account."""

import csv
import io
import json
import re
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Deposit, HomePickup, Job, JobStatus, PasswordReset, Role, Scan, User

from .conftest import upload
from .test_points import deposit, login, world  # noqa: F401  (world is a fixture)

SESSION = "t2c_session"


class Outbox:
    def __init__(self):
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))

    def token(self) -> str:
        return re.search(r"/reset\?token=([\w-]+)", self.sent[-1][2]).group(1)


@pytest.fixture
def outbox(client) -> Outbox:
    box = Outbox()
    client.app.state.mailer = box
    return box


def me(client):
    return client.get("/api/auth/me").json()


def use_session(client, token: str) -> None:
    """Send only this session cookie, as another device holding it would."""
    client.cookies.clear()
    client.cookies.set(SESSION, token)


# ---- forgot password ---------------------------------------------------------------------------------------------


def test_forgot_password_sends_a_link_that_works_once_and_signs_out_elsewhere(client, world, outbox):  # noqa: F811
    login(client, "res@example.com")
    old_session = client.cookies.get(SESSION)
    client.cookies.clear()

    unknown = client.post("/api/auth/forgot", json={"email": "nobody@example.com"})
    known = client.post("/api/auth/forgot", json={"email": "RES@example.com"})
    assert unknown.status_code == known.status_code == 202 and unknown.json() == known.json()  # nothing given away
    assert [m[0] for m in outbox.sent] == ["res@example.com"]
    token = outbox.token()

    assert client.get(f"/api/auth/reset/{token}").json()["display_name"] == "Res"
    r = client.post("/api/auth/reset", json={"token": token, "password": "a new password"})
    assert r.status_code == 200 and me(client)["email"] == "res@example.com"  # logged in here

    use_session(client, old_session)  # the session on another device
    assert me(client) is None
    again = client.post("/api/auth/reset", json={"token": token, "password": "another one"})
    assert again.status_code == 410 and again.json()["detail"]["code"] == "link_expired"
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"email": "res@example.com", "password": "password1"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "res@example.com", "password": "a new password"}).is_success


def test_reset_links_expire_and_cannot_flood_an_inbox(client, world, outbox):  # noqa: F811
    for _ in range(5):
        assert client.post("/api/auth/forgot", json={"email": "res@example.com"}).status_code == 202
    assert len(outbox.sent) == 3  # three an hour per account
    token = outbox.token()
    with client.app.state.sessionmaker() as db:
        for r in db.scalars(select(PasswordReset)):
            r.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert client.get(f"/api/auth/reset/{token}").status_code == 410
    assert client.get("/api/auth/reset/not-a-real-token-at-all-xx").status_code == 410


def test_an_admin_can_hand_over_a_reset_link(client, world):  # noqa: F811
    with client.app.state.sessionmaker() as db:
        res_id = db.scalar(select(User.id).where(User.email == "res@example.com"))
    login(client, "op@example.com")
    assert client.post(f"/api/admin/users/{res_id}/reset-link").status_code == 403
    login(client, "admin@example.com")
    r = client.post(f"/api/admin/users/{res_id}/reset-link").json()
    assert r["link"].startswith("http://localhost:8080/reset?token=")
    token = r["link"].split("token=")[1]
    client.cookies.clear()
    assert client.post("/api/auth/reset", json={"token": token, "password": "handed over"}).is_success
    with client.app.state.sessionmaker() as db:
        made_by = db.scalar(select(PasswordReset.created_by_id))
        assert db.get(User, made_by).email == "admin@example.com"


def test_changing_your_password_needs_the_current_one_and_signs_out_other_devices(client, world):  # noqa: F811
    login(client, "res@example.com")
    other_device = client.cookies.get(SESSION)
    bad = client.post("/api/auth/password", json={"current": "wrong", "password": "brand new pw"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "wrong_password"
    assert client.post("/api/auth/password", json={"current": "password1", "password": "brand new pw"}).is_success
    assert me(client)["email"] == "res@example.com"  # this device stays logged in
    use_session(client, other_device)
    assert me(client) is None


# ---- your data ---------------------------------------------------------------------------------------------------


def scan_and_donate(client) -> str:
    r = client.post("/api/scans", files=upload(), data={"donate": "true"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_download_my_data_holds_my_records_and_photos_only(client, world):  # noqa: F811
    login(client, "res@example.com")
    mine = scan_and_donate(client)
    code = client.get("/api/me/card").json()["member_code"]
    login(client, "admin@example.com")
    scan_and_donate(client)  # someone else's
    login(client, "op@example.com")
    assert deposit(client, code, [{"stream_key": "blue bin", "weight_kg": 2.5}]).is_success

    login(client, "res@example.com")
    r = client.get("/api/me/export")
    assert r.headers["content-type"] == "application/zip" and "attachment" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    account = json.loads(z.read("account.json"))
    assert account["email"] == "res@example.com" and account["points_balance"] == 25
    scans = list(csv.DictReader(io.StringIO(z.read("scans.csv").decode())))
    assert len(scans) == 1 and scans[0]["donated_photo"] == f"donated_photos/{mine}.jpg"
    assert z.read(f"donated_photos/{mine}.jpg").startswith(b"\xff\xd8")
    drops = list(csv.DictReader(io.StringIO(z.read("drop_offs.csv").decode())))
    assert [(d["where"], d["kg"], d["points"]) for d in drops] == [("Point A", "2.500", "25")]
    assert "README.txt" in z.namelist()


def test_deleting_my_account_removes_me_but_keeps_the_weights(client, world):  # noqa: F811
    login(client, "res@example.com")
    sid = scan_and_donate(client)
    code = client.get("/api/me/card").json()["member_code"]
    photo = client.app.state.settings.media_dir / f"{sid}.jpg"
    assert photo.is_file()
    login(client, "op@example.com")
    deposit(client, code, [{"stream_key": "blue bin", "weight_kg": 2.0}])

    login(client, "res@example.com")
    wrong = client.post("/api/me/delete", json={"password": "nope"})
    assert wrong.status_code == 400 and me(client)["email"] == "res@example.com"
    session = client.cookies.get(SESSION)
    assert client.post("/api/me/delete", json={"password": "password1"}).status_code == 204
    assert me(client) is None
    use_session(client, session)  # a copied cookie does not bring it back
    assert me(client) is None

    assert not photo.exists()
    with client.app.state.sessionmaker() as db:
        u = db.scalar(select(User).where(User.display_name == "Deleted account"))
        assert u.email.endswith("@deleted.invalid") and u.member_code != code and u.deleted_at is not None
        assert db.get(Scan, __import__("uuid").UUID(sid)).user_id is None
        assert db.scalar(select(Deposit.resident_id)) == u.id  # the 2 kg still count on the board
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"email": "res@example.com", "password": "password1"}).status_code == 401
    # The e-mail is free again
    assert client.post("/api/auth/register", json={"email": "res@example.com", "password": "password2",
                                                   "display_name": "Res again"}).status_code == 201  # fmt: skip
    login(client, "admin@example.com")
    assert all("deleted" not in s["email"] for s in client.get("/api/admin/staff?q=deleted").json())


def test_the_last_admin_cannot_leave_and_a_collectors_work_goes_back(client, world):  # noqa: F811
    login(client, "admin@example.com")
    r = client.post("/api/me/delete", json={"password": "password1"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "last_admin"

    with client.app.state.sessionmaker() as db:
        col = db.scalar(select(User).where(User.email == "op@example.com"))
        col.role, col.drop_point_id = Role.collector, None
        db.add(Job(point_id=world["point_id"], status=JobStatus.taken, collector_id=col.id,
                   taken_at=datetime.now(UTC)))  # fmt: skip
        db.commit()
    login(client, "op@example.com")
    assert client.post("/api/me/delete", json={"password": "password1"}).status_code == 204
    with client.app.state.sessionmaker() as db:
        job = db.scalar(select(Job))
        assert job.status == JobStatus.open and job.collector_id is None
        assert db.scalar(select(HomePickup)) is None
