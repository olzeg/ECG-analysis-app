"""Pełna analiza HRV1: RR -> NN -> parametry czasowe + częstotliwościowe."""

from __future__ import annotations

import numbers

import numpy as np

from modules.HRV1.src.config import (
    DEFAULT_METHOD,
    DEFAULT_PARAMS,
    METHODS,
    RECOMMENDED_DURATION_S,
)
from modules.HRV1.src.frequency_domain import compute_frequency_domain
from modules.HRV1.src.rr import HRVInputError, RRSeries, peaks_to_rr, prepare_rr
from modules.HRV1.src.time_domain import compute_time_domain

RR_PARAM_KEYS = ("rr_min_ms", "rr_max_ms", "ectopic_threshold", "median_window", "correction")


def resolve_params(method: str | None, params: dict | None) -> tuple[str, dict, list[dict]]:
    """Scala parametry użytkownika z domyślnymi i sprawdza ich typy."""
    warnings: list[dict] = []
    method = method or DEFAULT_METHOD
    if method not in METHODS:
        raise HRVInputError("UNKNOWN_METHOD", f"Nieznana metoda '{method}'. Dostępne: {', '.join(METHODS)}.")
    merged = dict(DEFAULT_PARAMS)
    for key, value in (params or {}).items():
        if key not in DEFAULT_PARAMS:
            warnings.append({"code": "UNKNOWN_PARAM", "message": f"Pominięto nieznany parametr '{key}'."})
            continue
        default = DEFAULT_PARAMS[key]
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise HRVInputError("INVALID_PARAMS", f"Parametr '{key}' musi być true/false.")
        elif isinstance(default, numbers.Number):
            if isinstance(value, bool) or not isinstance(value, numbers.Number) or not np.isfinite(value):
                raise HRVInputError("INVALID_PARAMS", f"Parametr '{key}' musi być liczbą.")
            if value < 0 or (value == 0 and key != "welch_overlap"):
                raise HRVInputError("INVALID_PARAMS", f"Parametr '{key}' musi być dodatni.")
        elif isinstance(default, str) and not isinstance(value, str):
            raise HRVInputError("INVALID_PARAMS", f"Parametr '{key}' musi być tekstem.")
        merged[key] = value
    if merged["detrend"] not in ("linear", "constant", "none"):
        raise HRVInputError("INVALID_PARAMS", "detrend: linear | constant | none.")
    if not 0 <= merged["welch_overlap"] < 1:
        raise HRVInputError("INVALID_PARAMS", "welch_overlap musi być w przedziale [0, 1).")
    if merged["window"] not in ("hann", "hamming", "blackman", "boxcar"):
        raise HRVInputError("INVALID_PARAMS", "window: hann | hamming | blackman | boxcar.")
    merged["median_window"] = int(merged["median_window"])
    merged["max_psd_points"] = int(merged["max_psd_points"])
    merged["min_nn"] = int(merged["min_nn"])
    return method, merged, warnings


def analyze_rr(rr_ms, t_s=None, *, method: str | None = None, params: dict | None = None,
               beat_labels=None, extra_warnings: list[dict] | None = None) -> dict:
    """Analiza z gotowych odstępów RR [ms]. Zwraca słownik ``results``.

    Rzuca ``HRVInputError`` gdy analiza jest niemożliwa.
    """
    method, p, warnings = resolve_params(method, params)
    warnings = list(extra_warnings or []) + warnings
    series = prepare_rr(rr_ms, t_s, beat_labels=beat_labels, **{k: p[k] for k in RR_PARAM_KEYS})
    warnings += series.warnings
    if series.nn_ms.size < p["min_nn"]:
        raise HRVInputError("TOO_FEW_NN",
                            f"Po odrzuceniu artefaktów zostało {series.nn_ms.size} odstępów NN "
                            f"(minimum {p['min_nn']}).",
                            {"n_rr": series.n_rr, "n_nn": int(series.nn_ms.size)})
    return _assemble(series, method, p, warnings)


def analyze_peaks(r_peaks, sampling_frequency: float, *, method: str | None = None,
                  params: dict | None = None, beat_labels=None) -> dict:
    """Analiza z indeksów załamków R (wynik modułu R_PEAKS)."""
    rr, t, w = peaks_to_rr(r_peaks, sampling_frequency)
    return analyze_rr(rr, t, method=method, params=params, beat_labels=beat_labels, extra_warnings=w)


def _assemble(s: RRSeries, method: str, p: dict, warnings: list[dict]) -> dict:
    td = compute_time_domain(s.nn_ms, s.diffs_ms, s.nn_t_s)
    duration = float(s.t_s[-1] - s.t_s[0] + s.rr_ms[0] / 1000.0)
    if duration < RECOMMENDED_DURATION_S:
        warnings.append({"code": "SHORT_RECORDING",
                         "message": f"Zapis trwa {duration:.0f} s; standard krótkoterminowy to "
                                    f"{RECOMMENDED_DURATION_S:.0f} s. Wyniki porównuj tylko z zapisami tej samej długości."})
    if s.artifact_percent > p["max_artifact_percent"]:
        warnings.append({"code": "LOW_SIGNAL_QUALITY",
                         "message": f"{s.artifact_percent:.1f}% RR odrzucono jako artefakty "
                                    f"(próg {p['max_artifact_percent']}%). Wyniki mogą być niewiarygodne."})

    fd, fw = compute_frequency_domain(s.nn_t_s, s.nn_ms, method, p)
    warnings += fw

    comparison = None
    if p["compare_methods"] and fd["tp"] is not None:
        comparison = {}
        for m in ("dft", "lomb_scargle", "welch"):
            r, _ = compute_frequency_domain(s.nn_t_s, s.nn_ms, m, p, include_spectrum=False)
            comparison[m] = {k: r[k] for k in ("vlf", "lf", "hf", "tp", "lf_hf", "lf_nu", "hf_nu")}

    return {
        "method": method,
        "params": p,
        "time_domain": td,
        "frequency_domain": fd,
        "comparison": comparison,
        "rr_ms": [round(float(x), 3) for x in s.rr_ms],
        "rr_t_s": [round(float(x), 4) for x in s.t_s],
        "nn_mask": [bool(x) for x in s.valid],
        "quality": {
            "n_rr": s.n_rr,
            "n_nn": int(s.nn_ms.size),
            "n_rejected": s.n_rejected,
            "rejected_by_rule": s.rejected,
            "artifact_percent": round(s.artifact_percent, 3),
            "correction": s.correction,
            "duration_s": round(duration, 3),
        },
        "units": {"rr": "ms", "time": "s", "power": "ms^2", "psd": "ms^2/Hz",
                  "frequency": "Hz", "hr": "bpm", "pnn": "%", "nu": "n.u. (%)"},
        "warnings": warnings,
    }
