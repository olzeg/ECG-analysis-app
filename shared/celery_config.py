"""Wspólne ustawienia transportu Celery dla backendu i modułów."""

from __future__ import annotations

import logging
import os

from celery import Celery

DEFAULT_REDIS_URL = "redis://localhost:6379/0"
DEFAULT_LOG_LEVEL = "INFO"


def make_json_celery(name: str, redis_url: str | None = None) -> Celery:
    if redis_url is None:
        redis_url = os.environ.get("REDIS_URL", DEFAULT_REDIS_URL)
    app = Celery(name, broker=redis_url, backend=redis_url)
    app.conf.update(task_serializer="json", result_serializer="json", accept_content=["json"])
    return app


def make_module_worker(name: str, task_name: str, queue: str) -> Celery:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", DEFAULT_LOG_LEVEL))
    app = make_json_celery(name)
    app.conf.update(
        task_default_queue=queue,
        task_routes={task_name: {"queue": queue}},
        worker_prefetch_multiplier=1,
    )
    return app
