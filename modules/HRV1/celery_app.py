"""Worker Celery modułu HRV1 (uruchamiany przez docker-compose).

    celery -A modules.HRV1.celery_app worker -Q hrv1_queue --loglevel=info

Rejestruje jedno zadanie ``hrv1.analyze`` (kontrakt: docs/module-contract.md).
"""

from __future__ import annotations

import logging
import os

from celery import Celery

from modules.HRV1.src.handler import handle
from shared.contracts.module_contract import MODULE_QUEUES, MODULE_TASK_NAMES, ModuleName

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

TASK_NAME = MODULE_TASK_NAMES[ModuleName.HRV1]
QUEUE = MODULE_QUEUES[ModuleName.HRV1]

redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
app = Celery("hrv1", broker=redis_url, backend=redis_url)
app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_default_queue=QUEUE,
    task_routes={TASK_NAME: {"queue": QUEUE}},
    worker_prefetch_multiplier=1,
)


@app.task(name=TASK_NAME)
def analyze(request: dict) -> dict:
    return handle(request)
