"""QA: zgodność rzeczywistych modułów R_PEAKS -> HRV1 przez ich API HTTP.

Zakres:
- rzeczywisty Pan-Tompkins i rzeczywiste HRV1 (bez mocków),
- przekazanie wyników z jednego kontraktu ModuleResponse do ModuleRequest,
- częstotliwości próbkowania 250, 360 i 500 Hz,
- zgodność sygnału w JSON i sygnału .npy przez signal_ref,
- ostrzeżenia i brak widma przy 10-sekundowym nagraniu.

To NIE jest test uruchomionego Dockera, Celery, Redisa ani PostgreSQL.
Uruchom z katalogu głównego repo:
    uv run --locked pytest tests/integration/test_qa_rpeaks_hrv1_api_flow.py -v
"""

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from modules.HRV1.api import app as hrv1_app
from modules.R_PEAKS.api import app as r_peaks_app
from shared.contracts.module_contract import ModuleResponse
from shared.data_io import save_signal


@pytest.fixture(scope="module")
def demo_ekg():
    """Przykładowy 10-sekundowy sygnał dostarczony w module R_PEAKS."""
    repo = Path(__file__).resolve().parents[2]
    path = repo / "modules" / "R_PEAKS" / "example_request.json"
    request = json.loads(path.read_text(encoding="utf-8"))
    return request, np.asarray(request["signal"], dtype=np.float64)


def sprawdz_odpowiedz(client: TestClient, request: dict) -> ModuleResponse:
    """Sprawdź jednocześnie status HTTP i wspólny kontrakt odpowiedzi."""
    response = client.post("/analyze", json=request)
    assert response.status_code == 200, response.text
    result = ModuleResponse.model_validate(response.json())
    assert result.status == "ok", result.errors
    return result


def przygotuj_hrv_request(r_peaks: ModuleResponse, fs: float, metadata: dict) -> dict:
    """Wynik rzeczywistego R_PEAKS staje się wejściem rzeczywistego HRV1."""
    return {
        "sampling_frequency": fs,
        "method": "lomb_scargle",
        "inputs": {"R_PEAKS": r_peaks.results},
        "metadata": metadata,
    }


@pytest.mark.parametrize("fs", [250.0, 360.0, 500.0])
def test_qa_r_peaks_to_hrv1_preserves_rr_units_at_various_fs(demo_ekg, fs):
    """Dla różnych fs w HRV1 muszą powstać odstępy RR w milisekundach."""
    source, samples = demo_ekg
    original_fs = float(source["sampling_frequency"])
    original_times = np.arange(len(samples)) / original_fs
    new_times = np.arange(int(len(samples) * fs / original_fs)) / fs
    resampled = np.interp(new_times, original_times, samples)
    request_r = {**source, "signal": resampled.tolist(), "sampling_frequency": fs}

    with TestClient(r_peaks_app) as r_client:
        result_r = sprawdz_odpowiedz(r_client, request_r)

    assert result_r.module == "R_PEAKS"
    peaks = result_r.results["r_peaks"]
    assert len(peaks) >= 3
    assert result_r.results["count"] == len(peaks)
    assert peaks == sorted(set(peaks))
    assert all(0 <= index < len(resampled) for index in peaks)

    with TestClient(hrv1_app) as hrv_client:
        result_h = sprawdz_odpowiedz(
            hrv_client,
            przygotuj_hrv_request(result_r, fs, source["metadata"]),
        )

    assert result_h.module == "HRV1"
    hrv = result_h.results
    expected_rr_ms = np.diff(peaks) / fs * 1000.0
    assert hrv["input_source"] == "r_peaks"
    assert hrv["quality"]["n_rr"] == len(peaks) - 1
    assert hrv["rr_ms"] == pytest.approx(expected_rr_ms, abs=0.001)
    assert hrv["time_domain"]["mean_rr_ms"] > 0
    assert hrv["units"]["rr"] == "ms"


def test_qa_inline_and_signal_ref_produce_same_r_peaks(demo_ekg, tmp_path, monkeypatch):
    """Plik .npy z DATA_DIR i JSON z tym samym EKG powinny dać te same piki."""
    source, samples = demo_ekg
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    ref = save_signal(samples, "qa/signals/ekg_demo.npy")
    request_file = {key: value for key, value in source.items() if key != "signal"}
    request_file["signal_ref"] = ref

    with TestClient(r_peaks_app) as r_client:
        inline = sprawdz_odpowiedz(r_client, source)
        from_file = sprawdz_odpowiedz(r_client, request_file)

    assert inline.results["r_peaks"] == from_file.results["r_peaks"]
    assert inline.results["count"] == from_file.results["count"]


def test_qa_short_ekg_warns_instead_of_reporting_spectral_hrv(demo_ekg):
    """Na zbyt krótkim EKG system nie może udawać wiarygodnego widma HRV."""
    source, _ = demo_ekg
    with TestClient(r_peaks_app) as r_client:
        result_r = sprawdz_odpowiedz(r_client, source)
    with TestClient(hrv1_app) as hrv_client:
        result_h = sprawdz_odpowiedz(
            hrv_client,
            przygotuj_hrv_request(
                result_r, float(source["sampling_frequency"]), source["metadata"]
            ),
        )

    hrv = result_h.results
    codes = {warning["code"] for warning in hrv["warnings"]}
    assert "SHORT_RECORDING" in codes
    assert "TOO_SHORT_FOR_FREQUENCY" in codes
    assert hrv["frequency_domain"]["lf"] is None
    assert hrv["frequency_domain"]["hf"] is None
