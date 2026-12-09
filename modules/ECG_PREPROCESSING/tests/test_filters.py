
"""Testy jednostkowe filtrów modułu ECG_PREPROCESSING."""

import numpy as np
import pytest

from modules.ECG_PREPROCESSING.src.filters import (
    FILTERS,
    FilterError,
)


@pytest.fixture
def sample_signal():
    """Przykładowy sygnał złożony z dwóch częstotliwości."""
    fs = 250.0
    duration = 10.0
    time = np.arange(0, duration, 1 / fs)

    signal = (
        np.sin(2 * np.pi * 1.0 * time)
        + 0.5 * np.sin(2 * np.pi * 60.0 * time)
    )

    return signal, fs


@pytest.mark.parametrize("method", list(FILTERS.keys()))
def test_filter_returns_correct_shape(method, sample_signal):
    """Każdy filtr powinien zachować długość sygnału."""
    signal, fs = sample_signal

    filtered = FILTERS[method](signal, fs)

    assert filtered.shape == signal.shape
    assert np.all(np.isfinite(filtered))


@pytest.mark.parametrize("method", list(FILTERS.keys()))
def test_filter_returns_numpy_array(method, sample_signal):
    """Wynik filtrowania powinien być tablicą NumPy."""
    signal, fs = sample_signal

    filtered = FILTERS[method](signal, fs)

    assert isinstance(filtered, np.ndarray)


def test_filter_rejects_empty_signal():
    """Filtr powinien odrzucić pusty sygnał."""
    with pytest.raises(FilterError):
        FILTERS["butterworth_bandpass"](np.array([]), 250.0)


def test_filter_rejects_invalid_sampling_frequency():
    """Filtr powinien odrzucić niepoprawną częstotliwość próbkowania."""
    signal = np.ones(100)

    with pytest.raises(FilterError):
        FILTERS["butterworth_bandpass"](signal, 0)


def test_filter_rejects_nan_values():
    """Filtr powinien odrzucić sygnał zawierający NaN."""
    signal = np.ones(100)
    signal[10] = np.nan

    with pytest.raises(FilterError):
        FILTERS["butterworth_bandpass"](signal, 250.0)
