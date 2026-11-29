"""Phase 5: reviewing donated photos, flags, the group vote, trust, and the training-data export."""

import csv
import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

import pytest

import app.review as review_module
from app.models import Role, Scan, User
from app.points import new_member_code
from app.security import hash_password

from .test_jobs import JPEG
from .test_points import login

OLD = datetime.now(UTC) - timedelta(days=60)


@pytest.fixture
def lab(client):
    """A reviewer, an admin, two long-standing residents and one new one; photos land in the media folder."""
    with client.app.state.sessionmaker() as db:
        ids = {}
        for email, role, created in (
            ("rev@example.com", Role.reviewer, OLD), ("admin@example.com", Role.admin, OLD),
            ("amy@example.com", Role.resident, OLD), ("ben@example.com", Role.resident, OLD),
            ("new@example.com", Role.resident, datetime.now(UTC)),
        ):  # fmt: skip
            u = User(email=email, display_name=email.split("@")[0], password_hash=hash_password("password1"), role=role,
                     member_code=new_member_code(db), created_at=created)  # fmt: skip
            db.add(u)
            db.flush()
            ids[email.split("@")[0]] = u.id
        db.commit()
    media = client.app.state.settings.media_dir
    media.mkdir(parents=True, exist_ok=True)

    def donate(who, predicted, label, dhash, confidence=0.7, unsure=False, minutes_ago=30):
        sid = uuid.uuid4()
        (media / f"{sid}.jpg").write_bytes(JPEG)
        with client.app.state.sessionmaker() as db:
            db.add(Scan(id=sid, user_id=ids.get(who), created_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
                        model_version="t", predicted_class=predicted, predicted_bin=None, confidence=confidence,
                        unsure=unsure, top3=[], dhash=dhash, latency_ms=1.0, user_label=label,
                        photo_path=f"{sid}.jpg"))  # fmt: skip
            db.commit()
        return str(sid)

    return {"ids": ids, "donate": donate}


def decide(client, sid, decision, label=None):
    return client.post(f"/api/review/{sid}", json={"decision": decision, "label": label})


def test_only_reviewers_and_admins_review(client, lab):
    client.cookies.clear()
    assert client.get("/api/review/queue").status_code == 401
    login(client, "amy@example.com")
    assert client.get("/api/review/queue").status_code == 403
    for who in ("rev@example.com", "admin@example.com"):
        login(client, who)
        assert client.get("/api/review/queue").status_code == 200


def test_suspicious_photos_come_first_with_their_reasons(client, lab):
    d = lab["donate"]
    calm = d("amy", "plastic", "plastic", "0000000000000000", minutes_ago=90)
    odd = d("ben", "plastic", "trash", "ffffffffffffffff", confidence=0.95)  # a sure model, contradicted
    fresh = d("new", "paper", None, "00000000ffffffff", minutes_ago=60)  # a new account, no label
    login(client, "rev@example.com")
    q = client.get("/api/review/queue").json()
    order = [i["scan_id"] for i in q["items"]]
    assert order == [odd, fresh, calm] or order == [fresh, odd, calm]
    flags = {i["scan_id"]: i["flags"] for i in q["items"]}
    assert flags[odd] == ["contradicts_sure_model"]
    assert set(flags[fresh]) == {"no_label", "new_account"}
    assert flags[calm] == []
    assert q["stats"]["donated"] == 3 and q["stats"]["waiting"] == 3


def test_decisions_take_photos_out_of_the_queue(client, lab):
    d = lab["donate"]
    a, b, c, e = (d("amy", "plastic", "plastic", f"{i:016x}" * 1) for i in (1, 2**20, 2**40, 2**60))
    login(client, "rev@example.com")
    assert decide(client, a, "accept").status_code == 200
    assert decide(client, b, "relabel", "metal").status_code == 200
    same = decide(client, c, "relabel", "plastic").json()  # the same label is an acceptance
    assert (same["status"], same["label"]) == ("accepted", "plastic")
    assert decide(client, e, "reject").status_code == 200
    s = client.get("/api/review/queue").json()["stats"]
    assert (s["waiting"], s["accepted"], s["relabelled"], s["rejected"]) == (0, 2, 1, 1)
    assert decide(client, a, "relabel", "gold").json()["detail"]["code"] == "bad_label"


def test_near_identical_photos_vote_and_disagreement_is_flagged(client, lab):
    d = lab["donate"]
    x = d("amy", "green-glass", "green-glass", "0000000000000000")
    y = d("ben", "green-glass", "white-glass", "0000000000000001")  # 1 bit apart: the same item
    z = d("new", "green-glass", "green-glass", "0000000000000003")
    login(client, "rev@example.com")
    items = {i["scan_id"]: i for i in client.get("/api/review/queue").json()["items"]}
    assert all("group_disagrees" in items[s]["flags"] for s in (x, y, z))
    assert items[x]["group"]["size"] == 3 and items[x]["group"]["majority"] == "green-glass"
    assert items[x]["group"]["said"] == {"green-glass": 2, "white-glass": 1} and items[x]["group"]["checked"] == 0
    decide(client, y, "relabel", "white-glass")  # a reviewer's label weighs most
    left = client.get("/api/review/queue").json()["items"]
    assert left[0]["group"]["majority"] == "white-glass" and left[0]["group"]["checked"] == 1


def test_trust_grows_as_labels_are_confirmed(client, lab):
    d = lab["donate"]
    login(client, "rev@example.com")
    for i in range(10):
        decide(client, d("amy", "paper", "paper", f"{1 << (i * 6):016x}"), "accept")
    later = d("amy", "paper", "cardboard", "ffffffffffff0000")
    item = next(i for i in client.get("/api/review/queue").json()["items"] if i["scan_id"] == later)
    assert item["author"] == {"guest": False, "reviewed": 10, "trust": 0.92, "trusted": True}
    assert client.get("/api/review/queue").json()["stats"]["trusted_people"] == 1


def export(client, **params):
    r = client.get("/api/review/export.zip", params=params)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return z, list(csv.DictReader(io.StringIO(z.read("labels.csv").decode())))


def test_the_export_holds_reviewed_photos_by_class_and_says_what_it_left_out(client, lab, monkeypatch):
    monkeypatch.setattr(review_module, "is_holdout", lambda key: False)
    d = lab["donate"]
    login(client, "rev@example.com")
    ok = d("amy", "plastic", "plastic", "0000000000000000")
    fixed = d("ben", "plastic", "trash", "ffffffffffffffff")
    other = d("amy", "plastic", "other", "00000000ffffffff")
    waiting = d("ben", "metal", "metal", "ffffffff00000000")
    decide(client, ok, "accept")
    decide(client, fixed, "relabel", "metal")
    decide(client, other, "accept")
    z, rows = export(client)
    assert sorted(r["file"] for r in rows) == sorted([f"train/plastic/{ok}.jpg", f"train/metal/{fixed}.jpg"])
    assert z.read(f"train/plastic/{ok}.jpg") == JPEG
    assert {r["source"] for r in rows} == {"reviewed"}
    readme = z.read("README.txt").decode()
    assert "something else (not one of the classes): 1" in readme and "not reviewed yet: 1" in readme
    assert waiting not in str(rows)


def test_holdout_groups_never_leave_for_training(client, lab, monkeypatch):
    d = lab["donate"]
    kept = d("amy", "plastic", "plastic", "0000000000000000")
    monkeypatch.setattr(review_module, "is_holdout", lambda key: key == kept)
    login(client, "rev@example.com")
    decide(client, kept, "accept")
    z, rows = export(client)
    assert rows == [] and "kept back for testing (holdout): 1" in z.read("README.txt").decode()


def test_trusted_labels_can_be_exported_unreviewed_and_say_so(client, lab, monkeypatch):
    monkeypatch.setattr(review_module, "is_holdout", lambda key: False)
    d = lab["donate"]
    login(client, "rev@example.com")
    for i in range(10):
        decide(client, d("amy", "paper", "paper", f"{1 << (i * 6):016x}"), "accept")
    unreviewed = d("amy", "paper", "cardboard", "ffffffffffff0000")
    _, plain = export(client)
    _, wider = export(client, include_trusted="true")
    assert unreviewed not in str(plain)
    row = next(r for r in wider if r["scan_id"] == unreviewed)
    assert (row["label"], row["source"]) == ("cardboard", "trusted, not reviewed")


def test_undo_is_for_the_reviewer_and_only_shortly_after(client, lab):
    sid = lab["donate"]("amy", "plastic", "plastic", "0000000000000000")
    login(client, "rev@example.com")
    decide(client, sid, "reject")
    login(client, "admin@example.com")
    assert client.post(f"/api/review/{sid}/undo").json()["detail"]["code"] == "cannot_undo"
    login(client, "rev@example.com")
    assert client.post(f"/api/review/{sid}/undo").status_code == 200
    assert client.get("/api/review/queue").json()["stats"]["waiting"] == 1
    assert client.get(f"/api/review/{sid}/photo").content == JPEG


def test_withdrawn_photos_leave_the_queue_and_the_export(client, lab):
    sid = lab["donate"]("amy", "plastic", "plastic", "0000000000000000")
    with client.app.state.sessionmaker() as db:
        db.get(Scan, uuid.UUID(sid)).photo_path = None  # the person deleted their donated photo
        db.commit()
    login(client, "rev@example.com")
    assert client.get("/api/review/queue").json()["items"] == []
    assert decide(client, sid, "accept").status_code == 404


def test_demo_seed_adds_a_reviewer_even_to_an_older_demo(client):
    from sqlalchemy import delete, select

    from app.demo import REVIEWER, seed_demo
    from app.models import Stream

    from .test_points import STREAMS

    with client.app.state.sessionmaker() as db:
        for i, (key, name, pts, price) in enumerate(
            STREAMS + [("e-waste collection", "Batteries", 30, 100), ("textile donation", "Clothes", 8, 20)]
        ):
            db.add(Stream(key=key, name=name, points_per_kg=pts, price_sen_per_kg=price, sort=i))
        db.commit()
        assert seed_demo(db, days=7)["logins"]["reviewer"] == REVIEWER[0]
        assert db.scalar(select(User.role).where(User.email == REVIEWER[0])) == Role.reviewer
        db.execute(delete(User).where(User.email == REVIEWER[0]))  # a demo seeded before Phase 5
        db.commit()
        again = seed_demo(db)
        assert again["skipped"] and again["added reviewer"] == REVIEWER[0]
        assert "added reviewer" not in seed_demo(db)


def test_near_copies_export_under_one_label(client, lab, monkeypatch):
    monkeypatch.setattr(review_module, "is_holdout", lambda key: False)
    d = lab["donate"]
    x = d("amy", "plastic", "plastic", "00000000000000f0")
    y = d("ben", "plastic", "plastic", "00000000000000f1")  # the same bottle, re-shot
    z = d("new", "plastic", "white-glass", "00000000000000f3")
    login(client, "rev@example.com")
    for s in (x, y, z):
        decide(client, s, "accept")  # "clear glass" let through on a near copy: outvoted 6 to 3
    zipped = zipfile.ZipFile(io.BytesIO(client.get("/api/review/export.zip").content))
    rows = list(csv.DictReader(io.StringIO(zipped.read("labels.csv").decode())))
    assert {r["label"] for r in rows} == {"plastic"} and len(rows) == 3
    assert [r["source"] for r in rows if r["scan_id"] == z] == ["reviewed, set by the group's vote"]
    assert not [n for n in zipped.namelist() if n.startswith("train/white-glass/")]
