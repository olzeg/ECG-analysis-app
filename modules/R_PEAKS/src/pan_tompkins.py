"""Detektor załamków R metodą Pana-Tompkinsa.

J. Pan, W. J. Tompkins, "A Real-Time QRS Detection Algorithm",
IEEE Trans. Biomed. Eng. BME-32(3), 1985, s. 230-236.

Etapy:
1. filtr pasmowy 5-15 Hz (wycina falę P/T, dryf linii i szum sieci),
2. pochodna (podkreśla strome zbocza QRS),
3. podniesienie do kwadratu (wszystko dodatnie, duże wartości rosną szybciej),
4. całkowanie w ruchomym oknie ~150 ms (jedna "górka" na jeden QRS),
5. progi adaptacyjne SPKI/NPKI + refrakcja + odróżnianie fali T + searchback,
6. doprecyzowanie pozycji R w sygnale wejściowym (filtry przesuwają i rozmywają szczyt).

W odróżnieniu od oryginału (filtr przyczynowy, czas rzeczywisty) używamy
filtracji dwukierunkowej (sosfiltfilt) i okien wyśrodkowanych - mamy cały
sygnał naraz, więc nie ma opóźnienia do kompensowania.
"""

from __future__ import annotations

from collections import deque

import numpy as np
from scipy.signal import butter, find_peaks, sosfiltfilt


def _ms(ms: float, fs: float) -> int:
    """Milisekundy -> liczba próbek (co najmniej 1)."""
    return max(1, int(round(ms * fs / 1000.0)))


def bandpass(x: np.ndarray, fs: float, low_hz: float, high_hz: float, order: int) -> np.ndarray:
    nyq = fs / 2.0
    high_hz = min(high_hz, 0.45 * fs)  # zabezpieczenie dla niskiego fs
    sos = butter(order, [low_hz / nyq, high_hz / nyq], btype="band", output="sos")
    return sosfiltfilt(sos, x)


def derivative(x: np.ndarray, fs: float) -> np.ndarray:
    """Pochodna 5-punktowa z artykułu: y(n) = (2x(n) + x(n-1) - x(n-3) - 2x(n-4)) * fs/8."""
    kernel = np.array([1.0, 2.0, 0.0, -2.0, -1.0]) * (fs / 8.0)
    return np.convolve(x, kernel, mode="same")


def moving_window_integration(x: np.ndarray, window: int) -> np.ndarray:
    return np.convolve(x, np.ones(window) / window, mode="same")


def detect(signal: np.ndarray, fs: float, **params) -> tuple[np.ndarray, dict]:
    """Zwraca (indeksy R jako int64 rosnąco, słownik z informacjami diagnostycznymi)."""
    x = np.asarray(signal, dtype=np.float64)
    p = params

    # --- Etapy 1-4: przetwarzanie wstępne -------------------------------------------
    filtered = bandpass(x, fs, p["low_hz"], p["high_hz"], int(p["filter_order"]))
    deriv = derivative(filtered, fs)
    squared = deriv**2
    win = _ms(p["integration_window_ms"], fs)
    mwi = moving_window_integration(squared, win)

    refractory = _ms(p["refractory_ms"], fs)
    t_wave = _ms(p["t_wave_window_ms"], fs)
    half = win // 2

    def max_slope(i: int) -> float:
        return float(np.max(np.abs(deriv[max(0, i - half): i + half + 1])))

    # Kandydaci = lokalne maksima sygnału po całkowaniu
    candidates, _ = find_peaks(mwi, distance=refractory)

    # --- Etap 5: progi adaptacyjne ---------------------------------------------------
    # Faza uczenia: pierwsze 2 s sygnału
    init = mwi[: int(2 * fs)]
    spki = 0.25 * float(np.max(init))   # poziom sygnału (QRS)
    npki = 0.5 * float(np.mean(init))   # poziom szumu
    thr1 = npki + 0.25 * (spki - npki)

    qrs: list[int] = []
    rr_recent: deque[int] = deque(maxlen=8)
    rejected: list[int] = []  # kandydaci odrzuceni od ostatniego QRS (do searchback)
    n_searchback = 0
    n_t_waves = 0

    def accept(i: int) -> None:
        if qrs:
            rr_recent.append(i - qrs[-1])
        qrs.append(i)

    for c in candidates:
        # Searchback: zbyt długa przerwa -> szukamy przeoczonego QRS z progiem THR2 = THR1/2
        if qrs and rr_recent and c - qrs[-1] > p["searchback_factor"] * np.mean(rr_recent):
            thr2 = 0.5 * thr1
            pool = [r for r in rejected
                    if r - qrs[-1] > refractory and c - r > refractory and mwi[r] > thr2]
            if pool:
                best = max(pool, key=lambda r: mwi[r])
                spki = 0.25 * mwi[best] + 0.75 * spki
                accept(best)
                rejected = [r for r in rejected if r > best]
                thr1 = npki + 0.25 * (spki - npki)
                n_searchback += 1

        value = mwi[c]
        is_qrs = False
        if value > thr1 and (not qrs or c - qrs[-1] > refractory):
            # Blisko poprzedniego R? Może to fala T - ma dużo łagodniejsze zbocze.
            if qrs and c - qrs[-1] < t_wave and max_slope(c) < 0.5 * max_slope(qrs[-1]):
                n_t_waves += 1
            else:
                is_qrs = True

        if is_qrs:
            spki = 0.125 * value + 0.875 * spki
            accept(int(c))
            rejected = []
        else:
            npki = 0.125 * value + 0.875 * npki
            rejected.append(int(c))
        thr1 = npki + 0.25 * (spki - npki)

    # --- Etap 6: doprecyzowanie pozycji R w sygnale wejściowym -----------------------
    peaks, polarity = refine(x, np.asarray(qrs, dtype=np.int64), fs, p["search_window_ms"],
                             p["polarity"], refractory)
    info = {"polarity": polarity, "n_searchback": n_searchback, "n_t_waves_rejected": n_t_waves}
    return peaks, info


def refine(x: np.ndarray, approx: np.ndarray, fs: float, search_ms: float, polarity: str,
           refractory: int) -> tuple[np.ndarray, str]:
    """Przesuwa każdy wykryty punkt na ekstremum sygnału wejściowego w oknie +/- search_ms."""
    if approx.size == 0:
        return approx, polarity
    s = _ms(search_ms, fs)
    windows = [(max(0, i - s), min(x.size, i + s + 1)) for i in approx]

    if polarity == "auto":
        # Dominująca polaryzacja QRS w całym zapisie (R dodatni czy ujemny)
        up = np.median([np.max(x[a:b] - np.median(x[a:b])) for a, b in windows])
        down = np.median([np.max(np.median(x[a:b]) - x[a:b]) for a, b in windows])
        polarity = "positive" if up >= down else "negative"

    sign = 1.0 if polarity == "positive" else -1.0
    out = np.array([a + int(np.argmax(sign * x[a:b])) for a, b in windows], dtype=np.int64)

    # Po przesunięciu dwa punkty mogą wylądować zbyt blisko - zostaw wyższy
    keep: list[int] = []
    for i in np.unique(out):
        if keep and i - keep[-1] <= refractory:
            if sign * x[i] > sign * x[keep[-1]]:
                keep[-1] = int(i)
        else:
            keep.append(int(i))
    return np.asarray(keep, dtype=np.int64), polarity
