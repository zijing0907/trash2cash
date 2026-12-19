"""Phase 9b, part 3: notifications for residents, collectors and admins, and the e-mail copy."""

import io
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app import notifications
from app.models import Notification, User

from .test_certificates import issue, weigh
from .test_home import book
from .test_jobs import crew, offer  # noqa: F401  (crew is a fixture)
from .test_points import deposit, login, world  # noqa: F401


class Outbox:
    def __init__(self):
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


class RightAway:
    """Stands in for the mail thread: sends at once, so a test can check what went out."""

    def submit(self, fn, *args):
        fn(*args)

    def shutdown(self, wait: bool = True) -> None:
        pass


@pytest.fixture
def outbox(client) -> Outbox:
    box = Outbox()
    client.app.state.mailer = box
    client.app.state.mail_pool = RightAway()
    return box


def inbox(client, email: str | None = None) -> list[dict]:
    """Everything in the logged-in person's list (or `email`'s), newest first."""
    if email:
        login(client, email)
    r = client.get("/api/me/notifications?limit=50")
    assert r.status_code == 200, r.text
    return r.json()["items"]


def titles(client, email: str | None = None) -> list[str]:
    return [n["title"] for n in inbox(client, email)]


# ---- residents -----------------------------------------------------------------------------------------------------


def test_a_weighed_drop_off_brings_its_points_and_the_milestones_it_crossed(client, world):  # noqa: F811
    login(client, "op@example.com")
    deposit(client, world["resident"]["member_code"], [{"stream_key": "blue bin", "weight_kg": 10}])
    items = inbox(client, "res@example.com")
    assert [n["title"] for n in items] == ["Milestone: 10 kg", "Milestone: First drop-off", "+100 points"]
    points = items[2]
    assert points["kind"] == "deposit" and points["link"] == "/me" and points["read_at"] is None
    assert points["body"] == "10.0 kg weighed at Point A. You now have 100 points."
    assert "Recycling Achievement certificate" in items[0]["body"]
    assert "Participation certificate" in items[1]["body"]

    login(client, "op@example.com")
    deposit(client, world["resident"]["member_code"], [{"stream_key": "blue bin", "weight_kg": 1}])
    assert titles(client, "res@example.com")[0] == "+10 points"  # no milestone twice
    assert client.get("/api/me/notifications/unread").json()["unread"] == 4


def test_a_reward_coming_within_reach_is_named_once(client, world):  # noqa: F811
    login(client, "admin@example.com")
    client.post("/api/admin/rewards", json={"name": "Tote bag", "cost_points": 150})
    client.post("/api/admin/rewards", json={"name": "Sold out mug", "cost_points": 120, "stock": 0})
    client.post("/api/admin/rewards", json={"name": "Bottle", "cost_points": 50})
    login(client, "op@example.com")
    deposit(client, world["resident"]["member_code"], [{"stream_key": "orange bin", "weight_kg": 2}])  # 40 points
    deposit(client, world["resident"]["member_code"], [{"stream_key": "orange bin", "weight_kg": 6}])  # 160 points
    deposit(client, world["resident"]["member_code"], [{"stream_key": "orange bin", "weight_kg": 1}])  # 180 points
    latest_first = [n for n in inbox(client, "res@example.com") if n["kind"] == "deposit"]
    assert "enough for" not in latest_first[0]["body"] and latest_first[0]["link"] == "/me"
    # 40 -> 160 passes the bottle (50) and the bag (150): the dearer one is named; the mug has none left
    assert latest_first[1]["body"].endswith("That is enough for Tote bag.") and latest_first[1]["link"] == "/rewards"
    assert "enough for" not in latest_first[2]["body"]


@pytest.fixture
def booked(client, crew):  # noqa: F811
    login(client, "res@example.com")
    r = book(client)
    assert r.status_code == 201, r.text
    return r.json()


def test_a_home_pickup_tells_collectors_then_the_resident_without_naming_anyone(client, booked):
    for col in ("col1@example.com", "col2@example.com"):
        new = inbox(client, col)[0]
        assert (new["title"], new["kind"], new["link"]) == ("New home pickup", "new_home_pickup", "/collect")
        assert new["body"].startswith("About 25 kg (blue bin and orange bin) on ")
        assert "morning (8 am to 12 pm)" in new["body"]
        assert "Jalan Mawar" not in new["body"] and "Res" not in new["body"]  # no address, no name
    assert "New home pickup" not in titles(client, "op@example.com")
    assert "New home pickup" not in titles(client, "res@example.com")  # not to the person who booked

    login(client, "col1@example.com")
    client.post(f"/api/collector/home-pickups/{booked['id']}/take")
    client.post(f"/api/collector/home-pickups/{booked['id']}/release")
    login(client, "col2@example.com")
    client.post(f"/api/collector/home-pickups/{booked['id']}/take")
    client.post(f"/api/collector/home-pickups/{booked['id']}/missed", json={"reason": "Nobody home at 11 am"})

    items = inbox(client, "res@example.com")
    assert [n["title"] for n in items[:4]] == [
        "Your pickup was not collected",
        "A collector is coming",
        "Your pickup needs a new collector",
        "A collector is coming",
    ]
    assert items[0]["body"] == "The collector could not collect it: Nobody home at 11 am. You can book again."
    assert all(n["link"] == "/pickup" for n in items[:4])
    assert not any("col1" in n["body"] + n["title"] or "col2" in n["body"] + n["title"] for n in items)


def test_points_weighed_at_the_door_arrive_as_a_pickup_notification(client, booked):
    login(client, "col1@example.com")
    client.post(f"/api/collector/home-pickups/{booked['id']}/take")
    lines = [{"stream_key": "blue bin", "weight_kg": 31.5}, {"stream_key": "orange bin", "weight_kg": 4}]
    assert client.post(f"/api/collector/home-pickups/{booked['id']}/collect", json=lines).status_code == 200
    done = inbox(client, "res@example.com")
    by_kind = {n["kind"]: n for n in done}
    assert by_kind["pickup_done"]["title"] == "+395 points"
    assert by_kind["pickup_done"]["body"] == "35.5 kg weighed at your door. You now have 695 points."
    assert done[0]["title"] == "Milestone: 50 kg"  # 30 kg at Point A, then 35.5 kg at the door


def test_a_collector_leaving_tells_the_resident_their_pickup_waits_again(client, booked):
    login(client, "col1@example.com")
    client.post(f"/api/collector/home-pickups/{booked['id']}/take")
    assert client.post("/api/me/delete", json={"password": "password1"}).status_code == 204
    assert titles(client, "res@example.com")[:2] == ["Your pickup needs a new collector", "A collector is coming"]


# ---- collectors and admins -----------------------------------------------------------------------------------------


def test_every_collector_hears_of_a_new_job_and_its_taker_of_a_withdrawal(client, crew):  # noqa: F811
    job = offer(client, crew["point_id"]).json()[0]
    for col in ("col1@example.com", "col2@example.com"):
        new = inbox(client, col)[0]
        assert (new["title"], new["body"], new["link"]) == ("New job at Point A", "1 bin, about 30 kg. Library",
                                                            "/collect")  # fmt: skip
    for other in ("admin@example.com", "op@example.com", "res@example.com"):
        assert "New job at Point A" not in titles(client, other)

    login(client, "col1@example.com")
    client.post(f"/api/collector/jobs/{job['id']}/take")
    login(client, "admin@example.com")
    assert client.post(f"/api/admin/jobs/{job['id']}/cancel").status_code == 200
    assert titles(client, "col1@example.com")[0] == "Job at Point A withdrawn"
    assert titles(client, "col2@example.com") == ["New job at Point A"]


def test_several_jobs_offered_at_once_are_one_notification(client, crew):  # noqa: F811
    login(client, "admin@example.com")
    body = {"name": "Point B", "address": "Hall", "lat": 4.33, "lng": 101.14,
            "bins": [{"stream_key": "blue bin", "capacity_kg": 100}]}  # fmt: skip
    b = client.post("/api/admin/points", json=body).json()
    with client.app.state.sessionmaker() as db:
        db.scalar(select(User).where(User.email == "op@example.com")).drop_point_id = b["id"]
        db.commit()
    login(client, "op@example.com")
    deposit(client, crew["resident"]["member_code"], [{"stream_key": "blue bin", "weight_kg": 5}])
    login(client, "admin@example.com")
    assert client.post("/api/admin/jobs", json={"point_ids": [crew["point_id"], b["id"]]}).status_code == 201
    new = inbox(client, "col1@example.com")[0]
    assert (new["title"], new["body"]) == ("2 new jobs", "At Point A and Point B.")


def test_certificate_requests_reach_admins_and_their_answers_reach_the_owner(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    client.post(f"/api/me/certificates/{c['code']}/revoke-request", json={"reason": "Wrong name on it"})
    note = inbox(client, "admin@example.com")[0]
    assert note["title"] == "Certificate revocation request" and c["code"] in note["body"]
    assert note["link"] == "/admin/setup" and "Res" not in note["body"]

    client.post(f"/api/admin/certificates/{c['code']}/dismiss-request")
    assert titles(client, "res@example.com")[0] == f"Certificate {c['code']} stays valid"
    login(client, "admin@example.com")
    client.post(f"/api/admin/certificates/{c['code']}/dismiss-request")  # nothing asked: nothing to tell
    client.post(f"/api/admin/certificates/{c['code']}/revoke", json={"reason": "Deposit was entered twice"})
    revoked = inbox(client, "res@example.com")[0]
    assert revoked["title"] == f"Certificate {c['code']} revoked"
    assert revoked["body"] == "It no longer checks as valid. Reason given: Deposit was entered twice."
    assert [n["kind"] for n in inbox(client)].count("revoke_declined") == 1


# ---- the list ------------------------------------------------------------------------------------------------------


def add(client, email: str, n: int) -> None:
    with client.app.state.sessionmaker() as db:
        person = db.scalar(select(User).where(User.email == email))
        for i in range(n):
            notifications.notify(db, [person], notifications.Kind.deposit, f"Note {i + 1}", "Body", "/me")
        db.commit()


def test_pages_newest_first_and_marking_read_up_to_what_was_seen(client, world):  # noqa: F811
    add(client, "res@example.com", 25)
    login(client, "res@example.com")
    first = client.get("/api/me/notifications").json()
    assert [n["title"] for n in first["items"]][:2] == ["Note 25", "Note 24"] and len(first["items"]) == 20
    assert first["unread"] == 25 and first["next_before"] == first["items"][-1]["id"]
    rest = client.get(f"/api/me/notifications?before={first['next_before']}").json()
    assert [n["title"] for n in rest["items"]] == ["Note 5", "Note 4", "Note 3", "Note 2", "Note 1"]
    assert rest["next_before"] is None

    bell = client.get("/api/me/notifications/unread").json()
    assert bell["unread"] == 25 and bell["latest"]["title"] == "Note 25"
    seen = first["items"][0]["id"]
    add(client, "res@example.com", 1)  # arrives after the page was shown
    after = client.post("/api/me/notifications/read", json={"up_to": seen}).json()
    assert after["unread"] == 1 and after["latest"]["title"] == "Note 1"  # the newest "Note 1" is the new one
    items = client.get("/api/me/notifications").json()["items"]
    assert items[0]["read_at"] is None and all(n["read_at"] for n in items[1:])
    assert client.get("/api/me/notifications/unread").json() == {"unread": 1, "latest": items[0]}


def test_nobody_else_sees_or_reads_your_notifications(client, world):  # noqa: F811
    add(client, "res@example.com", 3)
    login(client, "op@example.com")
    assert client.get("/api/me/notifications").json() == {"items": [], "unread": 0, "next_before": None}
    assert client.post("/api/me/notifications/read", json={"up_to": 10_000}).json()["unread"] == 0
    login(client, "res@example.com")
    assert client.get("/api/me/notifications/unread").json()["unread"] == 3
    client.cookies.clear()
    assert client.get("/api/me/notifications").status_code == 401
    assert client.get("/api/me/notifications/unread").status_code == 401


def test_read_ones_older_than_three_months_are_let_go(client, world):  # noqa: F811
    add(client, "res@example.com", 2)
    old = datetime.now(UTC) - timedelta(days=91)
    with client.app.state.sessionmaker() as db:
        read, unread = db.scalars(select(Notification).order_by(Notification.id)).all()
        read.created_at, read.read_at, unread.created_at = old, old, old
        db.commit()
    add(client, "res@example.com", 1)
    login(client, "res@example.com")
    assert [n["title"] for n in client.get("/api/me/notifications").json()["items"]] == ["Note 1", "Note 2"]


# ---- e-mail --------------------------------------------------------------------------------------------------------


def test_email_is_off_until_turned_on(client, world):  # noqa: F811
    login(client, "res@example.com")
    assert client.get("/api/auth/me").json()["email_notifications"] is False
    r = client.put("/api/me/notifications/settings", json={"email": True})
    assert r.json() == {"email": True} and client.get("/api/auth/me").json()["email_notifications"] is True


def test_email_copies_only_away_news_to_people_who_asked(client, crew, outbox):  # noqa: F811
    login(client, "col1@example.com")
    client.put("/api/me/notifications/settings", json={"email": True})
    login(client, "res@example.com")
    client.put("/api/me/notifications/settings", json={"email": True})
    pickup = book(client).json()
    assert [(to, subject) for to, subject, _ in outbox.sent] == [("col1@example.com", "Trash2Cash: New home pickup")]
    assert "http://localhost:8080/collect" in outbox.sent[0][2] and "Hi col1," in outbox.sent[0][2]
    assert "turned them on" in outbox.sent[0][2]

    outbox.sent.clear()
    login(client, "op@example.com")
    deposit(client, crew["resident"]["member_code"], [{"stream_key": "blue bin", "weight_kg": 1}])
    assert outbox.sent == []  # points at the counter: the resident is standing there

    login(client, "col1@example.com")
    client.post(f"/api/collector/home-pickups/{pickup['id']}/take")
    sent = [(to, subject) for to, subject, _ in outbox.sent]
    assert sent == [("res@example.com", "Trash2Cash: A collector is coming")]


def test_nothing_is_mailed_unless_the_change_is_saved(client, world, outbox):  # noqa: F811
    with client.app.state.sessionmaker() as db:
        res = db.scalar(select(User).where(User.email == "res@example.com"))
        res.email_notifications = True
        db.commit()
        notifications.notify(db, [res], notifications.Kind.pickup_taken, "A", "B", "/pickup")
        db.rollback()
        assert outbox.sent == [] and db.scalar(select(Notification)) is None
        notifications.notify(db, [res], notifications.Kind.pickup_taken, "A", "B", "/pickup")
        db.commit()
    assert [s for _, s, _ in outbox.sent] == ["Trash2Cash: A"]


# ---- your data -----------------------------------------------------------------------------------------------------


def test_notifications_are_in_the_download_and_go_with_the_account(client, world):  # noqa: F811
    add(client, "res@example.com", 2)
    login(client, "res@example.com")
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/me/export").content))
    rows = z.read("notifications.csv").decode().splitlines()
    assert rows[0] == "at,title,message,read_at" and len(rows) == 3 and "Note 2" in rows[2]
    assert client.post("/api/me/delete", json={"password": "password1"}).status_code == 204
    with client.app.state.sessionmaker() as db:
        assert db.scalars(select(Notification)).all() == []
