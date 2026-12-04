"""Phase 9b: a resident's own impact and milestones, from weighed deposits only."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import Deposit, Scan, User

from .test_points import deposit, login, world  # noqa: F401  (world is a fixture)


def milestones(body):
    return {m["key"]: m for m in body["milestones"]}


def test_a_new_resident_has_no_impact_and_nothing_reached(client, world):  # noqa: F811
    login(client, "res@example.com")
    body = client.get("/api/me/impact").json()
    assert (body["weight_g"], body["deposits"], body["first_at"], body["streams"]) == (0, 0, None, [])
    assert all(m["reached_at"] is None and m["current"] == 0 for m in body["milestones"])


def test_impact_adds_up_weighed_deposits_by_bin(client, world):  # noqa: F811
    code = world["resident"]["member_code"]
    login(client, "op@example.com")
    deposit(client, code, [{"stream_key": "blue bin", "weight_kg": 4}, {"stream_key": "orange bin", "weight_kg": 1.5}])
    deposit(client, code, [{"stream_key": "blue bin", "weight_kg": 2}])
    login(client, "res@example.com")
    body = client.get("/api/me/impact").json()
    assert (body["weight_g"], body["deposits"]) == (7500, 2)
    assert [(s["stream_key"], s["stream_name"], s["weight_g"]) for s in body["streams"]] == [
        ("blue bin", "Paper and cardboard", 6000),
        ("orange bin", "Plastic and metal cans", 1500),
    ]  # heaviest first
    ms = milestones(body)
    assert ms["first_drop"]["reached_at"] is not None
    assert ms["kg_10"]["reached_at"] is None and (ms["kg_10"]["current"], ms["kg_10"]["goal"]) == (7500, 10_000)
    assert (ms["three_bins"]["current"], ms["three_bins"]["goal"]) == (2, 3)


def test_a_milestone_is_dated_by_the_deposit_that_reached_it(client, world):  # noqa: F811
    code = world["resident"]["member_code"]
    login(client, "op@example.com")
    deposit(client, code, [{"stream_key": "blue bin", "weight_kg": 6}])
    deposit(client, code, [{"stream_key": "orange bin", "weight_kg": 5}])  # crosses 10 kg
    with client.app.state.sessionmaker() as db:  # move the first deposit back, so the two have distinct days
        first, second = db.scalars(select(Deposit).order_by(Deposit.created_at)).all()
        first.created_at = datetime.now(UTC) - timedelta(days=3)
        db.commit()
        second_at = second.created_at
    login(client, "res@example.com")
    ms = milestones(client.get("/api/me/impact").json())
    reached = datetime.fromisoformat(ms["kg_10"]["reached_at"])
    assert abs((reached.replace(tzinfo=None) - second_at.replace(tzinfo=None)).total_seconds()) < 1
    assert ms["kg_10"]["current"] == 10_000  # capped at the goal
    assert datetime.fromisoformat(ms["first_drop"]["reached_at"]) < reached


def test_scans_alone_never_count(client, world):  # noqa: F811
    with client.app.state.sessionmaker() as db:
        uid = db.scalar(select(User.id).where(User.email == "res@example.com"))
        db.add(Scan(user_id=uid, model_version="v", predicted_class="plastic", predicted_bin="orange bin",
                    confidence=0.9, unsure=False, top3=[], dhash="0" * 16, latency_ms=1.0))  # fmt: skip
        db.commit()
    login(client, "res@example.com")
    assert client.get("/api/me/impact").json()["deposits"] == 0


def test_impact_is_private_to_the_resident(client, world):  # noqa: F811
    client.cookies.clear()
    assert client.get("/api/me/impact").status_code == 401
