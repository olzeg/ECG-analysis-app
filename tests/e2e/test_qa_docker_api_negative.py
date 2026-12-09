"""QA: czarnoskrzynkowe testy negatywne API uruchomionego Docker Compose.

Zakres: walidacja uploadu i parametrów, brak zasobów, kontrakt błędu,
brak nowych analiz po odrzuconych żądaniach oraz konflikt idempotencji.

Uruchom (przy działającym backendzie i bazie na Dockerze):
    uv run --locked pytest tests/e2e/test_qa_docker_api_negative.py -v -s

Testy komunikują się przez HTTP. Nie używają lokalnej bazy testowej,
nie modyfikują kodu aplikacji i nie usuwają danych. Jeden poprawny sygnał
syntetyczny jest wgrywany do testowej bazy jako fixture; test idempotencji
tworzy jedną analizę, która może być obsłużona przez workery asynchronicznie.
"""

from __future__ import annotations

import math
import os
from uuid import uuid4

import httpx
import pytest

API = "/api/v1"
FS = 250


def _csv_ecg(seconds: float = 12.0) -> bytes:
    """Prosty, zmienny sygnał SYNTETYCZNY (nie służy do walidacji medycznej)."""
    n = round(FS * seconds)
    lines = ["time,lead0"]
    for i in range(n):
        t = i / FS
        value = 0.3 * math.sin(2 * math.pi * 1.1 * t) + 0.08 * math.sin(2 * math.pi * 6 * t)
        lines.append(f"{t:.6f},{value:.6f}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _assert_error(response: httpx.Response, status: int, code: str) -> dict:
    """Sprawdza nie tylko HTTP status, ale wspólny kontrakt błędu API."""
    assert response.status_code == status, response.text
    payload = response.json()
    assert isinstance(payload, dict) and isinstance(payload.get("error"), dict), payload
    error = payload["error"]
    assert error.get("code") == code, payload
    assert isinstance(error.get("message"), str) and error["message"].strip(), payload
    assert isinstance(error.get("details"), dict), payload
    assert isinstance(error.get("request_id"), str) and error["request_id"].strip(), payload
    assert response.headers.get("X-Request-ID"), response.headers
    return error


@pytest.fixture(scope="module")
def client():
    base_url = os.environ.get("QA_E2E_BASE_URL", "http://localhost:8000").rstrip("/")
    with httpx.Client(base_url=base_url, timeout=30.0) as connection:
        try:
            response = connection.get("/ready")
        except httpx.RequestError as exc:
            pytest.fail(f"Backend Docker niedostępny pod {base_url}: {exc}")
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "ok", response.text
        yield connection


@pytest.fixture(scope="module")
def valid_signal_id(client):
    """Jeden poprawny sygnał testowy, niezależny od plików MIT-BIH."""
    file_name = f"qa_negative_{uuid4().hex}.csv"
    response = client.post(
        f"{API}/signals",
        files={"files": (file_name, _csv_ecg(), "text/csv")},
        data={"sampling_frequency": str(FS), "source": "QA synthetic, not clinical"},
    )
    assert response.status_code == 201, response.text
    signal = response.json()
    assert signal["n_samples"] == 12 * FS
    assert signal["n_channels"] == 1
    return signal["id"]


@pytest.mark.parametrize(
    "filename,content,form,status,code",
    [
        ("bad.pdf", b"%PDF-1.7", {}, 415, "UNSUPPORTED_FORMAT"),
        ("empty.csv", b"", {"sampling_frequency": "250"}, 422, "CSV_PARSE_ERROR"),
        ("missing_fs.csv", _csv_ecg(), {}, 422, "MISSING_SAMPLING_FREQUENCY"),
        ("short.csv", _csv_ecg(3.0), {"sampling_frequency": "250"}, 422, "SIGNAL_TOO_SHORT"),
        ("bad_fs.csv", _csv_ecg(), {"sampling_frequency": "-250"}, 422, "VALIDATION_ERROR"),
    ],
    ids=["unsupported-extension", "empty-csv", "missing-frequency", "too-short", "invalid-frequency"],
)
def test_qa_rejects_bad_upload_without_creating_signal(client, filename, content, form, status, code):
    """Błędny upload nie może zapisać sygnału w bazie."""
    before = client.get(f"{API}/signals").json()["total"]
    response = client.post(
        f"{API}/signals",
        files={"files": (filename, content, "application/octet-stream")},
        data=form,
    )
    _assert_error(response, status, code)
    after = client.get(f"{API}/signals").json()["total"]
    assert after == before, f"Niepoprawny upload zmienił liczbę sygnałów: {before} -> {after}"


def test_qa_missing_file_returns_structured_validation_error(client):
    _assert_error(client.post(f"{API}/signals"), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize(
    "route,code",
    [
        (f"{API}/signals/qa-id-does-not-exist", "SIGNAL_NOT_FOUND"),
        (f"{API}/analyses/qa-id-does-not-exist", "ANALYSIS_NOT_FOUND"),
        (f"{API}/analyses/qa-id-does-not-exist/results", "ANALYSIS_NOT_FOUND"),
    ],
    ids=["signal-404", "analysis-404", "results-404"],
)
def test_qa_nonexistent_resources_return_404(client, route, code):
    _assert_error(client.get(route), 404, code)


def test_qa_invalid_channel_for_signal_data(client, valid_signal_id):
    response = client.get(f"{API}/signals/{valid_signal_id}/data", params={"channel": 99})
    _assert_error(response, 422, "INVALID_CHANNEL")


def test_qa_invalid_downsample_parameter(client, valid_signal_id):
    response = client.get(f"{API}/signals/{valid_signal_id}/data", params={"max_points": 2})
    _assert_error(response, 422, "VALIDATION_ERROR")


def test_qa_annotations_not_found(client, valid_signal_id):
    response = client.get(f"{API}/signals/{valid_signal_id}/annotations")
    _assert_error(response, 404, "ANNOTATIONS_NOT_FOUND")


@pytest.mark.parametrize(
    "variant,status,code",
    [
        ("missing-signal", 404, "SIGNAL_NOT_FOUND"),
        ("invalid-channel", 422, "INVALID_CHANNEL"),
        ("unknown-module", 422, "UNKNOWN_MODULE"),
        ("unknown-method", 422, "UNKNOWN_METHOD"),
        ("duplicate-module", 422, "DUPLICATE_MODULE"),
        ("empty-modules", 422, "VALIDATION_ERROR"),
    ],
)
def test_qa_rejects_invalid_analysis_without_creating_job(client, valid_signal_id, variant, status, code):
    """Odrzucone zlecenie nie powinno trafiać do historii analiz sygnału."""
    base = {"signal_id": valid_signal_id, "channel": 0, "modules": [{"name": "HRV1"}]}
    body = dict(base)
    if variant == "missing-signal":
        body["signal_id"] = "qa-id-does-not-exist"
    elif variant == "invalid-channel":
        body["channel"] = 99
    elif variant == "unknown-module":
        body["modules"] = [{"name": "HRV2_DOES_NOT_EXIST"}]
    elif variant == "unknown-method":
        body["modules"] = [{"name": "R_PEAKS", "method": "qa_method_does_not_exist"}]
    elif variant == "duplicate-module":
        body["modules"] = [{"name": "HRV1"}, {"name": "HRV1"}]
    elif variant == "empty-modules":
        body["modules"] = []

    before_response = client.get(f"{API}/analyses", params={"signal_id": valid_signal_id})
    assert before_response.status_code == 200, before_response.text
    before = before_response.json()["total"]
    response = client.post(f"{API}/analyses", json=body)
    _assert_error(response, status, code)
    after_response = client.get(f"{API}/analyses", params={"signal_id": valid_signal_id})
    assert after_response.status_code == 200, after_response.text
    assert after_response.json()["total"] == before


def test_qa_idempotency_conflict_returns_409(client, valid_signal_id):
    """Powtórne żądanie z tym samym kluczem nie tworzy drugiej analizy,
    a ten sam klucz z inną treścią zwraca konflikt.
    """
    key = f"qa-negative-{uuid4().hex}"
    body = {"signal_id": valid_signal_id, "channel": 0, "modules": [{"name": "HRV1"}]}
    headers = {"Idempotency-Key": key}

    first = client.post(f"{API}/analyses", json=body, headers=headers)
    assert first.status_code == 202, first.text
    first_id = first.json()["id"]

    replay = client.post(f"{API}/analyses", json=body, headers=headers)
    assert replay.status_code == 202, replay.text
    assert replay.json()["id"] == first_id
    assert replay.headers.get("Idempotent-Replayed") == "true"

    changed = {**body, "modules": [{"name": "R_PEAKS"}]}
    conflict = client.post(f"{API}/analyses", json=changed, headers=headers)
    error = _assert_error(conflict, 409, "IDEMPOTENCY_KEY_REUSED")
    assert error["details"].get("analysis_id") == first_id
    print("\n[QA] Idempotency: replay=202 (ten sam ID), konflikt=409 (bez nowej analizy)")
