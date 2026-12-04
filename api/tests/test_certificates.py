"""Phase 9b, part 2: recycling certificates, issued from weighed deposits only, with a public check link."""

import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.certificate_pdf import certificate_pdf, qr_widget
from app.models import Certificate, Deposit, Scan, User

from .test_points import deposit, login, world  # noqa: F401  (world is a fixture)

TZ = ZoneInfo("Asia/Kuala_Lumpur")


def weigh(client, world, *kilos, stream="blue bin"):  # noqa: F811
    """One weighed drop-off per weight, by the operator, for the resident."""
    login(client, "op@example.com")
    for w in kilos:
        r = deposit(client, world["resident"]["member_code"], [{"stream_key": stream, "weight_kg": w}])
        assert r.status_code == 201, r.text
    login(client, "res@example.com")


def move_deposits(client, when: datetime):
    with client.app.state.sessionmaker() as db:
        for d in db.scalars(select(Deposit)):
            d.created_at = when
        db.commit()


def issue(client, period="all", **dates):
    return client.post("/api/me/certificates", json={"period": period, **dates})


def token_of(cert):
    return cert["check_url"].rsplit("/", 1)[1]


# ---- eligibility and levels --------------------------------------------------------------------------------------


def test_no_weighed_deposits_means_no_certificate(client, world):  # noqa: F811
    login(client, "res@example.com")
    p = client.get("/api/me/certificates/preview").json()
    assert (p["eligible"], p["level"], p["weight_g"], p["deposits"]) == (False, None, 0, 0)
    assert p["next_level"]["level"] == "participation"
    r = issue(client)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_eligible"
    with client.app.state.sessionmaker() as db:
        assert db.scalar(select(Certificate.id)) is None


def test_one_weighed_deposit_earns_participation(client, world):  # noqa: F811
    weigh(client, world, 0.4)
    p = client.get("/api/me/certificates/preview").json()
    assert (p["eligible"], p["level"], p["level_title"]) == (True, "participation", "Participation")
    assert (p["weight_g"], p["deposits"]) == (400, 1)
    assert p["next_level"] == {"level": "achievement", "title": "Recycling Achievement", "grams_to_go": 9600}
    r = issue(client)
    assert r.status_code == 201 and r.json()["level"] == "participation" and r.json()["created"] is True


@pytest.mark.parametrize(
    ("kilos", "level"),
    [((9.99,), "participation"), ((6, 4), "achievement"), ((49.99,), "achievement"), ((30, 20), "champion")],
)
def test_levels_follow_the_10_and_50_kg_milestones(client, world, kilos, level):  # noqa: F811
    weigh(client, world, *kilos)
    assert issue(client).json()["level"] == level


def test_scans_and_other_peoples_deposits_never_count(client, world):  # noqa: F811
    from .conftest import register

    register(client, email="other@example.com", password="password1", name="Other")
    with client.app.state.sessionmaker() as db:
        other = db.scalar(select(User).where(User.email == "other@example.com"))
        res = db.scalar(select(User).where(User.email == "res@example.com"))
        db.add(Scan(user_id=res.id, model_version="v", predicted_class="plastic", predicted_bin="orange bin",
                    confidence=0.9, unsure=False, top3=[], dhash="0" * 16, latency_ms=1.0))  # fmt: skip
        db.commit()
        other_code = other.member_code
    login(client, "op@example.com")
    deposit(client, other_code, [{"stream_key": "blue bin", "weight_kg": 60}])
    login(client, "res@example.com")
    p = client.get("/api/me/certificates/preview").json()
    assert (p["eligible"], p["deposits"], p["weight_g"]) == (False, 0, 0)


def test_totals_add_up_by_bin(client, world):  # noqa: F811
    weigh(client, world, 4, 2)
    weigh(client, world, 1.5, stream="orange bin")
    c = issue(client).json()
    assert (c["weight_g"], c["deposits"]) == (7500, 3)
    assert [(s["stream_key"], s["weight_g"]) for s in c["streams"]] == [("blue bin", 6000), ("orange bin", 1500)]


# ---- periods -----------------------------------------------------------------------------------------------------


def test_periods_only_count_deposits_inside_them(client, world):  # noqa: F811
    weigh(client, world, 12)
    move_deposits(client, datetime.now(UTC) - timedelta(days=400))  # more than a year ago
    weigh(client, world, 3)
    all_time = client.get("/api/me/certificates/preview?period=all").json()
    year = client.get("/api/me/certificates/preview?period=year").json()
    month = client.get("/api/me/certificates/preview?period=month").json()
    assert (all_time["weight_g"], all_time["level"]) == (15000, "achievement")
    assert (year["weight_g"], year["level"]) == (3000, "participation")
    assert month["weight_g"] == 3000
    today = datetime.now(TZ).date()
    assert (month["period_from"], month["period_to"]) == (today.replace(day=1).isoformat(), today.isoformat())
    assert year["period_label"] == str(today.year)


def test_a_custom_range_uses_whole_local_days(client, world):  # noqa: F811
    weigh(client, world, 5)
    # 23:30 on 1 March in Kuala Lumpur is 15:30 UTC the same day; 00:30 on 2 March local is 16:30 UTC on 1 March
    with client.app.state.sessionmaker() as db:
        d = db.scalar(select(Deposit))
        d.created_at = datetime(2026, 3, 1, 16, 30, tzinfo=UTC)
        db.commit()
    q = "/api/me/certificates/preview?period=custom"
    assert client.get(f"{q}&from=2026-03-02&to=2026-03-02").json()["weight_g"] == 5000
    assert client.get(f"{q}&from=2026-03-01&to=2026-03-01").json()["weight_g"] == 0


def test_bad_custom_ranges_are_refused(client, world):  # noqa: F811
    login(client, "res@example.com")
    q = "/api/me/certificates/preview?period=custom"
    future = (datetime.now(TZ).date() + timedelta(days=2)).isoformat()
    for query in (
        "",
        "&from=2026-03-05&to=2026-03-01",
        f"&from=2026-01-01&to={future}",
        "&from=2019-01-01&to=2019-02-01",
    ):
        r = client.get(q + query)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_period", query
    assert client.get("/api/me/certificates/preview?period=forever").status_code == 422


# ---- issuing, duplicates, snapshots ------------------------------------------------------------------------------


def test_asking_again_with_nothing_new_returns_the_same_certificate(client, world):  # noqa: F811
    weigh(client, world, 2)
    first = issue(client)
    again = issue(client)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["code"] == first.json()["code"] and again.json()["created"] is False
    assert len(client.get("/api/me/certificates").json()) == 1


def test_more_recycling_issues_a_new_one_and_the_old_one_stays_valid(client, world):  # noqa: F811
    weigh(client, world, 2)
    old = issue(client).json()
    weigh(client, world, 9)
    new = issue(client).json()
    assert new["code"] != old["code"] and token_of(new) != token_of(old)
    assert (old["weight_g"], new["weight_g"], new["level"]) == (2000, 11000, "achievement")
    client.cookies.clear()
    checked = client.get(f"/api/verify/{token_of(old)}").json()
    assert (checked["status"], checked["weight_g"], checked["level"]) == ("valid", 2000, "participation")


def test_the_name_is_a_snapshot(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    with client.app.state.sessionmaker() as db:
        db.scalar(select(User).where(User.email == "res@example.com")).display_name = "Renamed"
        db.commit()
    client.cookies.clear()
    assert client.get(f"/api/verify/{token_of(c)}").json()["name"] == "Res"
    login(client, "res@example.com")
    newer = issue(client).json()  # same figures, new name: a new certificate with the new name
    assert newer["name"] == "Renamed" and newer["code"] != c["code"]


def test_tokens_and_codes_are_random_not_ids(client, world):  # noqa: F811
    weigh(client, world, 2)
    a = issue(client).json()
    weigh(client, world, 2)
    b = issue(client).json()
    for c in (a, b):
        assert re.fullmatch(r"T2C-[2-9A-HJKMNP-TV-Z]{4}-[2-9A-HJKMNP-TV-Z]{4}", c["code"])
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token_of(c))
    assert token_of(a) != token_of(b)
    with client.app.state.sessionmaker() as db:
        ids = [str(i) for i in db.scalars(select(Certificate.id))]
    assert not any(i in a["check_url"] or i in b["check_url"] for i in ids)


def test_the_browser_cannot_supply_the_figures(client, world):  # noqa: F811
    weigh(client, world, 1)
    r = client.post("/api/me/certificates", json={"period": "all", "weight_g": 999_000, "deposits": 99,
                                                   "level": "champion"})  # fmt: skip
    assert r.status_code == 201 and (r.json()["weight_g"], r.json()["level"]) == (1000, "participation")


# ---- PDF -----------------------------------------------------------------------------------------------------------


def test_the_pdf_is_drawn_from_the_stored_record_with_its_qr_link(client, world):  # noqa: F811
    weigh(client, world, 12)
    c = issue(client).json()
    r = client.get(f"/api/me/certificates/{c['code']}/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert (
        r.content.startswith(b"%PDF") and f"trash2cash-certificate-{c['code']}.pdf" in r.headers["content-disposition"]
    )
    assert c["check_url"].encode() in r.content  # the clickable link over the QR code and the address
    assert c["code"].encode() in r.content  # in the document's keywords
    assert b"/FontFile2" in r.content  # the app's typefaces are embedded


def test_the_qr_code_holds_only_the_check_link(client, world):  # noqa: F811
    url = "http://localhost:8080/verify/abc_DEF-123"
    assert qr_widget(url).value == url


def test_a_revoked_certificate_pdf_says_so(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    with client.app.state.sessionmaker() as db:
        cert = db.scalar(select(Certificate))
        valid = certificate_pdf(cert, "http://x")
        cert.revoked_at = datetime.now(UTC)
        revoked = certificate_pdf(cert, "http://x")
    assert len(revoked) > len(valid)
    assert c["code"]


def test_a_chinese_name_prints_in_a_chinese_font(client, world):  # noqa: F811
    """The bundled fonts are Latin only: a name like 陈子静 must not come out as empty boxes"""
    weigh(client, world, 2)
    issue(client)
    with client.app.state.sessionmaker() as db:
        cert = db.scalar(select(Certificate))
        latin = certificate_pdf(cert, "http://x")
        cert.name = "陈子静 Tan Zi Jing"
        chinese = certificate_pdf(cert, "http://x")
    assert b"STSong-Light" in chinese and b"STSong-Light" not in latin


def test_every_bin_and_a_very_long_name_still_draw(client, world):  # noqa: F811
    weigh(client, world, 1)
    issue(client)
    every_bin = ("blue bin", "brown bin", "orange bin", "e-waste collection", "textile donation", "food waste",
                 "general waste")  # fmt: skip
    with client.app.state.sessionmaker() as db:
        cert = db.scalar(select(Certificate))
        cert.streams = [{"stream_key": k, "stream_name": k, "weight_g": 1000} for k in every_bin]
        cert.name = "Nur Aisyah Binti Abdullah " * 3
        pdf = certificate_pdf(cert, "http://x")
    # The rows close up and the name wraps (checked by eye: nothing runs into the QR panel or off the page)
    assert len(cert.streams) == 7 and pdf.startswith(b"%PDF")


def test_a_redownload_matches_the_issue_even_after_more_recycling(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    weigh(client, world, 30)
    listed = {x["code"]: x for x in client.get("/api/me/certificates").json()}
    assert listed[c["code"]]["weight_g"] == 2000
    assert client.get(f"/api/me/certificates/{c['code']}/pdf").status_code == 200


# ---- the public check page ---------------------------------------------------------------------------------------


def test_anyone_can_check_a_valid_certificate_without_logging_in(client, world):  # noqa: F811
    weigh(client, world, 12)
    c = issue(client).json()
    client.cookies.clear()
    r = client.get(f"/api/verify/{token_of(c)}")
    assert r.status_code == 200 and "noindex" in r.headers["x-robots-tag"]
    body = r.json()
    assert (body["status"], body["issuer"], body["code"], body["level_title"]) == (
        "valid", "Trash2Cash", c["code"], "Recycling Achievement"
    )  # fmt: skip
    assert (body["weight_g"], body["deposits"], body["name"]) == (12000, 1, "Res")
    assert body["period_from"] == c["period_from"] and body["issued_at"]
    assert "not checked against an identity document" in body["name_note"]


def test_the_check_page_shows_nothing_private(client, world):  # noqa: F811
    weigh(client, world, 12)
    c = issue(client).json()
    client.cookies.clear()
    body = client.get(f"/api/verify/{token_of(c)}").json()
    text = str(body)
    for private in ("res@example.com", world["resident"]["member_code"], "user_id", "email", "check_url",
                    "revoke_request", "hidden", "Point A", "operator"):  # fmt: skip
        assert private not in text, private
    assert set(body) == {"status", "issuer", "code", "level", "level_title", "name", "name_note", "period_label",
                         "period_from", "period_to", "weight_g", "deposits", "streams", "issued_at", "revoked_at",
                         "statement"}  # fmt: skip


def test_unknown_and_malformed_links_are_invalid(client, world):  # noqa: F811
    for token in ("A" * 43, "not-a-real-token-but-long-enough", "short", "x" * 70, "1"):
        r = client.get(f"/api/verify/{token}")
        assert r.status_code == 404 and r.json()["detail"]["code"] == "certificate_not_found", token


def test_the_check_page_is_rate_limited(client, world):  # noqa: F811
    codes = [client.get(f"/api/verify/{'A' * 43}").status_code for _ in range(31)]
    assert codes[-1] == 429 and set(codes[:30]) == {404}


# ---- access control ----------------------------------------------------------------------------------------------


def test_logged_out_visitors_cannot_issue_or_list(client, world):  # noqa: F811
    client.cookies.clear()
    assert issue(client).status_code == 401
    assert client.get("/api/me/certificates").status_code == 401
    assert client.get("/api/me/certificates/preview").status_code == 401


def test_nobody_else_can_see_download_or_touch_your_certificate(client, world):  # noqa: F811
    from .conftest import register

    weigh(client, world, 2)
    c = issue(client).json()
    client.cookies.clear()
    register(client, email="other@example.com", password="password1", name="Other")
    assert client.get("/api/me/certificates").json() == []
    for path in ("pdf",):
        assert client.get(f"/api/me/certificates/{c['code']}/{path}").status_code == 404
    for path in ("hide", "show"):
        assert client.post(f"/api/me/certificates/{c['code']}/{path}").status_code == 404
    r = client.post(f"/api/me/certificates/{c['code']}/revoke-request", json={"reason": "Not mine at all"})
    assert r.status_code == 404
    # Staff who are not admins cannot revoke either
    login(client, "op@example.com")
    assert client.post(f"/api/admin/certificates/{c['code']}/revoke", json={"reason": "Because"}).status_code == 403
    login(client, "res@example.com")
    assert client.post(f"/api/admin/certificates/{c['code']}/revoke", json={"reason": "Because"}).status_code == 403
    assert client.get("/api/admin/certificates").status_code == 403


# ---- hiding, revocation requests, revoking -----------------------------------------------------------------------


def test_hiding_takes_it_off_your_list_but_it_still_checks_valid(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    assert client.post(f"/api/me/certificates/{c['code']}/hide").json()["hidden"] is True
    assert client.get("/api/me/certificates").json() == []
    assert len(client.get("/api/me/certificates?hidden=true").json()) == 1
    assert client.get(f"/api/verify/{token_of(c)}").json()["status"] == "valid"
    assert client.post(f"/api/me/certificates/{c['code']}/show").json()["hidden"] is False


def test_a_resident_can_only_ask_an_admin_to_revoke(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    r = client.post(f"/api/me/certificates/{c['code']}/revoke-request", json={"reason": "Wrong name on it"})
    assert r.status_code == 200 and r.json()["revoke_requested_at"] and r.json()["status"] == "valid"
    again = client.post(f"/api/me/certificates/{c['code']}/revoke-request", json={"reason": "Wrong name on it"})
    assert again.json()["detail"]["code"] == "already_requested"
    login(client, "admin@example.com")
    queue = client.get("/api/admin/certificates?requested=true").json()
    assert [(x["code"], x["revoke_request_reason"]) for x in queue] == [(c["code"], "Wrong name on it")]


def test_an_admin_revokes_with_a_reason_and_it_is_audited(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    login(client, "admin@example.com")
    assert client.post(f"/api/admin/certificates/{c['code']}/revoke", json={"reason": ""}).status_code == 422
    r = client.post(f"/api/admin/certificates/{c['code']}/revoke", json={"reason": "Deposit was entered twice"})
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["revoked_by"], r.json()["revoke_reason"]) == (
        "revoked", "admin", "Deposit was entered twice"
    )  # fmt: skip
    twice = client.post(f"/api/admin/certificates/{c['code']}/revoke", json={"reason": "Again, again"})
    assert twice.json()["detail"]["code"] == "already_revoked"
    with client.app.state.sessionmaker() as db:
        row = db.scalar(select(Certificate))
        admin_id = db.scalar(select(User.id).where(User.email == "admin@example.com"))
        assert row is not None and row.revoked_by_id == admin_id and row.revoked_at is not None  # kept, not deleted
    client.cookies.clear()
    body = client.get(f"/api/verify/{token_of(c)}").json()
    assert body["status"] == "revoked" and body["revoked_at"]
    assert "Deposit was entered twice" not in str(body)  # the reason is for the audit trail, not the public


def test_an_admin_can_turn_down_a_request(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    client.post(f"/api/me/certificates/{c['code']}/revoke-request", json={"reason": "Changed my mind"})
    login(client, "admin@example.com")
    r = client.post(f"/api/admin/certificates/{c['code']}/dismiss-request")
    assert r.json()["status"] == "valid" and r.json()["revoke_requested_at"] is None
    assert client.get("/api/admin/certificates?requested=true").json() == []
    assert [x["code"] for x in client.get(f"/api/admin/certificates?q={c['code'].lower()}").json()] == [c["code"]]


def test_a_new_certificate_never_revokes_an_old_one(client, world):  # noqa: F811
    weigh(client, world, 2)
    old = issue(client).json()
    weigh(client, world, 2)
    issue(client)
    issue(client, "month")
    assert client.get(f"/api/verify/{token_of(old)}").json()["status"] == "valid"


def test_deleting_the_account_revokes_its_certificates_and_drops_the_name(client, world):  # noqa: F811
    weigh(client, world, 2)
    c = issue(client).json()
    assert client.post("/api/me/delete", json={"password": "password1"}).status_code == 204
    body = client.get(f"/api/verify/{token_of(c)}").json()
    assert (body["status"], body["name"]) == ("revoked", "Deleted account")


def test_certificates_are_in_the_data_export(client, world):  # noqa: F811
    import io
    import zipfile

    weigh(client, world, 2)
    c = issue(client).json()
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/me/export").content))
    assert c["code"] in z.read("certificates.csv").decode()


def test_issuing_is_rate_limited_per_resident(client, world):  # noqa: F811
    weigh(client, world, 2)
    codes = [issue(client).status_code for _ in range(11)]
    assert codes[-1] == 429


def test_preview_and_issue_agree(client, world):  # noqa: F811
    weigh(client, world, 3, 8)
    p = client.get("/api/me/certificates/preview?period=year").json()
    c = issue(client, "year").json()
    for k in ("level", "weight_g", "deposits", "period_from", "period_to", "period_label"):
        assert p[k] == c[k], k
    assert date.fromisoformat(c["period_to"]) == datetime.now(TZ).date()
