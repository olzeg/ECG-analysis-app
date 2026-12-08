"""Przygotuj lokalny 30-sekundowy sygnał EKG MIT-BIH 100 na potrzeby QA.

Uruchom w katalogu głównym repozytorium:
    uv run --locked python tests/prepare_qa_ecg.py

Jeśli brakuje rekordu 100, skrypt pobierze go z PhysioNet przez wfdb.
Dane MIT-BIH oraz wygenerowany CSV pozostają w data/ (ignorowanym przez Git).
Skrypt nie zmienia istniejącego poprawnego pliku CSV.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import wfdb

RAW_DIR = Path("data/mitdb")
RECORD = RAW_DIR / "100"
OUTPUT = Path("data/qa_mitbih_30s.csv")
FS_HZ = 360
SAMPLES = 30 * FS_HZ


def _valid_existing_csv(path: Path) -> bool:
    """Sprawdź strukturę i długość przygotowanego wcześniej pliku."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            if handle.readline().strip() != "time,lead0":
                return False
        values = np.loadtxt(path, delimiter=",", skiprows=1)
    except (OSError, ValueError):
        return False
    return values.shape == (SAMPLES, 2) and bool(np.isfinite(values).all())


def main() -> None:
    if OUTPUT.is_file() and _valid_existing_csv(OUTPUT):
        print(f"[QA] Gotowy plik: {OUTPUT} ({SAMPLES} probek, fs={FS_HZ} Hz)")
        return

    if OUTPUT.exists():
        raise SystemExit(
            f"[QA] Plik {OUTPUT} istnieje, ale ma nieoczekiwany format. "
            "Sprawdz go lub przenies przed ponownym uruchomieniem skryptu."
        )

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if not RECORD.with_suffix(".hea").is_file() or not RECORD.with_suffix(".dat").is_file():
        print("[QA] Brak rekordu MIT-BIH 100. Pobieram go z PhysioNet...")
        wfdb.dl_database("mitdb", dl_dir=str(RAW_DIR), records=["100"])

    rec = wfdb.rdrecord(str(RECORD), sampto=SAMPLES, channels=[0])
    if rec.fs != FS_HZ or rec.p_signal is None or rec.p_signal.shape != (SAMPLES, 1):
        raise RuntimeError("Nieoczekiwany rozmiar lub czestotliwosc rekordu MIT-BIH 100")

    signal = np.column_stack((np.arange(SAMPLES) / FS_HZ, rec.p_signal[:, 0]))
    if not np.isfinite(signal).all():
        raise RuntimeError("W sygnale wystepuja wartosci NaN lub inf")

    np.savetxt(
        OUTPUT,
        signal,
        delimiter=",",
        header="time,lead0",
        comments="",
        fmt="%.6f",
    )
    print(f"[QA] Utworzono {OUTPUT}: {SAMPLES} probek, fs={FS_HZ} Hz, 30 s")
    print("[QA] Mozna uruchomic testy E2E i benchmark.")


if __name__ == "__main__":
    main()
