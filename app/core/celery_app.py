"""Celery application and periodic beat schedule.

Redis is the broker and result backend (see ``.env.example``). The two periodic
tasks — outbox dispatch and notification delivery — implement the "background
worker" half of the architecture; the bot never does this work inline.
"""

from __future__ import annotations

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "dutynotify",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.core.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
)

celery_app.conf.beat_schedule = {
    "dispatch-outbox-events": {
        "task": "app.core.tasks.dispatch_outbox",
        "schedule": 10.0,
    },
    "expand-notification-batches": {
        "task": "app.core.tasks.expand_notification_batches",
        "schedule": 15.0,
    },
    "deliver-notifications": {
        "task": "app.core.tasks.deliver_notifications",
        "schedule": 15.0,
    },
    "send-duty-reminders": {
        "task": "app.core.tasks.send_duty_reminders",
        "schedule": 60.0,
    },
    "archive-lost-found-items": {
        "task": "app.core.tasks.archive_lost_found_items",
        "schedule": 3600.0,
    },
}
