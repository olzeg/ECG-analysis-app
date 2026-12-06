"""Odczyt i walidacja wgranych sygnałów EKG (CSV i WFDB / MIT-BIH)."""

from __future__ import annotations

import csv
import io
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ecg_backend.core.config import Settings
from ecg_backend.core.errors import ValidationFailed

TIME_COLUMN_NAMES = {"time", "t", "time_s", "times", "sample", "samples", "index", "elapsed time", "sample #"}
WFDB_EXTENSIONS = {".hea", ".dat", ".atr", ".qrs", ".ari"}
MAX_NAN_FRACTION = 0.01
MAX_ABS_AMPLITUDE = 1e6


@dataclass
class ParsedSignal:
    name: str
    file_format: str
    data: np.ndarray  # 2D: próbki x kanały, float32
    sampling_frequency: float
    channel_names: list[str]
    units: list[str]
    annotations: dict[str, list[Any]] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def n_samples(self) -> int:
        return int(self.data.shape[0])

    @property
    def n_channels(self) -> int:
        return int(self.data.shape[1])

    @property
    def duration_s(self) -> float:
        return self.n_samples / self.sampling_frequency


def parse_upload(
    files: dict[str, bytes],
    settings: Settings,
    sampling_frequency: float | None = None,
) -> ParsedSignal:
    """Rozpoznaje format po rozszerzeniach i zwraca zwalidowany sygnał."""
    if not files:
        raise ValidationFailed("NO_FILE", "Nie przesłano pliku")
    total = sum(len(b) for b in files.values())
    if total > settings.max_upload_bytes:
        raise ValidationFailed(
            "FILE_TOO_LARGE",
            f"Pliki przekraczają limit {settings.max_upload_mb} MB",
            status_code=413,
            details={"size_bytes": total},
        )
    exts = {Path(n).suffix.lower() for n in files}
    if exts == {".csv"} or exts == {".txt"}:
        if len(files) != 1:
            raise ValidationFailed("TOO_MANY_FILES", "Dla CSV prześlij dokładnie jeden plik")
        (name, content), = files.items()
        parsed = parse_csv(content, Path(name).stem, sampling_frequency)
    elif ".hea" in exts:
        unknown = exts - WFDB_EXTENSIONS
        if unknown:
            raise ValidationFailed(
                "UNSUPPORTED_FORMAT", "Nieobsługiwane pliki w zestawie WFDB", details={"extensions": sorted(unknown)}
            )
        parsed = parse_wfdb(files)
        if sampling_frequency:
            parsed.sampling_frequency = float(sampling_frequency)
    else:
        raise ValidationFailed(
            "UNSUPPORTED_FORMAT",
            "Obsługiwane formaty: CSV albo WFDB (.hea + .dat, opcjonalnie .atr)",
            status_code=415,
            details={"extensions": sorted(exts)},
        )
    validate_signal(parsed, settings)
    return parsed


# ----------------------------------------------------------------------------- CSV

_FS_PATTERN = re.compile(r"(?:fs|sampling[_ ]frequency|sampling[_ ]rate)\s*[=:]\s*([0-9.]+)", re.I)


def _to_float(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def parse_csv(content: bytes, name: str, sampling_frequency: float | None) -> ParsedSignal:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValidationFailed("CSV_PARSE_ERROR", "Plik CSV musi być w UTF-8") from None

    fs = sampling_frequency
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            if fs is None and (m := _FS_PATTERN.search(stripped)):
                fs = float(m.group(1))
            continue
        lines.append(stripped)
    if not lines:
        raise ValidationFailed("CSV_PARSE_ERROR", "Plik CSV jest pusty")

    try:
        dialect = csv.Sniffer().sniff(lines[0], delimiters=",;\t ")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    rows = [
        [c.strip().strip("'\"") for c in row if c.strip() != "" or delimiter != " "]
        for row in csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    ]

    # Wiersze nagłówka (nazwy kolumn, jednostki) - te, w których nie ma żadnej liczby
    # w kolumnach sygnału. Maksymalnie dwa (eksport PhysioNet: nazwy + jednostki).
    header: list[str] | None = None
    units: list[str] | None = None
    while rows and len(rows) > 1:
        first = rows[0]
        if all(_to_float(c) is not None for c in first[1:] or first):
            break
        if header is None:
            header = first
        elif units is None:
            units = first
        else:
            break
        rows.pop(0)
    if not rows:
        raise ValidationFailed("CSV_PARSE_ERROR", "Brak danych w pliku CSV")

    n_cols = len(rows[0])
    keep = []
    for col in range(n_cols):
        col_name = (header[col] if header and col < len(header) else "").lower()
        if col_name in TIME_COLUMN_NAMES:
            continue
        if _to_float(rows[0][col]) is None:
            continue
        keep.append(col)
    if not keep:
        raise ValidationFailed("CSV_PARSE_ERROR", "Nie znaleziono kolumn liczbowych w CSV")

    try:
        data = np.array([[float(row[c]) for c in keep] for row in rows], dtype=np.float64)
    except (ValueError, IndexError) as exc:
        raise ValidationFailed("CSV_PARSE_ERROR", f"Niepoprawny wiersz w CSV: {exc}") from None

    if fs is None:
        raise ValidationFailed(
            "MISSING_SAMPLING_FREQUENCY",
            "Dla CSV podaj sampling_frequency (pole formularza lub komentarz '# fs=360')",
        )
    channel_names = [
        header[c] if header and c < len(header) and header[c] else f"ch{i}" for i, c in enumerate(keep)
    ]
    channel_units = [units[c] if units and c < len(units) else "" for c in keep]
    return ParsedSignal(
        name=name,
        file_format="csv",
        data=data,
        sampling_frequency=float(fs),
        channel_names=channel_names,
        units=channel_units,
    )


# ---------------------------------------------------------------------------- WFDB


def parse_wfdb(files: dict[str, bytes]) -> ParsedSignal:
    import wfdb

    headers = [n for n in files if n.lower().endswith(".hea")]
    if len(headers) != 1:
        raise ValidationFailed("WFDB_PARSE_ERROR", "Prześlij dokładnie jeden plik .hea")
    record_name = Path(headers[0]).stem
    with tempfile.TemporaryDirectory() as tmp:
        for name, content in files.items():
            (Path(tmp) / Path(name).name).write_bytes(content)
        base = str(Path(tmp) / record_name)
        try:
            record = wfdb.rdrecord(base, physical=True)
        except Exception as exc:  # wfdb rzuca różne wyjątki
            raise ValidationFailed(
                "WFDB_PARSE_ERROR", f"Nie udało się odczytać rekordu WFDB: {exc}"
            ) from None
        annotations = None
        ann_files = [n for n in files if Path(n).suffix.lower() in {".atr", ".qrs", ".ari"}]
        if ann_files:
            ext = Path(ann_files[0]).suffix.lstrip(".").lower()
            try:
                ann = wfdb.rdann(base, ext)
                annotations = {
                    "sample": [int(s) for s in ann.sample],
                    "symbol": [str(s) for s in ann.symbol],
                }
            except Exception as exc:
                raise ValidationFailed(
                    "ANNOTATION_PARSE_ERROR", f"Nie udało się odczytać anotacji: {exc}"
                ) from None

    if record.p_signal is None:
        raise ValidationFailed("WFDB_PARSE_ERROR", "Rekord nie zawiera sygnału")
    data = np.asarray(record.p_signal, dtype=np.float64)
    if data.ndim == 1:
        data = data[:, None]
    return ParsedSignal(
        name=record_name,
        file_format="wfdb",
        data=data,
        sampling_frequency=float(record.fs),
        channel_names=list(record.sig_name or [f"ch{i}" for i in range(data.shape[1])]),
        units=list(record.units or [""] * data.shape[1]),
        annotations=annotations,
        extra={"comments": list(record.comments or [])},
    )


# ------------------------------------------------------------------------ walidacja


def _interpolate_nans(column: np.ndarray) -> np.ndarray:
    nans = np.isnan(column)
    if not nans.any():
        return column
    idx = np.arange(column.size)
    column = column.copy()
    column[nans] = np.interp(idx[nans], idx[~nans], column[~nans])
    return column


def validate_signal(sig: ParsedSignal, settings: Settings) -> None:
    fs = sig.sampling_frequency
    if not (settings.min_sampling_frequency <= fs <= settings.max_sampling_frequency):
        raise ValidationFailed(
            "INVALID_SAMPLING_FREQUENCY",
            f"Częstotliwość próbkowania musi być w zakresie "
            f"{settings.min_sampling_frequency}-{settings.max_sampling_frequency} Hz",
            details={"sampling_frequency": fs},
        )
    if sig.data.ndim != 2 or sig.n_samples == 0:
        raise ValidationFailed("EMPTY_SIGNAL", "Sygnał jest pusty")
    if sig.n_channels > settings.max_channels:
        raise ValidationFailed(
            "TOO_MANY_CHANNELS",
            f"Maksymalnie {settings.max_channels} kanałów",
            details={"n_channels": sig.n_channels},
        )
    if sig.duration_s < settings.min_signal_seconds:
        raise ValidationFailed(
            "SIGNAL_TOO_SHORT",
            f"Sygnał musi mieć co najmniej {settings.min_signal_seconds:g} s",
            details={"duration_s": round(sig.duration_s, 3)},
        )
    if np.isinf(sig.data).any():
        raise ValidationFailed("SIGNAL_INVALID_VALUES", "Sygnał zawiera wartości nieskończone")
    nan_fraction = float(np.isnan(sig.data).mean())
    if nan_fraction > 0:
        if nan_fraction > MAX_NAN_FRACTION or np.isnan(sig.data).all(axis=0).any():
            raise ValidationFailed(
                "SIGNAL_CONTAINS_NAN",
                "Sygnał zawiera zbyt wiele brakujących wartości (NaN)",
                details={"nan_fraction": round(nan_fraction, 4)},
            )
        sig.data = np.column_stack([_interpolate_nans(c) for c in sig.data.T])
        sig.extra["nan_interpolated_fraction"] = round(nan_fraction, 6)
    if float(np.abs(sig.data).max()) > MAX_ABS_AMPLITUDE:
        raise ValidationFailed("AMPLITUDE_OUT_OF_RANGE", "Amplituda sygnału poza sensownym zakresem")
    flat = [i for i in range(sig.n_channels) if float(np.ptp(sig.data[:, i])) == 0.0]
    if len(flat) == sig.n_channels:
        raise ValidationFailed("SIGNAL_FLAT", "Sygnał jest stały (brak zmienności)")
    if flat:
        sig.extra["flat_channels"] = flat
    if sig.annotations:
        samples = sig.annotations["sample"]
        if samples and (min(samples) < 0 or max(samples) >= sig.n_samples + 1):
            raise ValidationFailed("ANNOTATIONS_OUT_OF_RANGE", "Anotacje wykraczają poza sygnał")
    sig.data = sig.data.astype(np.float32)
