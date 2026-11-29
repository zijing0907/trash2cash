"""Phase 5b: a retrained model is tested on the reviewed holdout photos before anyone swaps it in.

The fake ml-service answers each photo from a table: scan id -> (served model's class, candidate's class).
"""

import random
import re

import httpx2 as httpx
import pytest

import app.review as review_module
import app.routers.model_check as model_check
from app import gate

from .conftest import BINS, MODEL_INFO
from .test_points import login
from .test_review import decide, lab  # noqa: F401  (lab is a fixture)

CANDIDATE = {
    "present": True, "problem": None, "key": "cnn_robust", "run": "CNN-R-ft", "version": "CNN-R-ft@feedbeef",
    "same_classes": True, "same_file": False, "retrained": {"photos": 99}, "quick_run": False,
}  # fmt: skip


def answer(c: str) -> dict:
    return {"class": c, "confidence": 0.9, "top_bin": BINS[c]}


def gate_ml(fake_ml, answers: dict, versions: list[str] | None = None, unreadable: frozenset = frozenset()):
    """ml-service with a candidate. `versions` gives the candidate version per /evaluate call (default: always the
    same); scan ids in `unreadable` come back as photos it could not read."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/candidate":
            return httpx.Response(200, json=CANDIDATE)
        if request.url.path == "/evaluate":
            sids = [n.decode().split(".")[0] for n in re.findall(rb'filename="([^"]+)"', request.read())]
            calls.append(sids)
            results = [
                {"error": "corrupt_image"} if s in unreadable
                else {"current": answer(answers[s][0]), "candidate": answer(answers[s][1])}
                for s in sids
            ]  # fmt: skip
            version = versions[len(calls) - 1] if versions else CANDIDATE["version"]
            return httpx.Response(200, json={"current_version": MODEL_INFO["version"], "candidate_version": version,
                                             "results": results})  # fmt: skip
        return fake_ml.default(request)

    fake_ml.handler = handler
    return calls


@pytest.fixture
def holdout(client, lab, monkeypatch):  # noqa: F811
    """Every group is a holdout group. Returns donate-and-review: label -> list of reviewed scan ids."""
    monkeypatch.setattr(review_module, "is_holdout", lambda key: True)
    rng = random.Random(5)

    def make(counts: dict[str, int]) -> dict[str, list[str]]:
        made = {
            c: [lab["donate"]("amy", c, c, f"{rng.getrandbits(64):016x}") for _ in range(n)] for c, n in counts.items()
        }
        login(client, "rev@example.com")
        for sids in made.values():
            for s in sids:
                assert decide(client, s, "accept").status_code == 200
        login(client, "admin@example.com")
        return made

    return make


# ---- the rule itself ---------------------------------------------------------------------------------------------


def test_scores_count_every_class_the_same_and_the_bin_separately():
    truth = ["paper"] * 4 + ["green-glass"] * 2
    said = ["paper", "paper", "paper", "cardboard", "brown-glass", "green-glass"]
    s = gate.scores(truth, [answer(c) for c in said], BINS)
    assert s["accuracy"] == pytest.approx(4 / 6)
    assert s["recall"] == {"green-glass": 0.5, "paper": 0.75}
    # paper: precision 1, recall 0.75; green glass: precision 1, recall 0.5. Cardboard is in the blue bin with paper,
    # and brown glass in the brown bin with green glass: every answer names the right bin
    assert s["macro_f1"] == pytest.approx((2 * 0.75 / 1.75 + 2 * 0.5 / 1.5) / 2)
    assert s["bin_accuracy"] == 1.0


def judged(cur: dict, cand: dict, support: dict) -> tuple[str, dict]:
    verdict, rules = gate.judge(cur, cand, support)
    return verdict, {r["rule"]: r for r in rules}


def test_the_candidate_must_be_better_overall_and_no_worse_where_it_matters():
    support = {"paper": 20, "metal": 15, "battery": 3}
    cur = {
        "accuracy": 0.80,
        "macro_f1": 0.78,
        "bin_accuracy": 0.90,
        "recall": {"paper": 0.8, "metal": 0.8, "battery": 1},
    }
    better = {"accuracy": 0.85, "macro_f1": 0.82, "bin_accuracy": 0.92, "recall": {"paper": 0.9, "metal": 0.75,
                                                                                     "battery": 0.0}}  # fmt: skip
    verdict, rules = judged(cur, better, support)
    # metal fell by 0.05 (allowed); battery fell to 0 but has too few photos to judge
    assert verdict == "pass" and rules["classes"]["too_few"] == ["battery"]

    worse_metal = {**better, "recall": {**better["recall"], "metal": 0.65}}
    verdict, rules = judged(cur, worse_metal, support)
    assert verdict == "fail" and [d["class"] for d in rules["classes"]["dropped"]] == ["metal"]

    same_f1 = {**better, "macro_f1": 0.785}  # up by less than MIN_GAIN
    assert judged(cur, same_f1, support)[0] == "fail"
    wrong_bins = {**better, "bin_accuracy": 0.89}
    assert judged(cur, wrong_bins, support)[0] == "fail"

    verdict, rules = gate.judge(cur, better, support, quick_run=True)  # notebook 04's pipeline check
    assert verdict == "fail" and rules[-1] == {"rule": "full_run", "ok": False}

    verdict, rules = judged(cur, better, {"paper": 10, "metal": 10})  # 20 photos: too few to say
    assert verdict == "not_enough" and rules["photos"] == {"rule": "photos", "ok": False, "found": 20, "need": 30}


# ---- the API -----------------------------------------------------------------------------------------------------


def test_only_admins_test_models(client, lab):  # noqa: F811
    login(client, "rev@example.com")
    assert client.get("/api/admin/model").status_code == 403
    assert client.post("/api/admin/model/check").status_code == 403


def test_a_better_candidate_passes_and_the_test_is_kept(client, fake_ml, holdout, monkeypatch):
    monkeypatch.setattr(model_check, "BATCH_PHOTOS", 10)  # 32 photos: four requests to ml-service
    made = holdout({"plastic": 12, "paper": 12, "metal": 8})
    answers = {s: (c, c) for c, sids in made.items() for s in sids}
    for s in made["paper"][:6]:
        answers[s] = ("cardboard", "paper")  # the served model takes half the paper for cardboard; the new one not
    calls = gate_ml(fake_ml, answers)

    over = client.get("/api/admin/model").json()
    assert over["holdout"]["photos"] == 32 and over["holdout"]["by_class"]["paper"] == 12
    assert over["candidate"]["version"] == "CNN-R-ft@feedbeef" and over["checks"] == []

    r = client.post("/api/admin/model/check").json()
    assert [len(c) for c in calls] == [10, 10, 10, 2]
    assert r["verdict"] == "pass" and r["photos"] == 32 and r["by"] == "admin"
    rep = r["report"]
    assert rep["current"]["accuracy"] == pytest.approx(26 / 32) and rep["candidate"]["accuracy"] == 1.0
    assert rep["current"]["recall"]["paper"] == 0.5 and rep["candidate"]["recall"]["paper"] == 1.0
    assert rep["current"]["bin_accuracy"] == 1.0  # cardboard goes in the blue bin too
    assert rep["fixed"] == 6 and rep["broken"] == 0 and len(rep["changed"]) == 6
    assert rep["changed"][0]["current"] == "cardboard" and rep["changed"][0]["fixed"] is True

    listed = client.get("/api/admin/model").json()["checks"]
    assert [(c["id"], c["verdict"], c["candidate_version"]) for c in listed] == [(r["id"], "pass", "CNN-R-ft@feedbeef")]
    assert client.get(f"/api/admin/model/checks/{r['id']}").json()["report"]["fixed"] == 6


def test_a_worse_candidate_fails_and_unreadable_photos_are_left_out(client, fake_ml, holdout):
    made = holdout({"plastic": 16, "metal": 16})
    answers = {s: (c, c) for c, sids in made.items() for s in sids}
    for s in made["metal"][:4]:
        answers[s] = ("metal", "plastic")  # the new model now calls some cans plastic: metal recall 1 -> 0.75
    gate_ml(fake_ml, answers, unreadable=frozenset(made["plastic"][:1]))
    r = client.post("/api/admin/model/check").json()
    assert r["verdict"] == "fail" and r["photos"] == 31 and r["report"]["unreadable"] == 1
    rules = {x["rule"]: x for x in r["report"]["rules"]}
    assert not rules["macro_f1"]["ok"] and [d["class"] for d in rules["classes"]["dropped"]] == ["metal"]
    assert r["report"]["broken"] == 4


def test_no_holdout_photos_or_a_model_changing_midway_stop_the_test(client, fake_ml, holdout, monkeypatch):
    gate_ml(fake_ml, {})
    login(client, "admin@example.com")
    assert client.post("/api/admin/model/check").json()["detail"]["code"] == "no_holdout_photos"

    monkeypatch.setattr(model_check, "BATCH_PHOTOS", 2)
    made = holdout({"paper": 4})
    gate_ml(fake_ml, {s: ("paper", "paper") for s in made["paper"]}, versions=["CNN-R-ft@feedbeef", "CNN-R-ft@0ther"])
    r = client.post("/api/admin/model/check")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "models_changed"
    assert client.get("/api/admin/model").json()["checks"] == []
