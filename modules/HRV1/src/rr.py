"""Przygotowanie odstępów RR i NN.

Definicje (ustalenie HR-2-1):

* **RR** - odstęp między kolejnymi wykrytymi załamkami R, w milisekundach:
  ``RR_i = (r_{i+1} - r_i) / fs * 1000``. Indeksy ``r`` liczone od 0, w próbkach
  sygnału, który analizował R_PEAKS (ta sama ``fs``).
* **NN** - odstęp RR uznany za prawidłowy ("normal-to-normal") po odrzuceniu
  artefaktów i pobudzeń nieprawidłowych według reguł poniżej.

Reguły odrzucania (każda daje osobny licznik w ``quality``):

1. ``range``   - RR poza zakresem fizjologicznym ``[rr_min_ms, rr_max_ms]``.
2. ``ectopic`` - |RR - mediana lokalna| > ``ectopic_threshold`` * mediana lokalna
   (mediana z ``median_window`` sąsiednich RR, liczona tylko z RR w zakresie).
3. ``label``   - (opcjonalnie) jeśli podano etykiety uderzeń, para jest NN tylko
   wtedy, gdy oba uderzenia są prawidłowe (N, L, R, e, j - konwencja MIT-BIH).

Korekcja (``correction``):

* ``remove``      - odrzucone RR są pomijane. Różnice kolejnych odstępów
  (RMSSD, pNN50) liczone są tylko z par, w których OBA sąsiednie odstępy są NN,
  żeby usunięcie nie tworzyło sztucznych różnic na łączeniach.
* ``interpolate`` - odrzucone RR zastępowane interpolacją liniową z sąsiednich NN
  (szereg zachowuje ciągłość; liczba odstępów bez zmian).
* ``none``        - brak korekcji; wszystkie RR traktowane jako NN (do porównań).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

NORMAL_BEAT_LABELS = frozenset({"N", "L", "R", "e", "j"})
CORRECTIONS = ("remove", "interpolate", "none")


class HRVInputError(ValueError):
    """Błąd danych wejściowych - moduł zwraca status "error" z tym kodem."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass
class RRSeries:
    rr_ms: np.ndarray          # surowe RR (tachogram), ms
    t_s: np.ndarray            # czas końca każdego RR od początku sygnału, s
    valid: np.ndarray          # maska RR uznanych za NN (przed korekcją)
    nn_ms: np.ndarray          # odstępy NN użyte do analizy, ms
    nn_t_s: np.ndarray         # s
    diffs_ms: np.ndarray       # różnice kolejnych NN (tylko pary sąsiednich NN), ms
    correction: str
    rejected: dict[str, int] = field(default_factory=dict)
    warnings: list[dict] = field(default_factory=list)

    @property
    def n_rr(self) -> int:
        return int(self.rr_ms.size)

    @property
    def n_rejected(self) -> int:
        return int(np.count_nonzero(~self.valid))

    @property
    def artifact_percent(self) -> float:
        return 100.0 * self.n_rejected / self.n_rr if self.n_rr else 0.0


def peaks_to_rr(r_peaks, fs: float) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Indeksy załamków R [próbki] -> (RR [ms], czas końca RR [s], ostrzeżenia)."""
    warnings: list[dict] = []
    if fs is None or not np.isfinite(fs) or fs <= 0:
        raise HRVInputError("INVALID_SAMPLING_FREQUENCY", "sampling_frequency musi być dodatnią liczbą [Hz].")
    try:
        peaks = np.asarray(r_peaks, dtype=np.float64).ravel()
    except (TypeError, ValueError) as exc:
        raise HRVInputError("INVALID_R_PEAKS", "r_peaks musi być listą liczb (indeksów próbek).") from exc
    if peaks.size and not np.all(np.isfinite(peaks)):
        raise HRVInputError("INVALID_R_PEAKS", "r_peaks zawiera wartości NaN lub nieskończone.")
    if np.any(peaks < 0):
        raise HRVInputError("INVALID_R_PEAKS", "Indeksy r_peaks nie mogą być ujemne (numeracja od 0).")
    if np.any(peaks != np.round(peaks)):
        warnings.append(_w("NON_INTEGER_PEAKS", "Indeksy r_peaks nie są całkowite - użyto ich bez zaokrąglania."))
    if peaks.size > 1 and np.any(np.diff(peaks) <= 0):
        n_before = peaks.size
        peaks = np.unique(peaks)
        warnings.append(_w(
            "UNSORTED_PEAKS",
            f"r_peaks nie były rosnące; posortowano i usunięto {n_before - peaks.size} duplikatów.",
        ))
    if peaks.size < 2:
        raise HRVInputError("TOO_FEW_PEAKS", "Potrzeba co najmniej 2 załamków R, aby wyznaczyć odstęp RR.",
                            {"n_peaks": int(peaks.size)})
    rr_ms = np.diff(peaks) / fs * 1000.0
    t_s = peaks[1:] / fs
    return rr_ms, t_s, warnings


def rr_to_times(rr_ms) -> np.ndarray:
    """Czas końca każdego RR [s], gdy znamy tylko odstępy (start w 0)."""
    return np.cumsum(np.asarray(rr_ms, dtype=np.float64)) / 1000.0


def _rolling_nanmedian(x: np.ndarray, window: int) -> np.ndarray:
    window = max(1, int(window))
    if window % 2 == 0:
        window += 1
    half = window // 2
    padded = np.pad(x, half, mode="constant", constant_values=np.nan)
    view = np.lib.stride_tricks.sliding_window_view(padded, window)
    with np.errstate(all="ignore"):
        out = np.full(x.size, np.nan)
        ok = ~np.all(np.isnan(view), axis=1)
        out[ok] = np.nanmedian(view[ok], axis=1)
    return out


def prepare_rr(
    rr_ms,
    t_s=None,
    *,
    beat_labels=None,
    rr_min_ms: float = 300.0,
    rr_max_ms: float = 2000.0,
    ectopic_threshold: float = 0.20,
    median_window: int = 11,
    correction: str = "remove",
) -> RRSeries:
    """Odrzuca artefakty i zwraca szereg NN gotowy do analizy."""
    rr = np.asarray(rr_ms, dtype=np.float64).ravel()
    if rr.size == 0:
        raise HRVInputError("TOO_FEW_RR", "Brak odstępów RR.")
    if not np.all(np.isfinite(rr)):
        raise HRVInputError("INVALID_RR", "Odstępy RR zawierają NaN lub nieskończoność.")
    if np.any(rr <= 0):
        raise HRVInputError("INVALID_RR", "Odstępy RR muszą być dodatnie [ms].")
    if correction not in CORRECTIONS:
        raise HRVInputError("INVALID_PARAMS", f"correction musi być jednym z {CORRECTIONS}.")
    if not (0 < rr_min_ms < rr_max_ms):
        raise HRVInputError("INVALID_PARAMS", "Wymagane 0 < rr_min_ms < rr_max_ms.")
    if not (0 < ectopic_threshold < 1):
        raise HRVInputError("INVALID_PARAMS", "ectopic_threshold musi być w przedziale (0, 1).")
    t = rr_to_times(rr) if t_s is None else np.asarray(t_s, dtype=np.float64).ravel()
    if t.size != rr.size:
        raise HRVInputError("INVALID_RR", "Liczba czasów RR nie zgadza się z liczbą odstępów.")

    in_range = (rr >= rr_min_ms) & (rr <= rr_max_ms)
    med = _rolling_nanmedian(np.where(in_range, rr, np.nan), median_window)
    with np.errstate(invalid="ignore"):
        ectopic = in_range & (np.abs(rr - med) > ectopic_threshold * med)

    label_bad = np.zeros(rr.size, dtype=bool)
    if beat_labels is not None:
        labels = np.asarray([str(x) for x in beat_labels])
        if labels.size != rr.size + 1:
            raise HRVInputError("INVALID_LABELS", "beat_labels musi mieć tyle elementów co r_peaks.")
        normal = np.isin(labels, list(NORMAL_BEAT_LABELS))
        label_bad = ~(normal[:-1] & normal[1:])

    valid = in_range & ~ectopic & ~label_bad
    rejected = {
        "range": int(np.count_nonzero(~in_range)),
        "ectopic": int(np.count_nonzero(ectopic & ~label_bad)),
        "label": int(np.count_nonzero(label_bad & in_range)),
    }
    warnings: list[dict] = []

    if correction == "none":
        nn, nn_t = rr.copy(), t.copy()
        diffs = np.diff(nn)
    elif correction == "remove":
        nn, nn_t = rr[valid], t[valid]
        pair_ok = valid[:-1] & valid[1:]
        diffs = np.diff(rr)[pair_ok]
    else:  # interpolate
        if np.count_nonzero(valid) < 2:
            raise HRVInputError("TOO_FEW_NN", "Za mało prawidłowych odstępów, by interpolować artefakty.")
        idx = np.arange(rr.size)
        nn = rr.copy()
        nn[~valid] = np.interp(idx[~valid], idx[valid], rr[valid])
        nn_t = t.copy()
        diffs = np.diff(nn)

    if np.any(~valid):
        if correction == "none":
            msg = f"Wykryto {int(np.count_nonzero(~valid))} podejrzanych RR, ale korekcja jest wyłączona."
        else:
            msg = f"Korekcja '{correction}': {int(np.count_nonzero(~valid))} z {rr.size} RR uznano za artefakty."
        warnings.append(_w("ARTIFACTS_CORRECTED" if correction != "none" else "ARTIFACTS_NOT_CORRECTED", msg))

    return RRSeries(
        rr_ms=rr, t_s=t, valid=valid, nn_ms=nn, nn_t_s=nn_t, diffs_ms=diffs,
        correction=correction, rejected=rejected, warnings=warnings,
    )


def _w(code: str, message: str) -> dict:
    return {"code": code, "message": message}
