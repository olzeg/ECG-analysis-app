"""Adapter kontraktu modułu (shared/contracts) -> algorytmy R_PEAKS.

Jedna funkcja ``handle(request) -> response`` używana przez worker Celery
(``celery_app.py``) i przez samodzielne API HTTP (``api.py``).

Skąd moduł bierze sygnał:
1. ``request["signal"]`` - lista próbek wprost w żądaniu (wygodne do testów API),
2. ``signal_ref`` - plik .npy na współdzielonym wolumenie (tak wysyła backend).
"""

from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np
from pydantic import ValidationError

from modules.R_PEAKS.src import pan_tompkins
from modules.R_PEAKS.src.config import (DEFAULT_METHOD, IMPLEMENTED_METHODS, METHODS, MIN_DURATION_S,
                                        MODULE_NAME, MODULE_VERSION)
from shared.contracts.module_contract import ModuleError, ModuleRequest, ModuleResponse
from shared.data_io import load_channel

log = logging.getLogger("r_peaks")

DETECTORS = {
    "pan_tompkins": pan_tompkins.detect,
    # "hilbert": hilbert.detect,   # TODO RP-5-1
    # "wavelet": wavelet.detect,   # TODO RP-5-1
}


class RPeaksError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or {}


def _error(code: str, message: str, details: dict | None = None) -> dict[str, Any]:
    return ModuleResponse(
        status="error", module=MODULE_NAME, version=MODULE_VERSION,
        errors=[ModuleError(code=code, message=message, details=details or {})],
    ).model_dump()


def resolve_params(method: str, user_params: dict[str, Any]) -> tuple[dict[str, Any], list[dict]]:
    """Domyślne parametry + parametry użytkownika. Nieznane -> ostrzeżenie, zły typ -> błąd."""
    defaults = METHODS[method]
    params = dict(defaults)
    warnings = []
    for key, value in user_params.items():
        if key not in defaults:
            warnings.append({"code": "UNKNOWN_PARAM", "message": f"Pominięto nieznany parametr '{key}'."})
            continue
        default = defaults[key]
        if isinstance(default, str):
            if not isinstance(value, str):
                raise RPeaksError("INVALID_PARAMS", f"Parametr '{key}' musi być tekstem.")
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise RPeaksError("INVALID_PARAMS", f"Parametr '{key}' musi być liczbą dodatnią.")
        params[key] = value
    if params.get("polarity", "auto") not in ("auto", "positive", "negative"):
        raise RPeaksError("INVALID_PARAMS", "polarity musi być: auto, positive albo negative.")
    if "low_hz" in params and params["low_hz"] >= params["high_hz"]:
        raise RPeaksError("INVALID_PARAMS", "low_hz musi być mniejsze niż high_hz.")
    return params, warnings


def _load_signal(request: dict[str, Any], req: ModuleRequest) -> np.ndarray:
    if request.get("signal") is not None:
        x = np.asarray(request["signal"], dtype=np.float64)
    elif req.signal_ref:
        try:
            x = np.asarray(load_channel(req.signal_ref, req.channel), dtype=np.float64)
        except (FileNotFoundError, ValueError, IndexError) as exc:
            raise RPeaksError("SIGNAL_NOT_FOUND", f"Nie można wczytać sygnału: {exc}") from exc
    else:
        raise RPeaksError("MISSING_INPUT", "Brak sygnału: podaj signal_ref albo signal.")
    if x.ndim != 1:
        raise RPeaksError("INVALID_SIGNAL", "Sygnał musi być jednowymiarowy (jedno odprowadzenie).")
    if not np.all(np.isfinite(x)):
        raise RPeaksError("INVALID_SIGNAL", "Sygnał zawiera NaN lub nieskończoność.")
    return x


def handle(request: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        req = ModuleRequest.model_validate(request)
    except ValidationError as exc:
        return _error("INVALID_REQUEST", "Żądanie niezgodne z kontraktem ModuleRequest.",
                      {"errors": exc.errors(include_url=False, include_context=False)})
    ids = {"analysis_id": req.metadata.analysis_id, "step_id": req.metadata.step_id}
    method = req.method or DEFAULT_METHOD
    fs = req.sampling_frequency

    try:
        if method not in METHODS:
            raise RPeaksError("UNKNOWN_METHOD", f"Nieznana metoda '{method}'.",
                              {"available": list(METHODS)})
        if method not in IMPLEMENTED_METHODS:
            raise RPeaksError("METHOD_NOT_IMPLEMENTED", f"Metoda '{method}' nie jest jeszcze gotowa.",
                              {"implemented": list(IMPLEMENTED_METHODS)})
        params, warnings = resolve_params(method, req.params)
        x = _load_signal(request, req)
        if x.size < MIN_DURATION_S * fs:
            raise RPeaksError("SIGNAL_TOO_SHORT", f"Sygnał krótszy niż {MIN_DURATION_S} s.",
                              {"n_samples": int(x.size)})
        if np.ptp(x) == 0:
            raise RPeaksError("FLAT_SIGNAL", "Sygnał jest stały - brak zespołów QRS.")

        peaks, info = DETECTORS[method](x, fs, **params)
        if peaks.size < 2:
            raise RPeaksError("TOO_FEW_PEAKS", "Wykryto mniej niż 2 załamki R.", {"count": int(peaks.size)})
    except RPeaksError as exc:
        log.warning("R_PEAKS błąd %s: %s %s", exc.code, exc.message, ids)
        return _error(exc.code, exc.message, exc.details)
    except Exception as exc:  # noqa: BLE001
        log.exception("R_PEAKS nieoczekiwany błąd %s", ids)
        return _error("INTERNAL_ERROR", f"Nieoczekiwany błąd modułu R_PEAKS: {type(exc).__name__}")

    duration_s = x.size / fs
    results = {
        "r_peaks": [int(i) for i in peaks],
        "count": int(peaks.size),
        "method": method,
        "params": params,
        "mean_hr_bpm": round(60.0 * (peaks.size - 1) / ((peaks[-1] - peaks[0]) / fs), 2),
        "n_samples": int(x.size),
        "duration_s": round(duration_s, 3),
        "info": info,
        "warnings": warnings,
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
    }
    log.info("R_PEAKS ok method=%s count=%d elapsed_ms=%s %s", method, peaks.size, results["elapsed_ms"], ids)
    return ModuleResponse(status="ok", module=MODULE_NAME, version=MODULE_VERSION,
                          results=results).model_dump()
