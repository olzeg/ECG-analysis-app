"""Stałe i parametry domyślne modułu HRV1.

Pasma i minimalne długości zapisu według Task Force ESC/NASPE (1996),
"Heart rate variability: standards of measurement, physiological
interpretation and clinical use", Circulation 93:1043-1065.
"""

from __future__ import annotations

MODULE_NAME = "HRV1"
MODULE_VERSION = "1.0.0"

# Pasma częstotliwości [Hz] (zapis krótkoterminowy).
BANDS: dict[str, tuple[float, float]] = {
    "vlf": (0.0033, 0.04),
    "lf": (0.04, 0.15),
    "hf": (0.15, 0.40),
}
TOTAL_BAND: tuple[float, float] = (0.0033, 0.40)

# Minimalny czas zapisu [s], aby dane pasmo miało sens (ok. 10 okresów
# dolnej granicy pasma dla HF/LF wg Task Force; VLF tylko dla >= 5 min).
MIN_DURATION_S: dict[str, float] = {
    "hf": 60.0,
    "lf": 120.0,
    "vlf": 300.0,
}
# Zalecana długość zapisu krótkoterminowego (Task Force: 5 min).
RECOMMENDED_DURATION_S = 300.0

METHODS = ("lomb_scargle", "dft", "welch")
DEFAULT_METHOD = "lomb_scargle"

# Domyślne parametry - te same wartości są wpisane w backend/src/ecg_backend/modules.yaml.
DEFAULT_PARAMS: dict[str, object] = {
    "rr_min_ms": 300.0,          # krótsze RR = artefakt (>200 bpm)
    "rr_max_ms": 2000.0,         # dłuższe RR = artefakt (<30 bpm)
    "ectopic_threshold": 0.20,   # odchylenie od mediany lokalnej > 20% = pobudzenie nieprawidłowe/artefakt
    "median_window": 11,
    "correction": "remove",      # remove | interpolate | none
    "interp_fs_hz": 4.0,         # częstotliwość równomiernego próbkowania tachogramu (DFT, Welch)
    "detrend": "linear",         # linear | constant | none
    "window": "hann",
    "welch_segment_s": 120.0,    # [s]
    "welch_overlap": 0.5,
    "ls_oversampling": 4.0,      # gęstość siatki Lomb-Scargle względem 1/T
    "f_max_hz": 0.5,
    "max_psd_points": 1000,      # maks. liczba punktów widma w odpowiedzi (do wykresu)
    "compare_methods": True,     # moce pasm wszystkimi metodami w results.comparison
    "max_artifact_percent": 20.0,  # powyżej: LOW_SIGNAL_QUALITY
    "min_nn": 3,
}
