# ml-service

A small FastAPI service that loads the exported Keras model once and classifies photos.
Only the main API (`api/`) calls it; the web app never talks to it directly.

```
photo bytes ─► open_photo (EXIF fix, RGB, checks) ─► centre crop 128×128 (or zoom search)
            ─► CNN (standardises 0–255 pixels itself) ─► probabilities ─► top-3, bin, "not sure"
```

| File | What it does |
|---|---|
| `app/preprocessing.py` | Image decoding and preprocessing, ported unchanged from notebooks 01 and 02 |
| `app/model.py` | Loads `meta.json` + the model; `predict`, `zoom_search`, `grad_cam`, `overlay`, `verdict` ported from notebook 02 |
| `app/main.py` | The HTTP endpoints, upload limits, timeout and error messages |
| `app/config.py` | Settings from environment variables |
| `tests/` | pytest: preprocessing, model, HTTP API and the parity test against notebook 02 |

## Endpoints

| Method and path | Returns |
|---|---|
| `GET /health` | `{"status": "ok", "model_version": ...}` |
| `GET /model` | Classes, bins, threshold, test metrics and version, all from `meta.json` |
| `POST /predict` (form field `file`; query `zoom`, `tta`) | `model_version`, `top3`, `bin`, `confidence`, `unsure`, `threshold`, `crop_box`, `zoomed`, all `probs`, `dhash`, `latency_ms`; the bin-level answer `top_bin`, `bin_confidence`, `bin_unsure`; `battery_chance`, `battery_warning` |
| `POST /explain` (form field `file`; query `class_index`, `zoom`) | Grad-CAM overlay as a PNG (`X-Class`, `X-Model-Version` headers) |
| `GET /candidate` | The retrained model waiting in `models/candidate/` (notebook 04), if any: version, whether it has the same classes, what notebook 04 recorded (`retrained`), `quick_run`, or why it could not be loaded. It is never used for scans |
| `POST /evaluate` (form field `files`, up to 64) | Each photo answered by the served model and by the candidate (`class`, `confidence`, `top_bin`), as a scan without zoom; an unreadable photo gets `error` instead. The main API scores the answers against reviewed labels (Phase 5b) |

Interactive docs: http://localhost:8001/docs once the service runs.

The candidate folder is `models/candidate/` (set `CANDIDATE_DIR` to move it). The service loads it on first use and
again whenever its files change, so a new candidate needs no restart when running from a checkout; in Docker the
folder is copied into the image, so rebuild (`docker compose up -d --build ml-service`).

Errors always look like `{"detail": {"code": "...", "message": "..."}}`:

| HTTP | `code` | When |
|---|---|---|
| 413 | `file_too_large` | Upload bigger than `MAX_UPLOAD_MB` (default 8) |
| 413 | `image_too_large` | More pixels than `MAX_IMAGE_MEGAPIXELS` (default 60) |
| 415 | `unsupported_format` | Not a JPEG, PNG, WebP, BMP or HEIC image (checked on the decoded file, not its name) |
| 422 | `corrupt_image`, `empty_file`, `bad_class_index` | Damaged or empty file, or a class index out of range |
| 422 | `too_many_photos` | More than 64 photos sent to `/evaluate` at once |
| 409 | `no_candidate`, `candidate_classes_differ` | `/evaluate` with no loadable candidate, or one with different classes |
| 504 | `timeout` | Prediction took longer than `INFERENCE_TIMEOUT_S` (default 30) |

## Try it

With the service running (`docker compose up --build` from the repo root):

```bash
curl -F "file=@my_photo.jpg" "http://localhost:8001/predict"
```

```bash
curl -F "file=@my_photo.jpg" -o heatmap.png "http://localhost:8001/explain?zoom=false"
```

## Develop without Docker

Needs Python 3.12. From the `ml-service` folder:

```bash
python -m venv .venv
```

Activate it: `.venv\Scripts\Activate.ps1` in PowerShell, or `source .venv/bin/activate` on macOS/Linux. Then:

```bash
pip install -r requirements-dev.lock
```

The lock holds every package at the exact version CI and the Docker image use. To add or update a package,
edit `requirements.txt` (or `requirements-dev.txt` for test tools), then run `sh scripts/lock-python.sh` from
the repository root (it needs [uv](https://docs.astral.sh/uv/): `pip install uv`).

```bash
pytest
```

```bash
uvicorn app.main:app --reload --port 8001
```

The tests do not need the real model: they build a tiny Keras model with the same layer names.
`ruff check .` and `ruff format .` keep the code style the same as in CI.
