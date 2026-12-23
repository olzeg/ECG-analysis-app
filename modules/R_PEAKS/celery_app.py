"""Worker Celery modułu R_PEAKS (uruchamiany przez docker-compose).

    celery -A modules.R_PEAKS.celery_app worker -Q r_peaks_queue --loglevel=info

Rejestruje jedno zadanie ``r_peaks.analyze`` (kontrakt: docs/module-contract.md).
"""

from __future__ import annotations

from modules.R_PEAKS.src.handler import handle
from shared.celery_config import make_module_worker
from shared.contracts.module_contract import MODULE_QUEUES, MODULE_TASK_NAMES, ModuleName

TASK_NAME = MODULE_TASK_NAMES[ModuleName.R_PEAKS]
QUEUE = MODULE_QUEUES[ModuleName.R_PEAKS]

app = make_module_worker("r_peaks", TASK_NAME, QUEUE)


@app.task(name=TASK_NAME, shared=False)
def analyze(request: dict) -> dict:
    return handle(request)
