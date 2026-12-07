"""Parametry czasowe na znanych RR - wartości policzone ręcznie."""

import math

import numpy as np
import pytest

from modules.HRV1.src.rr import prepare_rr, rr_to_times
from modules.HRV1.src.time_domain import compute_time_domain


def td(rr):
    s = prepare_rr(rr, correction="none")
    return compute_time_domain(s.nn_ms, s.diffs_ms, s.nn_t_s)


def test_hand_computed_values():
    rr = [800, 860, 780, 840, 900, 820]
    r = td(rr)
    mean = sum(rr) / 6
    sdnn = math.sqrt(sum((x - mean) ** 2 for x in rr) / 5)
    diffs = [60, -80, 60, 60, -80]
    rmssd = math.sqrt(sum(d * d for d in diffs) / 5)
    assert r["mean_rr_ms"] == pytest.approx(mean)
    assert r["sdnn_ms"] == pytest.approx(sdnn)
    assert r["rmssd_ms"] == pytest.approx(rmssd)
    assert r["nn50"] == 5 and r["pnn50"] == pytest.approx(100.0)
    assert r["mean_hr_bpm"] == pytest.approx(60000 / mean)
    assert r["cvnn_pct"] == pytest.approx(100 * sdnn / mean)


def test_pnn50_threshold_is_strict():
    r = td([800, 850, 800, 851, 800])   # |d| = 50, 50, 51, 51
    assert r["nn50"] == 2 and r["pnn50"] == pytest.approx(50.0)


def test_constant_rr():
    r = td([1000] * 20)
    assert r["sdnn_ms"] == 0 and r["rmssd_ms"] == 0 and r["pnn50"] == 0
    assert r["mean_hr_bpm"] == pytest.approx(60.0)


def test_insufficient_data_gives_null_not_zero():
    s = prepare_rr([800], correction="none")
    r = compute_time_domain(s.nn_ms, s.diffs_ms, s.nn_t_s)
    assert r["mean_rr_ms"] == 800
    assert r["sdnn_ms"] is None and r["rmssd_ms"] is None and r["pnn50"] is None


def test_against_numpy_reference_random():
    rng = np.random.default_rng(42)
    rr = 800 + rng.normal(0, 40, 500)
    r = td(rr)
    d = np.diff(rr)
    assert r["sdnn_ms"] == pytest.approx(np.std(rr, ddof=1))
    assert r["rmssd_ms"] == pytest.approx(np.sqrt(np.mean(d**2)))
    assert r["pnn50"] == pytest.approx(100 * np.mean(np.abs(d) > 50))


def test_sdann_requires_two_full_segments():
    short = td([800] * 300)              # 240 s
    assert short["sdann_ms"] is None
    rr = np.r_[np.full(400, 800.0), np.full(400, 900.0)]   # 320 s + 360 s
    s = prepare_rr(rr, correction="none")
    r = compute_time_domain(s.nn_ms, s.diffs_ms, rr_to_times(rr))
    assert r["sdann_ms"] is not None and r["sdann_ms"] > 0
