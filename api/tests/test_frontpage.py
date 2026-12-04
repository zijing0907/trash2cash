"""Phase 10: the member card says what was earned this week, for the front page's points ticker."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import LedgerEntry, LedgerReason, User

from .test_points import deposit, login, world  # noqa: F401  (world is a fixture)


def test_the_card_counts_points_earned_in_the_last_seven_days(client, world):  # noqa: F811
    login(client, "res@example.com")
    code = client.get("/api/me/card").json()["member_code"]
    assert client.get("/api/me/card").json()["week_points"] == 0
    login(client, "op@example.com")
    deposit(client, code, [{"stream_key": "orange bin", "weight_kg": 3}])  # 60 points today
    with client.app.state.sessionmaker() as db:
        uid = db.scalar(select(User.id).where(User.email == "res@example.com"))
        db.add(
            LedgerEntry(
                user_id=uid, delta=40, reason=LedgerReason.deposit, created_at=datetime.now(UTC) - timedelta(days=8)
            )
        )  # last week: not counted
        db.add(LedgerEntry(user_id=uid, delta=-25, reason=LedgerReason.redemption))  # spending is not earning
        db.commit()
    login(client, "res@example.com")
    card = client.get("/api/me/card").json()
    assert (card["week_points"], card["balance"]) == (60, 75)
