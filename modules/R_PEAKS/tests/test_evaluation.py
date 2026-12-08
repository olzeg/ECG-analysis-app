import pytest

from modules.R_PEAKS.src.evaluation import beat_annotations, match


def test_perfect_match():
    m = match([100, 400, 700], [100, 400, 700], fs=360)
    assert (m["tp"], m["fp"], m["fn"], m["f1"]) == (3, 0, 0, 1.0)


def test_counts_fp_and_fn():
    # 700 brak (FN), 1000 nadmiarowe (FP), 405 w tolerancji (TP)
    m = match(detected=[100, 405, 1000], reference=[100, 400, 700], fs=360)
    assert (m["tp"], m["fp"], m["fn"]) == (2, 1, 1)
    assert m["sensitivity"] == pytest.approx(2 / 3)
    assert m["ppv"] == pytest.approx(2 / 3)


def test_one_to_one_matching():
    # Dwie detekcje przy jednej anotacji: tylko jedna jest TP
    m = match(detected=[398, 402], reference=[400], fs=360)
    assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 0)


def test_outside_tolerance():
    m = match(detected=[460], reference=[400], fs=360, tolerance_ms=150)  # 167 ms
    assert (m["tp"], m["fp"], m["fn"]) == (0, 1, 1)
    assert m["f1"] is None


def test_beat_annotations_filters_non_beats():
    out = beat_annotations([10, 20, 30, 40], ["N", "+", "V", "~"])
    assert out.tolist() == [10, 30]
