"""Metody częstotliwościowe na sygnałach o znanym widmie (sinusy LF/HF)."""

import numpy as np
import pytest
from scipy import signal as sps

from modules.HRV1.src.analysis import analyze_peaks
from modules.HRV1.src.frequency_domain import band_power, lomb_scargle_power

from .conftest import synth_peaks

METHODS = ["dft", "lomb_scargle", "welch"]
A_LF, A_HF = 50.0, 30.0            # amplitudy modulacji RR [ms]
EXP_LF, EXP_HF = A_LF**2 / 2, A_HF**2 / 2   # moc sinusa = A²/2 [ms²]


@pytest.mark.parametrize("method", METHODS)
def test_band_powers_match_analytic_values(method, peaks_10min):
    fd = analyze_peaks(peaks_10min, 360.0, method=method)["frequency_domain"]
    assert fd["lf"] == pytest.approx(EXP_LF, rel=0.05)
    assert fd["hf"] == pytest.approx(EXP_HF, rel=0.05)
    assert fd["lf_hf"] == pytest.approx(EXP_LF / EXP_HF, rel=0.08)
    assert fd["vlf"] < 0.01 * EXP_LF
    assert fd["lf_peak_hz"] == pytest.approx(0.10, abs=0.005)
    assert fd["hf_peak_hz"] == pytest.approx(0.25, abs=0.005)
    assert fd["lf_nu"] + fd["hf_nu"] == pytest.approx(100.0)


@pytest.mark.parametrize("method", METHODS)
def test_total_power_close_to_variance(method):
    peaks = synth_peaks(duration_s=600, noise_s=0.01, seed=3)
    res = analyze_peaks(peaks, 360.0, method=method)
    var = res["time_domain"]["sdnn_ms"] ** 2
    # szum biały rozkłada się do Nyquista (~0.6 Hz), TP liczymy do 0.4 Hz
    assert 0.75 * var < res["frequency_domain"]["tp"] < 1.05 * var


@pytest.mark.parametrize("method", METHODS)
def test_spectrum_output_for_plot(method, peaks_10min):
    fd = analyze_peaks(peaks_10min, 360.0, method=method)["frequency_domain"]
    assert len(fd["freqs"]) == len(fd["psd"]) > 10
    assert len(fd["freqs"]) <= 1000
    assert max(fd["freqs"]) <= 0.5 + 1e-9
    assert set(fd["bands"]) == {"vlf", "lf", "hf", "tp"}


def test_lomb_scargle_matches_scipy_implementation():
    rng = np.random.default_rng(1)
    t = np.sort(rng.uniform(0, 300, 400))
    y = np.sin(2 * np.pi * 0.12 * t) + rng.normal(0, 0.3, t.size)
    y -= y.mean()
    f = np.linspace(0.005, 0.5, 200)
    ours = lomb_scargle_power(t, y, f)
    ref = sps.lombscargle(t, y, 2 * np.pi * f)
    np.testing.assert_allclose(ours, ref, rtol=1e-8, atol=1e-10 * ref.max())


def test_lomb_scargle_robust_to_removed_beats():
    peaks = np.asarray(synth_peaks())
    keep = np.ones(peaks.size, bool)
    keep[np.random.default_rng(0).choice(peaks.size - 2, 15, replace=False) + 1] = False   # ~2% pominiętych
    fd = analyze_peaks(peaks[keep], 360.0, method="lomb_scargle")["frequency_domain"]
    assert fd["lf"] == pytest.approx(EXP_LF, rel=0.1)
    assert fd["hf"] == pytest.approx(EXP_HF, rel=0.1)


def test_band_power_edge_interpolation():
    f = np.linspace(0, 1, 11)
    p = np.ones_like(f)
    assert band_power(f, p, 0.04, 0.15) == pytest.approx(0.11)
    assert band_power(f, p, 0.15, 0.4) == pytest.approx(0.25)


def test_short_record_gives_null_bands_and_warnings():
    peaks = synth_peaks(duration_s=90)
    res = analyze_peaks(peaks, 360.0)
    fd = res["frequency_domain"]
    assert fd["hf"] is not None
    assert fd["lf"] is None and fd["lf_hf"] is None and fd["vlf"] is None
    codes = {w["code"] for w in res["warnings"]}
    assert {"TOO_SHORT_FOR_LF", "TOO_SHORT_FOR_VLF", "SHORT_RECORDING"} <= codes


def test_very_short_record_no_frequency_domain():
    res = analyze_peaks(synth_peaks(duration_s=30), 360.0)
    fd = res["frequency_domain"]
    assert fd["tp"] is None and fd["hf"] is None and fd["psd"] == []
    assert res["comparison"] is None
    assert any(w["code"] == "TOO_SHORT_FOR_FREQUENCY" for w in res["warnings"])
    assert res["time_domain"]["sdnn_ms"] is not None


def test_methods_agree_with_each_other(peaks_10min):
    cmp = analyze_peaks(peaks_10min, 360.0)["comparison"]
    lfs = [cmp[m]["lf"] for m in METHODS]
    hfs = [cmp[m]["hf"] for m in METHODS]
    assert max(lfs) / min(lfs) < 1.05 and max(hfs) / min(hfs) < 1.05
