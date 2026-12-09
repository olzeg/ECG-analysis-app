
"""Algorytmy filtracji sygnału EKG."""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfiltfilt, savgol_filter


class FilterError(ValueError):
    """Błąd danych wejściowych lub parametrów filtracji."""


def _validate_signal(x: np.ndarray, fs: float) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)

    if x.ndim != 1:
        raise FilterError("Sygnał musi być jednowymiarowy.")

    if x.size < 3:
        raise FilterError("Sygnał jest zbyt krótki do filtracji.")

    if not np.all(np.isfinite(x)):
        raise FilterError("Sygnał zawiera NaN lub nieskończoność.")

    if not np.isfinite(fs) or fs <= 0:
        raise FilterError("Częstotliwość próbkowania musi być dodatnia.")

    return x


def _apply_sos_filter(sos: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Stosuje filtr SOS i zamienia błędy długości sygnału na FilterError."""
    try:
        return sosfiltfilt(sos, x)
    except ValueError as exc:
        raise FilterError(
            "Sygnał jest zbyt krótki do zastosowania tego filtru."
        ) from exc


def butterworth_bandpass(
    x: np.ndarray,
    fs: float,
    low_hz: float = 0.5,
    high_hz: float = 40.0,
    order: int = 4,
) -> np.ndarray:
    """Filtr Butterwortha przepuszczający pasmo low_hz–high_hz."""
    x = _validate_signal(x, fs)

    if not 0 < low_hz < high_hz < fs / 2:
        raise FilterError("Wymagane: 0 < low_hz < high_hz < fs/2.")

    if isinstance(order, bool) or not isinstance(order, int) or order < 1:
        raise FilterError("order musi być dodatnią liczbą całkowitą.")

    sos = butter(
        order,
        [low_hz, high_hz],
        btype="bandpass",
        fs=fs,
        output="sos",
    )
    return _apply_sos_filter(sos, x)


def butterworth_highpass(
    x: np.ndarray,
    fs: float,
    cutoff_hz: float = 0.5,
    order: int = 4,
) -> np.ndarray:
    """Filtr Butterwortha górnoprzepustowy."""
    x = _validate_signal(x, fs)

    if not 0 < cutoff_hz < fs / 2:
        raise FilterError("cutoff_hz musi być większe od 0 i mniejsze od fs/2.")

    if isinstance(order, bool) or not isinstance(order, int) or order < 1:
        raise FilterError("order musi być dodatnią liczbą całkowitą.")

    sos = butter(order, cutoff_hz, btype="highpass", fs=fs, output="sos")
    return _apply_sos_filter(sos, x)


def butterworth_lowpass(
    x: np.ndarray,
    fs: float,
    cutoff_hz: float = 40.0,
    order: int = 4,
) -> np.ndarray:
    """Filtr Butterwortha dolnoprzepustowy."""
    x = _validate_signal(x, fs)

    if not 0 < cutoff_hz < fs / 2:
        raise FilterError("cutoff_hz musi być większe od 0 i mniejsze od fs/2.")

    if isinstance(order, bool) or not isinstance(order, int) or order < 1:
        raise FilterError("order musi być dodatnią liczbą całkowitą.")

    sos = butter(order, cutoff_hz, btype="lowpass", fs=fs, output="sos")
    return _apply_sos_filter(sos, x)


def moving_average(
    x: np.ndarray,
    fs: float,
    window_ms: float = 40.0,
) -> np.ndarray:
    """Wygładzanie sygnału za pomocą średniej ruchomej."""
    x = _validate_signal(x, fs)

    if not np.isfinite(window_ms) or window_ms <= 0:
        raise FilterError("window_ms musi być dodatnie.")

    window = max(1, int(round(window_ms * fs / 1000)))

    if window > x.size:
        raise FilterError("Okno średniej ruchomej jest dłuższe niż sygnał.")

    kernel = np.ones(window, dtype=np.float64) / window
    return np.convolve(x, kernel, mode="same")


def savitzky_golay(
    x: np.ndarray,
    fs: float,
    window_length: int = 15,
    polyorder: int = 3,
) -> np.ndarray:
    """Wygładzanie sygnału filtrem Savitzky'ego-Golaya."""
    x = _validate_signal(x, fs)

    if (
        isinstance(window_length, bool)
        or not isinstance(window_length, int)
        or window_length < 3
        or window_length % 2 == 0
    ):
        raise FilterError("window_length musi być nieparzystą liczbą całkowitą >= 3.")

    if (
        isinstance(polyorder, bool)
        or not isinstance(polyorder, int)
        or polyorder < 0
    ):
        raise FilterError("polyorder musi być nieujemną liczbą całkowitą.")

    if polyorder >= window_length:
        raise FilterError("polyorder musi być mniejsze niż window_length.")

    if window_length > x.size:
        raise FilterError("window_length jest dłuższe niż sygnał.")

    return savgol_filter(x, window_length=window_length, polyorder=polyorder)


FILTERS = {
    "butterworth_bandpass": butterworth_bandpass,
    "butterworth_highpass": butterworth_highpass,
    "butterworth_lowpass": butterworth_lowpass,
    "moving_average": moving_average,
    "savitzky_golay": savitzky_golay,
}
