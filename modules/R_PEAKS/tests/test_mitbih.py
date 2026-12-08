"""Test na prawdziwym rekordzie MIT-BIH 100 (pomijany, jeśli nie ma danych).

Pobranie danych: uv run python -m modules.R_PEAKS.validation.download_mitdb
"""

import os
from pathlib import Path

import pytest

from modules.R_PEAKS.src.config import METHODS
from modules.R_PEAKS.src.evaluation import beat_annotations, match
from modules.R_PEAKS.src.pan_tompkins import detect

MITDB = Path(os.environ.get("MITDB_DIR", "data/mitdb"))


@pytest.mark.skipif(not (MITDB / "100.hea").exists(), reason="brak danych MIT-BIH w data/mitdb")
def test_record_100_mlii():
    wfdb = pytest.importorskip("wfdb")
    rec = wfdb.rdrecord(str(MITDB / "100"))
    ann = wfdb.rdann(str(MITDB / "100"), "atr")
    peaks, _ = detect(rec.p_signal[:, 0], rec.fs, **METHODS["pan_tompkins"])
    m = match(peaks, beat_annotations(ann.sample, ann.symbol), rec.fs)
    assert m["sensitivity"] > 0.995 and m["ppv"] > 0.995
