import numpy as np
import pytest

from modules.HRV1.src.rr import HRVInputError, peaks_to_rr, prepare_rr


def test_peaks_to_rr_uses_sampling_frequency():
    rr, t, w = peaks_to_rr([0, 360, 720, 1080], 360.0)
    np.testing.assert_allclose(rr, [1000, 1000, 1000])
    np.testing.assert_allclose(t, [1, 2, 3])
    assert w == []


def test_peaks_to_rr_other_fs():
    rr, _, _ = peaks_to_rr([0, 250, 500], 250.0)
    np.testing.assert_allclose(rr, [1000, 1000])
    rr, _, _ = peaks_to_rr([0, 128, 224], 128.0)
    np.testing.assert_allclose(rr, [1000, 750])


def test_unsorted_peaks_are_sorted_with_warning():
    rr, _, w = peaks_to_rr([720, 0, 360, 360], 360.0)
    np.testing.assert_allclose(rr, [1000, 1000])
    assert w[0]["code"] == "UNSORTED_PEAKS"


@pytest.mark.parametrize("peaks,fs,code", [
    ([100], 360.0, "TOO_FEW_PEAKS"),
    ([], 360.0, "TOO_FEW_PEAKS"),
    ([0, 360], 0.0, "INVALID_SAMPLING_FREQUENCY"),
    ([-5, 360], 360.0, "INVALID_R_PEAKS"),
    ([0, float("nan")], 360.0, "INVALID_R_PEAKS"),
    (["a", "b"], 360.0, "INVALID_R_PEAKS"),
])
def test_invalid_peaks(peaks, fs, code):
    with pytest.raises(HRVInputError) as exc:
        peaks_to_rr(peaks, fs)
    assert exc.value.code == code


def test_range_rule_rejects_non_physiological_rr():
    rr = [800, 810, 250, 790, 2500, 800, 805]
    s = prepare_rr(rr)
    assert list(s.valid) == [True, True, False, True, False, True, True]
    assert s.rejected["range"] == 2


def test_ectopic_rule_detects_premature_beat():
    rr = [800] * 10 + [560, 1040] + [800] * 10   # przedwczesne + pauza wyrównawcza
    s = prepare_rr(rr)
    assert not s.valid[10] and not s.valid[11]
    assert s.rejected["ectopic"] == 2
    assert s.n_rr == 22 and s.nn_ms.size == 20


def test_remove_does_not_create_artificial_successive_differences():
    rr = [800, 810, 800, 810, 1600, 800, 810, 800]   # pominięty załamek -> 1600 ms
    s = prepare_rr(rr, correction="remove")
    # różnice tylko z sąsiednich NN: 3 przed i 2 po artefakcie
    assert s.diffs_ms.size == 5
    assert np.all(np.abs(s.diffs_ms) == 10)


def test_interpolate_keeps_length():
    rr = [800, 810, 800, 810, 1600, 800, 810, 800]
    s = prepare_rr(rr, correction="interpolate")
    assert s.nn_ms.size == len(rr)
    assert 795 <= s.nn_ms[4] <= 815


def test_none_keeps_everything_but_reports():
    rr = [800, 810, 800, 810, 1600, 800, 810, 800]
    s = prepare_rr(rr, correction="none")
    assert s.nn_ms.size == len(rr)
    assert s.n_rejected == 1
    assert s.warnings[0]["code"] == "ARTIFACTS_NOT_CORRECTED"


def test_beat_labels_mark_non_normal_pairs():
    rr = [800] * 5
    labels = ["N", "N", "V", "N", "N", "N"]
    s = prepare_rr(rr, beat_labels=labels)
    assert list(s.valid) == [True, False, False, True, True]
    assert s.rejected["label"] == 2


@pytest.mark.parametrize("kwargs,code", [
    ({"rr_ms": []}, "TOO_FEW_RR"),
    ({"rr_ms": [800, -1]}, "INVALID_RR"),
    ({"rr_ms": [800, float("inf")]}, "INVALID_RR"),
    ({"rr_ms": [800, 800], "correction": "magic"}, "INVALID_PARAMS"),
    ({"rr_ms": [800, 800], "rr_min_ms": 900, "rr_max_ms": 500}, "INVALID_PARAMS"),
    ({"rr_ms": [800, 800], "beat_labels": ["N"]}, "INVALID_LABELS"),
])
def test_prepare_rr_errors(kwargs, code):
    with pytest.raises(HRVInputError) as exc:
        prepare_rr(**kwargs)
    assert exc.value.code == code
