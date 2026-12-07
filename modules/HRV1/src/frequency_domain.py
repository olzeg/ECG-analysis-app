"""Parametry częstotliwościowe HRV - trzy metody estymacji widma.

Wszystkie metody zwracają jednostronną gęstość widmową mocy (PSD) w ms²/Hz,
tak aby całka PSD po częstotliwości ≈ wariancja szeregu NN [ms²]. Dzięki temu
moce pasm są porównywalne między metodami.

1. ``dft`` - tachogram NN interpolowany funkcją sklejaną 3 stopnia (cubic
   spline) do równomiernej siatki ``interp_fs_hz`` (domyślnie 4 Hz), usunięcie
   trendu, okno (Hann), periodogram z FFT:
   ``PSD(f_k) = 2 |X_k|² / (fs · Σ w_n²)`` (bez podwajania dla f=0 i Nyquista).
2. ``lomb_scargle`` - periodogram Lomba-Scargle'a liczony bezpośrednio na
   nierównomiernie rozłożonych odstępach NN (bez interpolacji - odporny na
   usunięte uderzenia). Klasyczny wzór Lomba (1976) z przesunięciem τ;
   skalowanie ``PSD = 2 P(f) · T / N`` (T - czas zapisu, N - liczba NN).
3. ``welch`` - jak ``dft``, ale widmo uśrednione z segmentów
   ``welch_segment_s`` z zakładką ``welch_overlap`` (mniejsza wariancja
   estymaty kosztem rozdzielczości).

Moce w pasmach liczone są całką trapezową z PSD; krawędzie pasm interpolowane
liniowo, aby wynik nie zależał od położenia prążków.
"""

from __future__ import annotations

import numpy as np
from scipy import signal as sps
from scipy.interpolate import CubicSpline

from modules.HRV1.src.config import BANDS, MIN_DURATION_S, TOTAL_BAND

MAX_LS_FREQS = 4000


def _detrend(x: np.ndarray, kind: str) -> np.ndarray:
    if kind == "linear" and x.size >= 2:
        return sps.detrend(x, type="linear")
    return x - x.mean()


def resample_tachogram(t_s: np.ndarray, nn_ms: np.ndarray, fs_hz: float) -> tuple[np.ndarray, np.ndarray]:
    """Równomierne próbkowanie tachogramu NN (cubic spline)."""
    t = np.asarray(t_s, dtype=np.float64)
    y = np.asarray(nn_ms, dtype=np.float64)
    tu = np.arange(t[0], t[-1], 1.0 / fs_hz)
    if t.size >= 4:
        yu = CubicSpline(t, y, bc_type="natural")(tu)
    else:
        yu = np.interp(tu, t, y)
    return tu, yu


def psd_dft(t_s, nn_ms, *, interp_fs_hz=4.0, detrend="linear", window="hann", **_) -> tuple[np.ndarray, np.ndarray]:
    _, x = resample_tachogram(t_s, nn_ms, interp_fs_hz)
    x = _detrend(x, detrend)
    w = sps.get_window(window, x.size) if window != "boxcar" else np.ones(x.size)
    spec = np.fft.rfft(x * w)
    psd = (np.abs(spec) ** 2) / (interp_fs_hz * np.sum(w**2))
    if x.size % 2 == 0:
        psd[1:-1] *= 2.0
    else:
        psd[1:] *= 2.0
    f = np.fft.rfftfreq(x.size, d=1.0 / interp_fs_hz)
    return f, psd


def psd_welch(t_s, nn_ms, *, interp_fs_hz=4.0, detrend="linear", window="hann",
              welch_segment_s=120.0, welch_overlap=0.5, **_) -> tuple[np.ndarray, np.ndarray]:
    _, x = resample_tachogram(t_s, nn_ms, interp_fs_hz)
    x = _detrend(x, detrend)
    nperseg = int(min(x.size, max(16, round(welch_segment_s * interp_fs_hz))))
    noverlap = int(min(nperseg - 1, round(welch_overlap * nperseg)))
    f, psd = sps.welch(x, fs=interp_fs_hz, window=window, nperseg=nperseg, noverlap=noverlap,
                       detrend=False, scaling="density", return_onesided=True)
    return f, psd


def lomb_scargle_power(t: np.ndarray, y: np.ndarray, freqs_hz: np.ndarray, chunk: int = 256) -> np.ndarray:
    """Nieznormalizowany periodogram Lomba-Scargle'a P(f) (y wycentrowane)."""
    t = np.asarray(t, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    out = np.empty(freqs_hz.size)
    for i in range(0, freqs_hz.size, chunk):
        w = 2.0 * np.pi * freqs_hz[i:i + chunk, None]
        tau = np.arctan2(np.sum(np.sin(2 * w * t), axis=1), np.sum(np.cos(2 * w * t), axis=1)) / (2 * w[:, 0])
        arg = w * (t - tau[:, None])
        c, s = np.cos(arg), np.sin(arg)
        yc, ys = c @ y, s @ y
        cc, ss = np.sum(c * c, axis=1), np.sum(s * s, axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            out[i:i + chunk] = 0.5 * (np.where(cc > 0, yc**2 / cc, 0.0) + np.where(ss > 0, ys**2 / ss, 0.0))
    return out


def psd_lomb_scargle(t_s, nn_ms, *, detrend="linear", ls_oversampling=4.0, f_max_hz=0.5, **_) -> tuple[np.ndarray, np.ndarray]:
    t = np.asarray(t_s, dtype=np.float64)
    y = np.asarray(nn_ms, dtype=np.float64)
    if detrend == "linear" and y.size >= 3:
        a, b = np.polyfit(t, y, 1)
        y = y - (a * t + b)
    else:
        y = y - y.mean()
    duration = float(t[-1] - t[0]) + float(nn_ms[0]) / 1000.0
    df = max(1.0 / (ls_oversampling * duration), f_max_hz / MAX_LS_FREQS)
    f = np.arange(df, f_max_hz + df / 2, df)
    p = lomb_scargle_power(t, y, f)
    psd = 2.0 * p * duration / y.size
    # Dodaj punkt f=0 (PSD z najbliższego prążka), aby siatka zaczynała się od 0.
    return np.concatenate([[0.0], f]), np.concatenate([[psd[0]], psd])


PSD_METHODS = {"dft": psd_dft, "lomb_scargle": psd_lomb_scargle, "welch": psd_welch}


def band_power(f: np.ndarray, psd: np.ndarray, lo: float, hi: float) -> float:
    """Całka trapezowa PSD w [lo, hi] z liniową interpolacją na krawędziach."""
    if f.size < 2 or hi <= f[0] or lo >= f[-1]:
        return 0.0
    lo, hi = max(lo, f[0]), min(hi, f[-1])
    inner = (f > lo) & (f < hi)
    x = np.concatenate([[lo], f[inner], [hi]])
    y = np.concatenate([[np.interp(lo, f, psd)], psd[inner], [np.interp(hi, f, psd)]])
    return float(np.trapezoid(y, x))


def _peak(f, psd, lo, hi):
    m = (f >= lo) & (f < hi)
    if not np.any(m):
        return None
    return float(f[m][np.argmax(psd[m])])


def _decimate_for_plot(f, psd, f_max, max_points):
    m = f <= f_max + 1e-12
    f, psd = f[m], psd[m]
    if f.size > max_points:
        k = int(np.ceil(f.size / max_points))
        n = (f.size // k) * k
        f = f[:n].reshape(-1, k).mean(axis=1)
        psd = psd[:n].reshape(-1, k).mean(axis=1)
    return f, psd


def _r(x, nd=6):
    return None if x is None else float(round(x, nd))


def compute_frequency_domain(nn_t_s, nn_ms, method: str, params: dict, *,
                             include_spectrum: bool = True) -> tuple[dict, list[dict]]:
    """Zwraca (wyniki, ostrzeżenia). Pasmo niemożliwe do oceny => None."""
    warnings: list[dict] = []
    t = np.asarray(nn_t_s, dtype=np.float64)
    nn = np.asarray(nn_ms, dtype=np.float64)
    duration = float(t[-1] - t[0]) + float(nn[0]) / 1000.0 if nn.size else 0.0
    empty = {
        "method": method, "units": "ms^2", "duration_s": _r(duration, 3),
        "vlf": None, "lf": None, "hf": None, "tp": None, "lf_hf": None,
        "lf_nu": None, "hf_nu": None, "vlf_pct": None, "lf_pct": None, "hf_pct": None,
        "lf_peak_hz": None, "hf_peak_hz": None, "resolution_hz": None,
        "bands": {k: list(v) for k, v in BANDS.items()} | {"tp": list(TOTAL_BAND)},
    }
    if include_spectrum:
        empty |= {"freqs": [], "psd": []}

    if nn.size < 4 or duration < MIN_DURATION_S["hf"]:
        warnings.append({"code": "TOO_SHORT_FOR_FREQUENCY",
                         "message": f"Zapis {duration:.0f} s jest za krótki do analizy widmowej "
                                    f"(min. {MIN_DURATION_S['hf']:.0f} s). Parametry częstotliwościowe = null."})
        return empty, warnings

    f, psd = PSD_METHODS[method](t, nn, **params)
    res = dict(empty)
    res["resolution_hz"] = _r(float(np.median(np.diff(f))) if f.size > 1 else None, 6)

    powers = {k: band_power(f, psd, lo, hi) for k, (lo, hi) in BANDS.items()}
    tp = band_power(f, psd, *TOTAL_BAND)
    lf, hf, vlf = powers["lf"], powers["hf"], powers["vlf"]
    res["tp"] = _r(tp)
    res["hf"] = _r(hf)
    res["lf"] = _r(lf) if duration >= MIN_DURATION_S["lf"] else None
    res["vlf"] = _r(vlf) if duration >= MIN_DURATION_S["vlf"] else None
    if res["lf"] is None:
        warnings.append({"code": "TOO_SHORT_FOR_LF",
                         "message": f"LF wymaga min. {MIN_DURATION_S['lf']:.0f} s zapisu; LF i LF/HF = null."})
    if res["vlf"] is None:
        warnings.append({"code": "TOO_SHORT_FOR_VLF",
                         "message": f"VLF wymaga min. {MIN_DURATION_S['vlf']:.0f} s zapisu; VLF = null "
                                    "(TP nadal zawiera ten zakres częstotliwości)."})
    if res["lf"] is not None:
        res["lf_hf"] = _r(lf / hf) if hf > 0 else None
        res["lf_nu"] = _r(100.0 * lf / (lf + hf)) if lf + hf > 0 else None
        res["hf_nu"] = _r(100.0 * hf / (lf + hf)) if lf + hf > 0 else None
        res["lf_pct"] = _r(100.0 * lf / tp) if tp > 0 else None
        res["lf_peak_hz"] = _r(_peak(f, psd, *BANDS["lf"]))
    if res["vlf"] is not None and tp > 0:
        res["vlf_pct"] = _r(100.0 * vlf / tp)
    res["hf_pct"] = _r(100.0 * hf / tp) if tp > 0 else None
    res["hf_peak_hz"] = _r(_peak(f, psd, *BANDS["hf"]))

    if include_spectrum:
        fp, pp = _decimate_for_plot(f, psd, float(params.get("f_max_hz", 0.5)),
                                    int(params.get("max_psd_points", 1000)))
        res["freqs"] = [round(float(x), 6) for x in fp]
        res["psd"] = [float(f"{x:.6g}") for x in pp]
    return res, warnings
