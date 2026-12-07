"""Celery application factory."""
from __future__ import annotations

from celery import Celery

from litelord.config import get_settings


def create_celery_app() -> Celery:
    settings = get_settings()
    app = Celery(
        "litelord",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
        include=["litelord.worker.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,          # re-queue on worker crash
        worker_prefetch_multiplier=1,  # one task at a time per worker (safe for Docker ops)
        task_soft_time_limit=300,      # 5 min soft limit
        task_time_limit=360,           # 6 min hard kill
    )
    return app


celery_app = create_celery_app()
