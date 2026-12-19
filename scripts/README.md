# scripts/

- `lock-python.sh`: rewrites `requirements.lock` and `requirements-dev.lock` for `api/` and `ml-service/` from
  their requirements files. Run it after editing a requirements file; CI fails if a lock is out of date.
- Demo data is `python -m app.cli seed-demo` in `api/` (see the main README).
