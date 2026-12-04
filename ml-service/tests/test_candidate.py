"""A retrained model in the candidate folder (Phase 5b): reported by /candidate and compared by /evaluate.

The fake served model answers "plastic" for every photo; the fake candidate answers "metal". The numbers in the
fake meta.json are test values, not real results.
"""

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import MAX_EVAL_PHOTOS, create_app

from .conftest import BINS, CLASS_NAMES, FAKE_IMG_SIZE, build_tiny_cnn, make_settings, photo_bytes


def write_candidate(d: Path, favourite: str = "metal", classes: list[str] = CLASS_NAMES) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    build_tiny_cnn(FAKE_IMG_SIZE, favourite=CLASS_NAMES.index(favourite)).save(d / "best_cnn_robust.keras")
    meta = {
        "class_names": classes,
        "img_size": FAKE_IMG_SIZE,
        "gradcam_layer": "block4b_relu",
        "unsure_below_robust": 0.55,
        "bins": BINS,
        "models": {"cnn_robust": {"run": "CNN-R-ft-test", "file": "best_cnn_robust.keras", "val_macro_f1": 0.5}},
        "retrained": {"date": "2026-11-29", "photos": 120, "base_version": "CNN-test@00000000"},
        "quick_run": True,
    }
    (d / "meta.json").write_text(json.dumps(meta))
    return d


@pytest.fixture
def service(fake_model_dir, tmp_path):
    """The service serving the confident fake CNN ("plastic"), with an empty candidate folder at tmp_path."""
    folder = tmp_path / "candidate"
    with TestClient(create_app(make_settings(fake_model_dir, "cnn", candidate_dir=folder))) as c:
        yield c, folder


def photos(n: int) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", (f"p{i}.jpg", photo_bytes(seed=i), "image/jpeg")) for i in range(n)]


def test_without_a_candidate_there_is_nothing_to_compare(service):
    c, _ = service
    assert c.get("/candidate").json()["present"] is False
    r = c.post("/evaluate", files=photos(1))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "no_candidate"


def test_the_candidate_is_described_and_both_models_answer_every_photo(service):
    c, folder = service
    write_candidate(folder)
    info = c.get("/candidate").json()
    assert info["present"] and info["problem"] is None and info["run"] == "CNN-R-ft-test"
    assert info["same_classes"] is True and info["same_file"] is False and info["quick_run"] is True
    assert info["retrained"]["photos"] == 120

    files = photos(2) + [("files", ("note.txt", b"not a photo", "text/plain"))]
    body = c.post("/evaluate", files=files).json()
    assert body["candidate_version"] == info["version"] and body["current_version"].startswith("CNN-test@")
    first, second, bad = body["results"]
    assert first["current"] == {"class": "plastic", "confidence": pytest.approx(first["current"]["confidence"]),
                                "top_bin": "orange bin"}  # fmt: skip
    assert first["candidate"]["class"] == "metal" and second["candidate"]["class"] == "metal"
    assert bad == {"current": None, "candidate": None, "error": "unsupported_format"}


def test_a_changed_candidate_is_loaded_again(service):
    c, folder = service
    write_candidate(folder, favourite="metal")
    v1 = c.get("/candidate").json()["version"]
    shutil.rmtree(folder)
    write_candidate(folder, favourite="paper")
    v2 = c.get("/candidate").json()["version"]
    assert v1 != v2
    assert c.post("/evaluate", files=photos(1)).json()["results"][0]["candidate"]["class"] == "paper"


def test_a_broken_or_different_candidate_is_refused_with_a_reason(service):
    c, folder = service
    write_candidate(folder)
    (folder / "best_cnn_robust.keras").unlink()  # meta.json without its model file
    info = c.get("/candidate").json()
    assert info["present"] is True and "ModelNotFound" in info["problem"]
    assert "could not be loaded" in c.post("/evaluate", files=photos(1)).json()["detail"]["message"]

    shutil.rmtree(folder)
    write_candidate(folder, classes=list(reversed(CLASS_NAMES)))
    assert c.get("/candidate").json()["same_classes"] is False
    assert c.post("/evaluate", files=photos(1)).json()["detail"]["code"] == "candidate_classes_differ"


def test_too_many_photos_at_once_are_refused(service):
    c, folder = service
    write_candidate(folder)
    files = [("files", (f"p{i}.jpg", b"x", "image/jpeg")) for i in range(MAX_EVAL_PHOTOS + 1)]
    assert c.post("/evaluate", files=files).json()["detail"]["code"] == "too_many_photos"


def test_settings_read_from_the_environment_as_docker_sets_them(monkeypatch):
    """Docker sets MODEL_DIR=/app/models; the candidate folder sits inside it unless CANDIDATE_DIR says otherwise."""
    from app.config import load_settings

    monkeypatch.setenv("MODEL_DIR", "/app/models")
    monkeypatch.delenv("CANDIDATE_DIR", raising=False)
    s = load_settings()
    assert (s.model_dir, s.candidate_dir) == (Path("/app/models"), Path("/app/models/candidate"))
    monkeypatch.setenv("CANDIDATE_DIR", "/elsewhere")
    assert load_settings().candidate_dir == Path("/elsewhere")
