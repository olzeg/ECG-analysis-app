"""Aplikacja Celery backendu (broker i backend wyników: Redis)."""

from __future__ import annotations

from celery import Celery

from ecg_backend.core.config import Settings, get_settings
from ecg_backend.services.task_queue import RUN_ANALYSIS_TASK
from shared.celery_config import make_json_celery


def make_celery(settings: Settings) -> Celery:
    app = make_json_celery("ecg_backend", settings.redis_url)
    app.conf.update(
        result_expires=24 * 3600,
        task_acks_late=True,  # zadanie wraca do kolejki, gdy worker padnie
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        broker_transport_options={"visibility_timeout": 3600},
        task_default_queue=settings.backend_queue,
        task_routes={RUN_ANALYSIS_TASK: {"queue": settings.backend_queue}},
        worker_hijack_root_logger=False,
    )
    return app


celery_app = make_celery(get_settings())
