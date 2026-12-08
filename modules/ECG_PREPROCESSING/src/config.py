
"""Stałe i parametry domyślne modułu ECG_PREPROCESSING."""

from __future__ import annotations

MODULE_NAME = "ECG_PREPROCESSING"
MODULE_VERSION = "1.0.0"

DEFAULT_METHOD = "butterworth_bandpass"

# Parametry muszą odpowiadać backend/src/ecg_backend/modules.yaml.
METHODS: dict[str, dict[str, object]] = {
    "butterworth_bandpass": {
        "low_hz": 0.5,
        "high_hz": 40.0,
        "order": 4,
    },
    "butterworth_highpass": {
        "cutoff_hz": 0.5,
        "order": 4,
    },
    "butterworth_lowpass": {
        "cutoff_hz": 40.0,
        "order": 4,
    },
    "moving_average": {
        "window_ms": 40.0,
    },
    "savitzky_golay": {
        "window_length": 15,
        "polyorder": 3,
    },
}

IMPLEMENTED_METHODS = tuple(METHODS.keys())
