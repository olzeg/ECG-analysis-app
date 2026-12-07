"""Pobiera rekordy MIT-BIH Arrhythmia Database z PhysioNet do data/mitdb.

    uv run python -m modules.R_PEAKS.validation.download_mitdb            # tylko rekord 100
    uv run python -m modules.R_PEAKS.validation.download_mitdb --all      # wszystkie 48 (~100 MB)

Danych NIE commitujemy (data/ jest w .gitignore).
"""

from __future__ import annotations

import argparse

import wfdb

ALL_RECORDS = [str(r) for r in [*range(100, 125), *range(200, 235)]
               if r not in (110, 120, 204, 206, 211, 216, 218, 224, 225, 226, 227, 229)]

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--records", nargs="*", default=["100"])
    ap.add_argument("--dir", default="data/mitdb")
    a = ap.parse_args()
    records = ALL_RECORDS if a.all else a.records
    wfdb.dl_database("mitdb", dl_dir=a.dir, records=records)
    print(f"Pobrano {len(records)} rekord(ów) do {a.dir}")
