#!/bin/sh
# ---------------------------------------------------------------------------
# DutyNotify container entrypoint.
#   PROCESS=migrate  -> run Alembic migrations and exit.
#   PROCESS=bot      -> run migrations, then start the Telegram bot.
#   PROCESS=worker   -> start the Celery worker.
#   PROCESS=beat     -> start Celery Beat.
# ---------------------------------------------------------------------------
set -e

run_migrations() {
  echo "[entrypoint] Running database migrations..."
  alembic upgrade head
}

case "${PROCESS:-bot}" in
  migrate)
    run_migrations
    ;;
  bot)
    run_migrations
    echo "[entrypoint] Starting Telegram bot..."
    exec python -m app.main
    ;;
  worker)
    echo "[entrypoint] Starting Celery worker..."
    exec celery -A app.core.celery_app:celery_app worker \
      --loglevel="${LOG_LEVEL:-INFO}" --concurrency=4
    ;;
  beat)
    echo "[entrypoint] Starting Celery Beat..."
    exec celery -A app.core.celery_app:celery_app beat \
      --loglevel="${LOG_LEVEL:-INFO}"
    ;;
  *)
    echo "Unknown PROCESS: ${PROCESS}" >&2
    exit 1
    ;;
esac
