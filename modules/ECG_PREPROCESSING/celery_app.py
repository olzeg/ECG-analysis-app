
"""Worker Celery modułu ECG_PREPROCESSING."""

from __future__ import annotations

from modules.ECG_PREPROCESSING.src.handler import handle
from shared.celery_config import make_module_worker
from shared.contracts.module_contract import (
    MODULE_QUEUES,
    MODULE_TASK_NAMES,
    ModuleName,
)

TASK_NAME = MODULE_TASK_NAMES[ModuleName.ECG_PREPROCESSING]
QUEUE = MODULE_QUEUES[ModuleName.ECG_PREPROCESSING]

app = make_module_worker("ecg_preprocessing", TASK_NAME, QUEUE)


@app.task(name=TASK_NAME, shared=False)
def analyze(request: dict) -> dict:
    return handle(request)
