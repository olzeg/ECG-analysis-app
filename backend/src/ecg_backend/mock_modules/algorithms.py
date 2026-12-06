"""Uproszczone moduły do developmentu i testów (NIE są to docelowe algorytmy).

Implementują kontrakt z ``shared.contracts`` dokładnie tak, jak powinny to
robić prawdziwe moduły - mogą służyć autorom modułów za szablon.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from shared.contracts.module_contract import ModuleError, ModuleRequest, ModuleResponse
from shared.data_io.signal_store import load_channel, save_signal

MOCK_VERSION = "0.1.0-mock"


def _moving_average(x: np.ndarray, window: int) -> np.ndarray:
    window = max(1, int(window))
    kernel = np.ones(window) / window
    return np.convolve(x, kernel, mode="same")


def ecg_preprocessing(request: dict[str, Any], data_dir: str | None = None) -> dict[str, Any]:
    req = ModuleRequest.model_validate(request)
    fs = req.sampling_frequency
    x = load_channel(req.signal_ref, req.channel, data_dir).astype(np.float64)
    baseline = _moving_average(x, int(0.6 * fs))
    smoothed = _moving_average(x - baseline, max(1, int(fs * req.params.get("window_ms", 20) / 1000)))
    ref = save_signal(smoothed, f"{req.output_prefix}/filtered.npy", data_dir)
    return ModuleResponse(
        status="ok",
        module="ECG_PREPROCESSING",
        version=MOCK_VERSION,
        results={"signal_ref": ref, "method": req.method, "n_samples": int(smoothed.size)},
    ).model_dump()


def r_peaks(request: dict[str, Any], data_dir: str | None = None) -> dict[str, Any]:
    req = ModuleRequest.model_validate(request)
    fs = req.sampling_frequency
    x = load_channel(req.signal_ref, 0, data_dir).astype(np.float64)
    energy = _moving_average(np.diff(x, prepend=x[0]) ** 2, int(0.15 * fs))
    threshold = 0.3 * float(np.percentile(energy, 99.5))
    refractory = int(0.25 * fs)
    peaks: list[int] = []
    above = np.flatnonzero(energy > threshold)
    i = 0
    while i < above.size:
        start = int(above[i])
        j = i
        while j + 1 < above.size and above[j + 1] - above[j] <= 1:
            j += 1
        a, b = max(0, start - int(0.1 * fs)), min(x.size, int(above[j]) + int(0.1 * fs))
        peak = a + int(np.argmax(np.abs(x[a:b])))
        if not peaks or peak - peaks[-1] > refractory:
            peaks.append(peak)
        i = j + 1
    if len(peaks) < 2:
        return ModuleResponse(
            status="error",
            module="R_PEAKS",
            version=MOCK_VERSION,
            errors=[ModuleError(code="TOO_FEW_PEAKS", message="Wykryto mniej niż 2 załamki R")],
        ).model_dump()
    return ModuleResponse(
        status="ok",
        module="R_PEAKS",
        version=MOCK_VERSION,
        results={"r_peaks": peaks, "count": len(peaks), "method": req.method},
    ).model_dump()


def hrv1(request: dict[str, Any], data_dir: str | None = None) -> dict[str, Any]:
    req = ModuleRequest.model_validate(request)
    peaks = np.asarray(req.inputs.get("R_PEAKS", {}).get("r_peaks", []), dtype=np.float64)
    if peaks.size < 3:
        return ModuleResponse(
            status="error",
            module="HRV1",
            version=MOCK_VERSION,
            errors=[ModuleError(code="TOO_FEW_RR", message="Za mało interwałów RR")],
        ).model_dump()
    rr_ms = np.diff(peaks) / req.sampling_frequency * 1000.0
    diff = np.diff(rr_ms)
    results = {
        "time_domain": {
            "mean_rr_ms": float(rr_ms.mean()),
            "sdnn_ms": float(rr_ms.std(ddof=1)),
            "rmssd_ms": float(np.sqrt(np.mean(diff**2))) if diff.size else 0.0,
            "pnn50": float(np.mean(np.abs(diff) > 50) * 100) if diff.size else 0.0,
            "mean_hr_bpm": float(60000.0 / rr_ms.mean()),
        },
        "rr_ms": rr_ms.round(3).tolist(),
        "method": req.method,
    }
    return ModuleResponse(status="ok", module="HRV1", version=MOCK_VERSION, results=results).model_dump()


HANDLERS = {
    "ecg_preprocessing.analyze": ecg_preprocessing,
    "r_peaks.analyze": r_peaks,
    "hrv1.analyze": hrv1,
}


def local_handlers(data_dir: str | None = None) -> dict[str, Any]:
    return {name: (lambda req, f=fn: f(req, data_dir)) for name, fn in HANDLERS.items()}
