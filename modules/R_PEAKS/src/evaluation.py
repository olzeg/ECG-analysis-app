"""Ocena detektora: dopasowanie 1:1 z tolerancją, TP/FP/FN, Se, PPV, F1.

Tolerancja domyślnie 150 ms (ANSI/AAMI EC57). Każda anotacja referencyjna
może być dopasowana do co najwyżej jednej detekcji i odwrotnie - najpierw
łączymy pary najbliższe sobie.
"""

from __future__ import annotations

import numpy as np

# Symbole MIT-BIH oznaczające uderzenia serca (pozostałe, np. '+', '~', '|', to nie są QRS)
BEAT_SYMBOLS = set("NLRBAaJSVrFejnE/fQ?")


def match(detected, reference, fs: float, tolerance_ms: float = 150.0) -> dict:
    det = np.sort(np.asarray(detected, dtype=np.int64))
    ref = np.sort(np.asarray(reference, dtype=np.int64))
    tol = tolerance_ms * fs / 1000.0

    # Wszystkie pary (ref, det) w tolerancji
    pairs: list[tuple[float, int, int]] = []
    for ri, r in enumerate(ref):
        lo = np.searchsorted(det, r - tol, side="left")
        hi = np.searchsorted(det, r + tol, side="right")
        for di in range(lo, hi):
            pairs.append((abs(float(det[di] - r)), ri, di))
    pairs.sort()

    used_r, used_d, errors = set(), set(), []
    for dist, ri, di in pairs:
        if ri not in used_r and di not in used_d:
            used_r.add(ri)
            used_d.add(di)
            errors.append(float(det[di] - ref[ri]))

    tp = len(used_r)
    fn = int(ref.size - tp)
    fp = int(det.size - tp)
    se = tp / (tp + fn) if tp + fn else None
    ppv = tp / (tp + fp) if tp + fp else None
    f1 = 2 * se * ppv / (se + ppv) if se and ppv else None
    err_ms = np.asarray(errors) * 1000.0 / fs
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "sensitivity": se, "ppv": ppv, "f1": f1,
        "mean_error_ms": float(err_ms.mean()) if err_ms.size else None,
        "std_error_ms": float(err_ms.std()) if err_ms.size else None,
        "tolerance_ms": tolerance_ms,
    }


def beat_annotations(samples, symbols) -> np.ndarray:
    """Zostawia z anotacji MIT-BIH tylko uderzenia serca."""
    return np.asarray([s for s, sym in zip(samples, symbols) if sym in BEAT_SYMBOLS], dtype=np.int64)
