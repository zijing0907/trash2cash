# Main API image. Build context is the api/ folder:  docker build -t trash2cash-api api
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MEDIA_DIR=/data/media

WORKDIR /app

# Every package at the exact version in the lock and nothing else, so a new release upstream cannot change the
# image (scripts/lock-python.sh writes the lock); pip check fails the build if the lock is ever incomplete
COPY requirements.lock .
RUN pip install --no-deps -r requirements.lock && pip check

COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app

RUN useradd --create-home appuser && mkdir -p /data/media && chown -R appuser /data
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=4)"

# Bring the database schema up to date, then serve
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
