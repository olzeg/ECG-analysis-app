
"""Worker Celery modułu ECG_PREPROCESSING."""

from __future__ import annotations

import logging
import os

from celery import Celery

from modules.ECG_PREPROCESSING.src.handler import handle
from shared.contracts.module_contract import (
    MODULE_QUEUES,
    MODULE_TASK_NAMES,
    ModuleName,
)

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

TASK_NAME = MODULE_TASK_NAMES[ModuleName.ECG_PREPROCESSING]
QUEUE = MODULE_QUEUES[ModuleName.ECG_PREPROCESSING]

redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

app = Celery(
    "ecg_preprocessing",
    broker=redis_url,
    backend=redis_url,
)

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
