"""Worker Celery modułu HRV1 (uruchamiany przez docker-compose).

    celery -A modules.HRV1.celery_app worker -Q hrv1_queue --loglevel=info

Rejestruje jedno zadanie ``hrv1.analyze`` (kontrakt: docs/module-contract.md).
"""

from __future__ import annotations

from modules.HRV1.src.handler import handle
from shared.celery_config import make_module_worker
from shared.contracts.module_contract import MODULE_QUEUES, MODULE_TASK_NAMES, ModuleName

TASK_NAME = MODULE_TASK_NAMES[ModuleName.HRV1]
QUEUE = MODULE_QUEUES[ModuleName.HRV1]

app = make_module_worker("hrv1", TASK_NAME, QUEUE)


@app.task(name=TASK_NAME, shared=False)
def analyze(request: dict) -> dict:
    return handle(request)
