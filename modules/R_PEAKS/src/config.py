"""Stałe i parametry domyślne modułu R_PEAKS."""

from __future__ import annotations

MODULE_NAME = "R_PEAKS"
MODULE_VERSION = "0.1.0"

DEFAULT_METHOD = "pan_tompkins"

# Parametry domyślne każdej metody. Te same wartości wpisz w
# backend/src/ecg_backend/modules.yaml (sekcja R_PEAKS -> methods).
METHODS: dict[str, dict[str, object]] = {
    "pan_tompkins": {
        "low_hz": 5.0,              # dolna granica filtru pasmowego [Hz]
        "high_hz": 15.0,            # górna granica filtru pasmowego [Hz]
        "filter_order": 2,          # rząd filtru Butterwortha
        "integration_window_ms": 150.0,  # okno całkowania (moving window integration)
        "refractory_ms": 200.0,     # okres refrakcji - dwa R nie mogą być bliżej
        "t_wave_window_ms": 360.0,  # w tym oknie po R sprawdzamy, czy to nie fala T
        "searchback_factor": 1.66,  # searchback, gdy RR > 1.66 * średnie RR
        "search_window_ms": 75.0,   # okno doprecyzowania pozycji R w sygnale wejściowym (+/-)
        "polarity": "auto",         # auto | positive | negative
    },
    # TODO (RP-5-1): dopisz parametry, gdy zaimplementujesz metody.
    "hilbert": {},
    "wavelet": {},
}

# Metody, które są już zaimplementowane (pozostałe zwracają błąd METHOD_NOT_IMPLEMENTED).
IMPLEMENTED_METHODS = ("pan_tompkins",)

MIN_DURATION_S = 2.0  # krótszy sygnał -> błąd SIGNAL_TOO_SHORT
