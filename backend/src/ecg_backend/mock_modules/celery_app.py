"""Worker Celery z uproszczonymi modułami (profil ``mock`` w docker-compose).

celery -A ecg_backend.mock_modules.celery_app worker -Q ecg_queue,r_peaks_queue,hrv1_queue
"""

from __future__ import annotations

import os

from celery import Celery

from ecg_backend.mock_modules import algorithms

redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
app = Celery("mock_modules", broker=redis_url, backend=redis_url)
app.conf.update(task_serializer="json", result_serializer="json", accept_content=["json"])


@app.task(name="ecg_preprocessing.analyze")
def ecg_preprocessing(request: dict) -> dict:
    return algorithms.ecg_preprocessing(request)


@app.task(name="r_peaks.analyze")
def r_peaks(request: dict) -> dict:
    return algorithms.r_peaks(request)


@app.task(name="hrv1.analyze")
def hrv1(request: dict) -> dict:
    return algorithms.hrv1(request)
