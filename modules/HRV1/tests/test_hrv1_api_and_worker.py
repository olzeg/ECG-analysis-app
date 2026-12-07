"""Samodzielne API HTTP oraz rejestracja zadania Celery."""

from fastapi.testclient import TestClient

from modules.HRV1.api import app
from modules.HRV1.celery_app import QUEUE, TASK_NAME
from modules.HRV1.celery_app import analyze as celery_task
from modules.HRV1.celery_app import app as celery_app

from .conftest import make_request

client = TestClient(app)


def test_health_and_version():
    assert client.get("/health").json()["status"] == "ok"
    v = client.get("/version").json()
    assert v["module"] == "HRV1" and set(v["methods"]) == {"dft", "lomb_scargle", "welch"}


def test_analyze_ok(peaks_10min):
    r = client.post("/analyze", json=make_request(peaks_10min, method="dft"))
    assert r.status_code == 200
    assert r.json()["results"]["frequency_domain"]["method"] == "dft"


def test_analyze_data_error_is_422():
    r = client.post("/analyze", json=make_request([1]))
    assert r.status_code == 422 and r.json()["status"] == "error"


def test_celery_task_registered_on_hrv1_queue():
    assert TASK_NAME == "hrv1.analyze" and QUEUE == "hrv1_queue"
    assert TASK_NAME in celery_app.tasks


def test_celery_task_runs_locally(peaks_10min):
    resp = celery_task.apply(args=[make_request(peaks_10min)]).get()   # bez brokera (eager)
    assert resp["status"] == "ok"
