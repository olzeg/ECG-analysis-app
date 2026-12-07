"""Worker Celery modułu R_PEAKS (uruchamiany przez docker-compose).

    celery -A modules.R_PEAKS.celery_app worker -Q r_peaks_queue --loglevel=info

Rejestruje jedno zadanie ``r_peaks.analyze`` (kontrakt: docs/module-contract.md).
"""

from __future__ import annotations

import logging
import os

from celery import Celery

from modules.R_PEAKS.src.handler import handle
from shared.contracts.module_contract import MODULE_QUEUES, MODULE_TASK_NAMES, ModuleName

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

TASK_NAME = MODULE_TASK_NAMES[ModuleName.R_PEAKS]
QUEUE = MODULE_QUEUES[ModuleName.R_PEAKS]

redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
app = Celery("r_peaks", broker=redis_url, backend=redis_url)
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
