"""QA: dwa scenariusze E2E na uruchomionych usługach Docker.

1. Świeże wykonanie: upload EKG -> backend -> Celery/Redis -> moduły -> wyniki -> historia.
2. Cache: ponowne zlecenie analizy tego samego sygnału -> ponownie użyte wyniki.

Wymagania: działające kontenery z backendem na localhost:8000 i lokalny
plik data/qa_mitbih_30s.csv (MIT-BIH 100, 30 s, 360 Hz).

Uruchom z głównego katalogu repozytorium:
    uv run --locked pytest tests/e2e/test_qa_docker_e2e.py -v -s

Plik jest przeznaczony do środowiska TESTOWEGO: tworzy w nim nowy sygnał
oraz dwie analizy. Nie uruchamia Dockera ani nie usuwa danych.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

MODULES = ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]
ANALYSIS_BODY = {"channel": 0, "modules": [{"name": "HRV1", "method": "lomb_scargle"}]}
TIMEOUT_SECONDS = 90
POLL_INTERVAL_SECONDS = 0.5


def _get_client() -> httpx.Client:
    url = os.environ.get("QA_E2E_BASE_URL", "http://localhost:8000").rstrip("/")
    return httpx.Client(base_url=url, timeout=30.0)


def _wait_until_finished(client: httpx.Client, analysis_id: str) -> dict:
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while True:
        response = client.get(f"/api/v1/analyses/{analysis_id}")
        assert response.status_code == 200, response.text
        detail = response.json()
        if detail["status"] in {"DONE", "FAILED", "CANCELLED", "PARTIAL"}:
            return detail
        if time.monotonic() >= deadline:
            pytest.fail(f"Analiza {analysis_id} nie zakończyła się w {TIMEOUT_SECONDS} s: {detail}")
        time.sleep(POLL_INTERVAL_SECONDS)


def _start_analysis(client: httpx.Client, signal_id: str) -> dict:
    response = client.post(
        "/api/v1/analyses", json={"signal_id": signal_id, **ANALYSIS_BODY}
    )
    assert response.status_code == 202, response.text
    analysis = response.json()
    assert analysis["signal_id"] == signal_id
    assert [step["module"] for step in analysis["steps"]] == MODULES
    assert [step["requested"] for step in analysis["steps"]] == [False, False, True]
    return analysis


@pytest.fixture(scope="module")
def qa_fresh_analysis():
    """Raz na uruchomienie testów wgraj EKG i wymuś nowy hash wejścia.

    Backend wylicza hash m.in. z nazwy przesłanego pliku i jego bajtów.
    Unikatowa nazwa pliku gwarantuje, że nie dostaniemy starego wyniku
    tylko dlatego, że wcześniej testowaliśmy ten sam fragment MIT-BIH.
    Zawartość sygnału pozostaje niezmieniona.
    """
    csv_path = Path(os.environ.get("QA_E2E_CSV", "data/qa_mitbih_30s.csv"))
    if not csv_path.is_file():
        pytest.fail(f"Brak pliku testowego: {csv_path}")

    with _get_client() as client:
        try:
            ready = client.get("/ready")
        except httpx.RequestError as exc:
            pytest.fail(f"Brak połączenia z backendem Docker: {exc}")
        assert ready.status_code == 200, ready.text
        checks = ready.json()
        assert checks["status"] == "ok", checks
        for service in ("database", "storage", "broker"):
            assert checks["checks"][service] == "ok", checks

        # Unikatowa nazwa, ale identyczny sygnał MIT-BIH w bajtach pliku.
        upload_name = f"qa_mitbih_30s_{uuid4().hex}.csv"
        with csv_path.open("rb") as handle:
            response = client.post(
                "/api/v1/signals",
                files={"files": (upload_name, handle, "text/csv")},
                data={
                    "sampling_frequency": "360",
                    "source": "MIT-BIH 100 / QA E2E",
                    "name": "QA Docker E2E fresh + cache",
                },
            )
        assert response.status_code == 201, response.text
        signal = response.json()
        signal_id = signal["id"]
        assert signal["n_samples"] == 10800
        assert signal["sampling_frequency"] == pytest.approx(360.0)
        assert signal["n_channels"] == 1
        assert signal["duration_s"] == pytest.approx(30.0)
        print(f"\n[QA] Upload OK: signal_id={signal_id}")

        analysis = _start_analysis(client, signal_id)
        detail = _wait_until_finished(client, analysis["id"])
        assert detail["status"] == "DONE", detail
        assert detail["error"] is None, detail
        assert [step["module"] for step in detail["steps"]] == MODULES
        assert all(step["status"] == "DONE" for step in detail["steps"]), detail
        versions = {
            step["module"]: step["module_version"]
            for step in detail["steps"]
        }

        assert versions["R_PEAKS"] == "0.1.0", (
            f"Oczekiwano prawdziwego R_PEAKS, otrzymano: {versions['R_PEAKS']}"
        )
        # Właśnie ten warunek odróżnia uruchomienie od cache.
        assert all(
            step["attempts"] >= 1 and step["reused"] is False
            for step in detail["steps"]
        ), detail
        print("[QA] Świeże wykonanie: 3 etapy DONE, reused=False, attempts>=1")
        return {
            "signal": signal,
            "signal_id": signal_id,
            "analysis_id": analysis["id"],
            "detail": detail,
        }


def test_qa_docker_fresh_analysis_results_and_history(qa_fresh_analysis):
    """Nowa analiza: dane wynikowe, jednostki, sygnał pośredni i historia."""
    run = qa_fresh_analysis
    signal_id, analysis_id = run["signal_id"], run["analysis_id"]
    with _get_client() as client:
        response = client.get(f"/api/v1/analyses/{analysis_id}/results")
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["analysis_id"] == analysis_id
        assert result["signal_id"] == signal_id
        assert result["status"] == "DONE"
        modules = result["results"]
        assert set(modules) == set(MODULES)
        assert all(m["status"] == "DONE" for m in modules.values())
        assert all(m["reused"] is False for m in modules.values())

        filtered = modules["ECG_PREPROCESSING"]["results"]
        assert filtered["n_samples"] == 10800
        assert filtered["signal_ref"].endswith(".npy")

        peaks_result = modules["R_PEAKS"]["results"]
        peaks = peaks_result["r_peaks"]
        assert peaks_result["count"] == len(peaks)
        assert len(peaks) >= 3
        assert peaks == sorted(set(peaks))
        assert all(0 <= p < 10800 for p in peaks)

        hrv = modules["HRV1"]["results"]
        assert hrv["input_source"] == "r_peaks"
        assert hrv["units"]["rr"] == "ms"
        assert hrv["quality"]["n_rr"] == len(peaks) - 1
        expected_rr_ms = [
            (b - a) * 1000 / run["signal"]["sampling_frequency"]
            for a, b in zip(peaks, peaks[1:])
        ]
        assert hrv["rr_ms"] == pytest.approx(expected_rr_ms, abs=0.01)
        assert hrv["time_domain"]["rmssd_ms"] is not None
        # Krótki, 30-sekundowy zapis nie powinien dawać pozornych danych LF/HF.
        warning_codes = {warning["code"] for warning in hrv["warnings"]}
        assert {"SHORT_RECORDING", "TOO_SHORT_FOR_FREQUENCY"} <= warning_codes
        assert hrv["frequency_domain"]["lf"] is None
        assert hrv["frequency_domain"]["hf"] is None

        response = client.get(
            f"/api/v1/analyses/{analysis_id}/steps/ECG_PREPROCESSING/signal",
            params={"max_points": 300},
        )
        assert response.status_code == 200, response.text
        filtered_data = response.json()
        assert 0 < filtered_data["n_points"] <= 300
        assert len(filtered_data["values"]) == filtered_data["n_points"]

        response = client.get(
            "/api/v1/analyses", params={"signal_id": signal_id, "status": "DONE"}
        )
        assert response.status_code == 200, response.text
        assert any(item["id"] == analysis_id for item in response.json()["items"])
        print(
            f"[QA] Fresh E2E PASSED: R={len(peaks)}, RR={len(hrv['rr_ms'])}, "
            f"NN={hrv['quality']['n_nn']}; wynik i historia OK"
        )


def test_qa_docker_cached_analysis_reuses_all_steps(qa_fresh_analysis):
    """Ten sam sygnał i parametry: nowe zlecenie wykorzystuje cache."""
    run = qa_fresh_analysis
    with _get_client() as client:
        again = _start_analysis(client, run["signal_id"])
        assert again["id"] != run["analysis_id"]
        second = _wait_until_finished(client, again["id"])
        assert second["status"] == "DONE", second
        assert second["error"] is None, second
        assert [step["module"] for step in second["steps"]] == MODULES
        assert all(step["status"] == "DONE" for step in second["steps"]), second
        assert all(
            step["reused"] is True and step["attempts"] == 0
            for step in second["steps"]
        ), second

        response_fresh = client.get(f"/api/v1/analyses/{run['analysis_id']}/results")
        response_cached = client.get(f"/api/v1/analyses/{again['id']}/results")
        assert response_fresh.status_code == 200, response_fresh.text
        assert response_cached.status_code == 200, response_cached.text
        original = response_fresh.json()["results"]
        cached = response_cached.json()["results"]
        assert all(cached[name]["reused"] is True for name in MODULES)
        assert all(
            cached[name]["results"] == original[name]["results"]
            for name in MODULES
        )

        response_history = client.get(
            "/api/v1/analyses",
            params={"signal_id": run["signal_id"], "status": "DONE"},
        )
        assert response_history.status_code == 200, response_history.text
        ids = {item["id"] for item in response_history.json()["items"]}
        assert {run["analysis_id"], again["id"]} <= ids
        print("[QA] Cache E2E PASSED: 3 etapy reused=True, attempts=0; wyniki identyczne")
