"""Worker Celery z uproszczonymi modułami (profil ``mock`` w docker-compose).

celery -A ecg_backend.mock_modules.celery_app worker -Q ecg_queue,r_peaks_queue,hrv1_queue
"""

from __future__ import annotations

from ecg_backend.mock_modules import algorithms
from shared.celery_config import make_json_celery
from shared.contracts.module_contract import MODULE_TASK_NAMES, ModuleName

app = make_json_celery("mock_modules")


# Atrapy używają tych samych nazw zadań co prawdziwe moduły.
# Każde zadanie rejestrujemy tylko na tej instancji Celery.
@app.task(name=MODULE_TASK_NAMES[ModuleName.ECG_PREPROCESSING], shared=False)
def ecg_preprocessing(request: dict) -> dict:
    return algorithms.ecg_preprocessing(request)


@app.task(name=MODULE_TASK_NAMES[ModuleName.R_PEAKS], shared=False)
def r_peaks(request: dict) -> dict:
    return algorithms.r_peaks(request)


@app.task(name=MODULE_TASK_NAMES[ModuleName.HRV1], shared=False)
def hrv1(request: dict) -> dict:
    return algorithms.hrv1(request)
