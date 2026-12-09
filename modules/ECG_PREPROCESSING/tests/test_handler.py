
"""Testy integracyjne handlera ECG_PREPROCESSING."""

import numpy as np
import pytest

from modules.ECG_PREPROCESSING.src.handler import handle
from shared.data_io.signal_store import load_signal, save_signal


@pytest.fixture
def input_request(tmp_path, monkeypatch):
    """Przygotowuje sygnał wejściowy i poprawne żądanie."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    monkeypatch.setenv("DATA_DIR", str(data_dir))

    fs = 250.0
    time = np.arange(0, 10, 1 / fs)
    signal = np.sin(2 * np.pi * 1.0 * time) + 0.3 * np.sin(
        2 * np.pi * 60.0 * time
    )

    signal_ref = "signals/test/raw.npy"
    save_signal(signal.reshape(-1, 1), signal_ref)

    request = {
        "signal_ref": signal_ref,
        "sampling_frequency": fs,
        "channel": 0,
        "method": "butterworth_bandpass",
        "params": {},
        "output_prefix": "results/test/pre",
        "metadata": {
            "signal_id": "test",
            "analysis_id": "analysis-test",
        },
    }

    return request, signal_ref, signal, data_dir


def test_handle_success(input_request):
    """Handler powinien zwrócić poprawną odpowiedź i zapisać wynik."""
    request, _, original_signal, data_dir = input_request

    response = handle(request)

    assert response["status"] == "ok"
    assert response["module"] == "ECG_PREPROCESSING"

    results = response["results"]

    assert results["method"] == "butterworth_bandpass"
    assert results["n_samples"] == len(original_signal)
    assert results["sampling_frequency"] == 250.0
    assert results["signal_ref"] == "results/test/pre_filtered.npy"

    saved_signal = load_signal(results["signal_ref"], data_dir)

    assert saved_signal.shape == original_signal.shape
    assert np.all(np.isfinite(saved_signal))


def test_handle_unknown_method(input_request):
    """Nieznana metoda powinna zwrócić kontrolowany błąd."""
    request, _, _, _ = input_request
    request["method"] = "unknown_filter"

    response = handle(request)

    assert response["status"] == "error"
    assert response["errors"][0]["code"] == "UNKNOWN_METHOD"


def test_handle_missing_signal_ref(input_request):
    """Brak sygnału wejściowego powinien zwrócić błąd."""
    request, _, _, _ = input_request
    request["signal_ref"] = None

    response = handle(request)

    assert response["status"] == "error"
    assert response["errors"][0]["code"] == "MISSING_INPUT"


def test_handle_missing_output_prefix(input_request):
    """Brak prefiksu wyniku powinien zwrócić błąd."""
    request, _, _, _ = input_request
    request["output_prefix"] = None

    response = handle(request)

    assert response["status"] == "error"
    assert response["errors"][0]["code"] == "MISSING_OUTPUT"


def test_handle_invalid_signal_file(input_request):
    """Nieistniejący plik wejściowy powinien zwrócić błąd."""
    request, _, _, _ = input_request
    request["signal_ref"] = "signals/nonexistent.npy"

    response = handle(request)

    assert response["status"] == "error"
    assert response["errors"][0]["code"] == "SIGNAL_NOT_FOUND"


def test_handle_invalid_filter_parameters(input_request):
    """Nieprawidłowe parametry filtru powinny zwrócić kontrolowany błąd."""
    request, _, _, _ = input_request
    request["params"] = {"high_hz": 130.0}

    response = handle(request)

    assert response["status"] == "error"
    assert response["errors"][0]["code"] == "INVALID_SIGNAL_OR_PARAMS"


def test_handle_too_short_signal(input_request):
    """Zbyt krótki sygnał powinien zwrócić kontrolowany błąd."""
    request, signal_ref, _, data_dir = input_request

    short_signal = np.array([1.0, 2.0, 3.0])
    save_signal(short_signal.reshape(-1, 1), signal_ref, data_dir)

    response = handle(request)

    assert response["status"] == "error"
    assert response["errors"][0]["code"] == "INVALID_SIGNAL_OR_PARAMS"
