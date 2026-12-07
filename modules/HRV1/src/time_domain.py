"""Parametry czasowe HRV (Task Force 1996).

Oznaczenia: NN_i - odstępy NN [ms], N - ich liczba, dNN_i = NN_{i+1} - NN_i
(tylko pary sąsiednich NN, patrz ``rr.prepare_rr``), M - liczba różnic.

* mean_rr_ms   = (1/N) Σ NN_i
* sdnn_ms      = sqrt( 1/(N-1) Σ (NN_i - mean)^2 )
* rmssd_ms     = sqrt( (1/M) Σ dNN_i^2 )
* sdsd_ms      = odchylenie standardowe dNN (ddof=1)
* nn50, pnn50  = liczba / odsetek [%] |dNN| > 50 ms  (pnn20 analogicznie dla 20 ms)
* mean_hr_bpm  = 60000 / mean_rr_ms
* cvnn_pct     = 100 * sdnn / mean_rr
* sdann_ms, sdnn_index_ms - z kolejnych pełnych 5-minutowych segmentów
  (tylko gdy są co najmniej 2 takie segmenty; inaczej null).

Brak możliwości obliczenia = ``None`` (null w JSON), nigdy 0.
"""

from __future__ import annotations

import numpy as np

SEGMENT_S = 300.0


def _f(x) -> float | None:
    return None if x is None or not np.isfinite(x) else float(x)


def compute_time_domain(nn_ms: np.ndarray, diffs_ms: np.ndarray, nn_t_s: np.ndarray) -> dict:
    nn = np.asarray(nn_ms, dtype=np.float64)
    d = np.asarray(diffs_ms, dtype=np.float64)
    n = nn.size
    m = d.size
    mean_rr = nn.mean() if n else np.nan
    sdnn = nn.std(ddof=1) if n >= 2 else np.nan
    hr = 60000.0 / nn if n else np.array([])

    out = {
        "n_nn": int(n),
        "mean_rr_ms": _f(mean_rr),
        "median_rr_ms": _f(np.median(nn)) if n else None,
        "min_rr_ms": _f(nn.min()) if n else None,
        "max_rr_ms": _f(nn.max()) if n else None,
        "sdnn_ms": _f(sdnn),
        "rmssd_ms": _f(np.sqrt(np.mean(d**2))) if m >= 1 else None,
        "sdsd_ms": _f(d.std(ddof=1)) if m >= 2 else None,
        "nn50": int(np.count_nonzero(np.abs(d) > 50.0)) if m else None,
        "pnn50": _f(100.0 * np.count_nonzero(np.abs(d) > 50.0) / m) if m else None,
        "nn20": int(np.count_nonzero(np.abs(d) > 20.0)) if m else None,
        "pnn20": _f(100.0 * np.count_nonzero(np.abs(d) > 20.0) / m) if m else None,
        "mean_hr_bpm": _f(60000.0 / mean_rr) if n else None,
        "min_hr_bpm": _f(hr.min()) if n else None,
        "max_hr_bpm": _f(hr.max()) if n else None,
        "std_hr_bpm": _f(hr.std(ddof=1)) if n >= 2 else None,
        "cvnn_pct": _f(100.0 * sdnn / mean_rr) if n >= 2 else None,
        "sdann_ms": None,
        "sdnn_index_ms": None,
    }

    t = np.asarray(nn_t_s, dtype=np.float64)
    if n >= 2 and t.size == n:
        start = t[0] - nn[0] / 1000.0
        seg = np.floor((t - start) / SEGMENT_S).astype(int)
        n_full = int(np.floor((t[-1] - start) / SEGMENT_S))
        means, stds = [], []
        for k in range(n_full):
            x = nn[seg == k]
            if x.size >= 2:
                means.append(x.mean())
                stds.append(x.std(ddof=1))
        if len(means) >= 2:
            out["sdann_ms"] = _f(np.std(means, ddof=1))
            out["sdnn_index_ms"] = _f(np.mean(stds))
    return out
