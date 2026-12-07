"""Wspólne dane testowe HRV1: kontrolowane (syntetyczne) sekwencje RR."""

import numpy as np
import pytest


def synth_peaks(duration_s=600.0, fs=360.0, mean_rr=0.8, a_lf=0.05, f_lf=0.1, a_hf=0.03, f_hf=0.25,
                noise_s=0.0, seed=0):
    """Indeksy R dla RR(t) = mean + a_lf sin(2π f_lf t) + a_hf sin(2π f_hf t) [s]."""
    rng = np.random.default_rng(seed)
    t, peaks = 0.0, []
    while t < duration_s:
        rr = mean_rr + a_lf * np.sin(2 * np.pi * f_lf * t) + a_hf * np.sin(2 * np.pi * f_hf * t)
        rr += rng.normal(0.0, noise_s) if noise_s else 0.0
        t += rr
        peaks.append(int(round(t * fs)))
    return peaks


@pytest.fixture
def peaks_10min():
    return synth_peaks()


def make_request(r_peaks, fs=360.0, method=None, params=None, **inputs):
    req = {
        "sampling_frequency": fs,
        "method": method,
        "params": params or {},
        "inputs": {"R_PEAKS": {"r_peaks": r_peaks}} if r_peaks is not None else {},
        "metadata": {"signal_id": "test", "analysis_id": "a1", "step_id": "s1"},
    }
    req["inputs"].update(inputs)
    return req
