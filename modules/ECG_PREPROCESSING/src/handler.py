
"""Obsługa żądań modułu ECG_PREPROCESSING."""

from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np
from pydantic import ValidationError

from modules.ECG_PREPROCESSING.src.config import (
    DEFAULT_METHOD,
    METHODS,
    MODULE_NAME,
    MODULE_VERSION,
)
from modules.ECG_PREPROCESSING.src.filters import FILTERS, FilterError
from shared.contracts.module_contract import ModuleRequest, ModuleResponse
from shared.data_io.signal_store import load_channel, save_signal

log = logging.getLogger("ecg_preprocessing")


class PreprocessingError(Exception):
    """Błąd danych wejściowych lub parametrów filtracji."""

    def __init__(
        self,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def resolve_params(
    method: str,
    user_params: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Łączy parametry domyślne z parametrami przekazanymi w żądaniu."""
    params = dict(METHODS[method])
    warnings = []

    for key, value in user_params.items():
        if key not in params:
            warnings.append({
                "code": "UNKNOWN_PARAM",
                "message": f"Pominięto nieznany parametr '{key}'.",
            })
            continue

        default = params[key]

        if isinstance(default, int) and not isinstance(default, bool):
            valid = isinstance(value, int) and not isinstance(value, bool)
        elif isinstance(default, float):
            valid = (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and np.isfinite(value)
            )
        else:
            valid = isinstance(value, type(default))

        if not valid:
            raise PreprocessingError(
                "INVALID_PARAMS",
                f"Nieprawidłowy typ parametru '{key}'.",
                {"parameter": key},
            )

        params[key] = value

    return params, warnings


def handle(request: dict[str, Any]) -> dict[str, Any]:
    """Wczytuje sygnał, filtruje go i zapisuje wynik."""
    started = time.perf_counter()

    try:
        req = ModuleRequest.model_validate(request)
    except ValidationError as exc:
        return ModuleResponse.invalid_request(MODULE_NAME, MODULE_VERSION, exc).model_dump()

    try:
        if not req.signal_ref:
            raise PreprocessingError(
                "MISSING_INPUT",
                "Brak signal_ref wskazującego sygnał wejściowy.",
            )

        if not req.output_prefix:
            raise PreprocessingError(
                "MISSING_OUTPUT",
                "Brak output_prefix dla pliku wynikowego.",
            )

        method = req.method or DEFAULT_METHOD

        if method not in METHODS:
            raise PreprocessingError(
                "UNKNOWN_METHOD",
                f"Nieznana metoda '{method}'.",
                {"available": list(METHODS)},
            )

        if method not in FILTERS:
            raise PreprocessingError(
                "METHOD_NOT_IMPLEMENTED",
                f"Metoda '{method}' nie jest zaimplementowana.",
            )

        params, warnings = resolve_params(method, req.params)

        try:
            signal = np.asarray(
                load_channel(req.signal_ref, req.channel),
                dtype=np.float64,
            )
        except (FileNotFoundError, ValueError, IndexError) as exc:
            raise PreprocessingError(
                "SIGNAL_NOT_FOUND",
                f"Nie można wczytać sygnału: {exc}",
            ) from exc

        try:
            filtered = FILTERS[method](
                signal,
                req.sampling_frequency,
                **params,
            )
        except FilterError as exc:
            raise PreprocessingError(
                "INVALID_SIGNAL_OR_PARAMS",
                str(exc),
            ) from exc

        output_ref = f"{req.output_prefix}_filtered.npy"
        saved_ref = save_signal(filtered, output_ref)

        results = {
            "signal_ref": saved_ref,
            "method": method,
            "params": params,
            "n_samples": int(len(filtered)),
            "sampling_frequency": float(req.sampling_frequency),
            "warnings": warnings,
            "elapsed_ms": round(
                (time.perf_counter() - started) * 1000.0,
                2,
            ),
        }

        return ModuleResponse(
            status="ok",
            module=MODULE_NAME,
            version=MODULE_VERSION,
            results=results,
        ).model_dump()

    except PreprocessingError as exc:
        log.warning(
            "ECG_PREPROCESSING błąd %s: %s",
            exc.code,
            exc.message,
        )
        return ModuleResponse.failure(MODULE_NAME, MODULE_VERSION, exc.code, exc.message, exc.details).model_dump()

    except Exception as exc:
        log.exception("Nieoczekiwany błąd ECG_PREPROCESSING")
        return ModuleResponse.failure(
            MODULE_NAME,
            MODULE_VERSION,
            "INTERNAL_ERROR",
            f"Nieoczekiwany błąd modułu: {type(exc).__name__}",
        ).model_dump()
