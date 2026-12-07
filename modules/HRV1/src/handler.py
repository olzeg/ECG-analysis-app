"""Adapter kontraktu modułu (shared/contracts) -> algorytmy HRV1.

Jedna funkcja ``handle(request) -> response`` używana przez worker Celery
(``celery_app.py``) i przez samodzielne API HTTP (``api.py``).

Skąd moduł bierze dane (w tej kolejności):

1. ``inputs[<dowolny krok>]["rr_ms"]`` - gotowe odstępy RR w ms (np. osobny
   krok RR przygotowany przez backend). Opcjonalnie
   ``rr_t_s`` - czasy końca odstępów [s].
2. ``inputs["R_PEAKS"]["r_peaks"]`` - indeksy załamków R w próbkach; przeliczane
   przez ``sampling_frequency``. Opcjonalnie ``beat_labels`` (etykiety uderzeń).
"""

from __future__ import annotations

import logging
import time
from typing import Any

from pydantic import ValidationError

from modules.HRV1.src.analysis import analyze_peaks, analyze_rr
from modules.HRV1.src.config import MODULE_NAME, MODULE_VERSION
from modules.HRV1.src.rr import HRVInputError
from shared.contracts.module_contract import ModuleError, ModuleRequest, ModuleResponse

log = logging.getLogger("hrv1")


def _error(code: str, message: str, details: dict | None = None) -> dict[str, Any]:
    return ModuleResponse(
        status="error", module=MODULE_NAME, version=MODULE_VERSION,
        errors=[ModuleError(code=code, message=message, details=details or {})],
    ).model_dump()


def _find_rr_input(inputs: dict[str, Any]) -> dict[str, Any] | None:
    for value in inputs.values():
        if isinstance(value, dict) and value.get("rr_ms") is not None:
            return value
    return None


def handle(request: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        req = ModuleRequest.model_validate(request)
    except ValidationError as exc:
        return _error("INVALID_REQUEST", "Żądanie niezgodne z kontraktem ModuleRequest.",
                      {"errors": exc.errors(include_url=False, include_context=False)})
    ids = {"analysis_id": req.metadata.analysis_id, "step_id": req.metadata.step_id}

    try:
        rr_input = _find_rr_input(req.inputs)
        if rr_input is not None:
            results = analyze_rr(rr_input["rr_ms"], rr_input.get("rr_t_s"),
                                 method=req.method, params=req.params,
                                 beat_labels=rr_input.get("beat_labels"))
            results["input_source"] = "rr_ms"
        else:
            peaks_input = req.inputs.get("R_PEAKS") or {}
            if peaks_input.get("r_peaks") is None:
                return _error("MISSING_INPUT",
                              "Brak danych wejściowych: oczekiwano inputs.R_PEAKS.r_peaks lub inputs.*.rr_ms.")
            results = analyze_peaks(peaks_input["r_peaks"], req.sampling_frequency,
                                    method=req.method, params=req.params,
                                    beat_labels=peaks_input.get("beat_labels"))
            results["input_source"] = "r_peaks"
    except HRVInputError as exc:
        log.warning("HRV1 błąd danych %s: %s %s", exc.code, exc.message, ids)
        return _error(exc.code, exc.message, exc.details)
    except Exception as exc:  # noqa: BLE001
        log.exception("HRV1 nieoczekiwany błąd %s", ids)
        return _error("INTERNAL_ERROR", f"Nieoczekiwany błąd modułu HRV1: {type(exc).__name__}")

    results["elapsed_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
    log.info("HRV1 ok method=%s n_nn=%s warnings=%d elapsed_ms=%s %s", results["method"],
             results["quality"]["n_nn"], len(results["warnings"]), results["elapsed_ms"], ids)
    return ModuleResponse(status="ok", module=MODULE_NAME, version=MODULE_VERSION,
                          results=results).model_dump()
