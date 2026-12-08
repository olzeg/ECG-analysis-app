import numpy as np

from modules.R_PEAKS.src.config import METHODS
from modules.R_PEAKS.src.evaluation import match
from modules.R_PEAKS.src.pan_tompkins import detect
from modules.R_PEAKS.tests.conftest import synth_ecg

FS = 360.0
P = METHODS["pan_tompkins"]


def test_finds_all_peaks_on_clean_signal(ecg):
    x, true = ecg
    peaks, _ = detect(x, FS, **P)
    m = match(peaks, true, FS, tolerance_ms=50)
    assert m["fn"] == 0 and m["fp"] == 0


def test_positions_are_precise(ecg):
    x, true = ecg
    peaks, _ = detect(x, FS, **P)
    assert np.max(np.abs(peaks - true)) <= 2  # <= ~5 ms


def test_noisy_signal():
    x, true = synth_ecg(noise=0.1, seed=3)
    m = match(detect(x, FS, **P)[0], true, FS)
    assert m["f1"] > 0.98


def test_inverted_signal_detected_as_negative_polarity():
    x, true = synth_ecg(invert=True)
    peaks, info = detect(x, FS, **P)
    assert info["polarity"] == "negative"
    assert match(peaks, true, FS, tolerance_ms=50)["f1"] == 1.0


def test_t_wave_not_detected_as_r():
    x, true = synth_ecg(mean_rr_s=1.2)  # wolny rytm, wyraźne fale T
    peaks, _ = detect(x, FS, **P)
    assert len(peaks) == len(true)


def test_output_is_sorted_int_and_respects_refractory(ecg):
    peaks, _ = detect(ecg[0], FS, **P)
    assert peaks.dtype == np.int64
    assert np.all(np.diff(peaks) > 0.2 * FS)


def test_other_sampling_frequency():
    x, true = synth_ecg(fs=250.0)
    m = match(detect(x, 250.0, **P)[0], true, 250.0, tolerance_ms=50)
    assert m["f1"] == 1.0
