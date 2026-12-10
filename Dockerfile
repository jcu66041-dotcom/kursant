# syntax=docker/dockerfile:1
# ---------------------------------------------------------------------------
# DutyNotify application image (also used for the Celery worker/beat).
# The entrypoint runs Alembic migrations, then starts the given process.
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# System packages required for asyncpg / build tooling.
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

# Non-root user.
RUN useradd --create-home --uid 1000 dutynotify \
    && chown -R dutynotify:dutynotify /app
USER dutynotify

# `PROCESS` selects what to run: bot | worker | beat | migrate.
ENTRYPOINT ["sh", "docker/entrypoint.sh"]
