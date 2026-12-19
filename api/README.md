# api/

The main API (FastAPI, SQLAlchemy 2, Alembic, PostgreSQL). The web app talks only to this service; it
calls `ml-service` over internal HTTP for the model. Everything is under `/api`, so one web server can
serve the web app and proxy `/api` here (no CORS needed).

| File | What it does |
|---|---|
| `app/main.py` | App factory, upload-size check, error shape |
| `app/routers/auth.py` | Sign up, log in, log out, current user |
| `app/routers/scans.py` | Scan a photo, Grad-CAM, label (confirm/correct), donated photos, history, summary |
| `app/routers/meta.py` | Model info (cached from ml-service) and health |
| `app/ml_client.py` | Calls ml-service; turns its failures into clear errors |
| `app/security.py` | Argon2id passwords, signed session cookie, role checks |
| `app/ratelimit.py` | Per-IP limit on the endpoints that run the model |
| `app/models.py` | Tables: users, scans, streams, drop points, containers, deposits, the points ledger, rewards, redemptions, pickups |
| `app/points.py` | Member codes, deposits, balances, redemptions |
| `app/forecast.py`, `app/board.py` | The fill forecast and pickup run (pure functions), and the admin board built from them |
| `app/cli.py`, `app/demo.py` | `python -m app.cli create-user` and `seed-demo` |
| `migrations/` | Alembic migrations (`alembic upgrade head` runs on container start) |

## Endpoints

| Method and path | Who | What |
|---|---|---|
| `POST /api/auth/register` | anyone | Create a resident account and log in (`email`, `password` ≥ 8 chars, `display_name`) |
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | | Session in an httpOnly cookie |
| `POST /api/auth/forgot` | anyone | `{"email"}`: e-mails a link to set a new password (works once, for an hour). Always the same answer, so it never says whether an e-mail has an account; 3 links an hour per account, 5 requests a minute per IP. Without `SMTP_HOST` the link goes to the log |
| `GET /api/auth/reset/{token}`, `POST /api/auth/reset` | anyone with the link | Check a link; `{"token", "password"}` sets the password, signs out every other session and logs this browser in. 410 when the link is used or expired |
| `POST /api/auth/password` | logged in | `{"current", "password"}`: a new password; other devices are signed out, this one stays |
| `GET /api/me/export` | logged in | A zip of everything stored about the person: account, scans and donated photos, drop-offs, points, vouchers, bin reports, home pickups, certificates, notifications (PDPA access) |
| `POST /api/me/delete` | logged in | `{"password"}`: deletes the account (photos and notifications deleted, open pickups cancelled, address removed, the row anonymised so weighed totals still add up). 409 for the only admin |
| `GET /api/me/notifications?before=&limit=` | logged in | Own notifications, newest first, paged (`items`, `unread`, `next_before`) |
| `GET /api/me/notifications/unread` | logged in | What the bell shows: how many are unread and the newest unread one. The web app asks every 30 s while the tab is in front |
| `POST /api/me/notifications/read` | logged in | `{"up_to": id}`: marks that one and every older one read; one that arrived since stays unread |
| `PUT /api/me/notifications/settings` | logged in | `{"email": true}`: also e-mail the notifications about things that happen while away (off by default; `email_notifications` on `/api/auth/me`) |
| `POST /api/admin/users/{id}/reset-link` | admin | A one-time link to set a new password, valid for a day, to hand over in person when e-mail is not an option |
| `POST /api/scans` | anyone (guests too) | Form: `file`, `zoom`, `donate`. Returns the stored scan (with the bin-level answer `top_bin`, `bin_confidence`, `bin_unsure`) plus `class_index`, `threshold`, `crop_box`, `battery_chance`, `battery_warning` |
| `POST /api/explain` | anyone | Form: `file`, `class_index`, `zoom`. Grad-CAM PNG |
| `PUT /api/scans/{id}/label` | the scan's owner | `{"label": "<class>" or "other"}`: what the item really is |
| `DELETE /api/scans/{id}/photo` | the scan's owner | Deletes a donated photo (withdraw consent) |
| `GET /api/scans?before=&limit=` | logged in | Own scans, newest first, paged |
| `GET /api/scans/summary` | logged in | Own scans per bin |
| `GET /api/model` | anyone | Classes, bins, threshold and test metrics of the served model |
| `GET /api/health` | anyone | Database and ml-service status |
| `GET /api/streams`, `GET /api/points` | anyone | The bins (points and buy-back price per kg) and the drop-off points |
| `GET /api/me/card`, `GET /api/me/points`, `GET /api/me/redemptions` | logged in | Member code and balance, the points ledger, vouchers |
| `GET /api/rewards`, `POST /api/rewards/{id}/redeem` | anyone / logged in | Rewards; redeeming locks the user's row, then checks balance and stock |
| `GET /api/operator/residents/{code}`, `POST /api/operator/deposits`, `GET /api/operator/deposits` | operator, admin | Find a member, record weighed bins (points added in the same commit), today's deposits |
| `GET /api/operator/vouchers/{code}`, `POST /api/operator/vouchers/{code}/collect` | operator, admin | Check a voucher; hand the reward over (a conditional update, so a code is collected once) |
| `GET /api/admin/board`, `POST /api/admin/pickups` | admin | Fill, forecast and today's run for every bin; record emptied bins |
| `GET/POST/PUT /api/admin/points` | admin | Drop-off points: name, address, map position, bins and sizes, open or closed |
| `GET /api/map` | anyone | Open drop-off points, each bin's fill (weighed drop-offs since it was emptied) and corrected fill, when it was last weighed into or emptied, reports that still count (how many people, not who), and the forecast |
| `POST /api/admin/jobs`, `GET /api/admin/jobs`, `POST /api/admin/jobs/{id}/cancel` | admin | Offer points to collectors (one open job per point), follow jobs, withdraw one |
| `GET /api/collector/jobs`, `POST /api/collector/jobs/{id}/take`, `POST .../release` | collector | Open jobs, mine and done this week; take one (a conditional update: only one collector gets it); hand it back before starting |
| `POST /api/collector/jobs/{id}/items/{item}/collect`, `POST .../skip` | collector | Form: `weight_kg` and `photo` (the empty bin): records a measured pickup next to what was weighed in. Or skip with a reason |
| `GET /api/pickups/{id}/photo` | admin, the collector who took it | The photo of the emptied bin |
| `POST /api/reports` | logged in | Form: `point_id`, `stream_key`, `level` (`full` or `overflowing`), optional `photo`. Once per person per bin every 6 hours, at most 20 a day |
| `GET /api/reports/{id}/photo` | admin | A report's photo |
| `POST /api/home-pickups`, `GET /api/home-pickups/mine`, `POST .../{id}/cancel` | logged in | Book a home pickup (form: `streams`, `rough_kg`, `address`, `lat`, `lng`, `day`, `slot`, `note`, `photo`; 5 to 500 kg, up to 14 days ahead, two open at a time); see and cancel your own |
| `GET /api/collector/home-pickups`, `POST .../{id}/take`, `.../release`, `.../collect`, `.../missed` | collector | Waiting pickups by area only; take one (only one collector can); weigh per bin at the door (points for the resident); or say why it was missed |
| `GET /api/home-pickups/{id}/photo` | the resident, admins, the collector who took it | The resident's photo of the items |
| `GET /api/admin/home-pickups` | admin | Open pickups and the last two weeks' |
| `GET /api/community` | anyone | This month's weighed-in totals, the last 8 weeks, by drop-off point (and home pickups) and by bin |
| `GET /api/community/confusion?point_id=` | anyone | From 90 days of signed-in scans: items asked about most, model/people disagreements, "something else"; rows need 3 different people |
| `GET /api/review/queue?limit=` | reviewer, admin | Donated photos not yet reviewed, the most suspicious first (with why: flags), each with its group of near-identical photos and their weighted vote, and the author's trust; plus the figures for the page |
| `POST /api/review/{scan_id}`, `POST .../undo` | reviewer, admin | `{"decision": "accept" / "relabel" / "reject", "label", "note"}`; answers with what was saved (a relabel to the person's own label is an acceptance). The same reviewer can undo within 10 minutes |
| `GET /api/review/{scan_id}/photo` | reviewer, admin | The donated photo |
| `GET /api/review/export.zip?include_trusted=` | reviewer, admin | Training data: `train/<class>/` photos, `labels.csv` (label, where it came from, group) and a README. Holdout groups, ties, rejected and unreviewed photos are left out; `include_trusted=true` adds unreviewed labels from trusted people, marked as such |
| `GET /api/admin/model` | admin | The served model, the candidate waiting in ml-service (if any), the reviewed holdout photos ready for a test (by item), the rule, and the last 10 tests |
| `POST /api/admin/model/check`, `GET /api/admin/model/checks/{id}` | admin | Test the candidate: both models answer every holdout photo (in batches under ml-service's upload limit); scores, the rule and what each part found, and the photos the models disagree on. Kept in `model_checks`. 409 if there are no holdout photos or a model changed during the test |
| `PUT /api/admin/streams/{key}`, `GET/POST/PUT /api/admin/rewards`, `GET /api/admin/staff`, `PUT /api/admin/users/{id}/role` | admin | Rates and prices, rewards, roles |

Interactive docs: http://localhost:8000/api/docs.
Errors always look like `{"detail": {"code": "...", "message": "..."}}`, as in ml-service.

## Develop without Docker

Needs Python 3.12 and a PostgreSQL database (or `docker compose up db` from the repo root). From the `api` folder:

```bash
python -m venv .venv
```

Activate it (`.venv\Scripts\Activate.ps1` in PowerShell, `source .venv/bin/activate` elsewhere), then:

```bash
pip install -r requirements-dev.lock
```

The lock holds every package at the exact version CI and the Docker image use. To add or update a package,
edit `requirements.txt` (or `requirements-dev.txt` for test tools), then run `sh scripts/lock-python.sh` from
the repository root (it needs [uv](https://docs.astral.sh/uv/): `pip install uv`).

```bash
alembic upgrade head
```

```bash
uvicorn app.main:app --reload --port 8000
```

Tests use an in-memory SQLite database and a fake ml-service, so they need neither:

```bash
pytest
```

To run them against PostgreSQL instead, set `TEST_DATABASE_URL` (CI does this), for example
`postgresql+psycopg://trash2cash:trash2cash@localhost:5432/trash2cash_test`.

After changing `app/models.py`, create a migration and check it:

```bash
alembic revision --autogenerate -m "what changed"
```
