"""Wspólne dane testowe R_PEAKS: syntetyczny sygnał EKG o znanych pozycjach R."""

import numpy as np
import pytest


def synth_ecg(duration_s=30.0, fs=360.0, mean_rr_s=0.8, noise=0.02, invert=False, seed=0):
    """Sztuczne EKG: fala P, zespół QRS, fala T + dryf linii + szum.

    Zwraca (sygnał, prawdziwe indeksy R).
    """
    rng = np.random.default_rng(seed)
    t = np.arange(int(duration_s * fs)) / fs
    x = np.zeros_like(t)
    peaks, tr = [], 0.5
    while tr < duration_s - 0.5:
        peaks.append(int(round(tr * fs)))
        for offset, amp, width in [(-0.18, 0.15, 0.025),   # P
                                   (-0.025, -0.12, 0.008),  # Q
                                   (0.0, 1.0, 0.010),       # R
                                   (0.025, -0.25, 0.008),   # S
                                   (0.28, 0.30, 0.050)]:    # T
            x += amp * np.exp(-((t - tr - offset) ** 2) / (2 * width**2))
        tr += mean_rr_s + rng.normal(0, 0.03)
    x += 0.2 * np.sin(2 * np.pi * 0.2 * t)            # oddech / dryf linii
    x += rng.normal(0, noise, size=t.size)
    return (-x if invert else x), np.asarray(peaks)


@pytest.fixture
def ecg():
    return synth_ecg()


def make_request(signal=None, signal_ref=None, fs=360.0, method=None, params=None):
    req = {
        "signal_ref": signal_ref,
        "sampling_frequency": fs,
        "method": method,
        "params": params or {},
        "metadata": {"signal_id": "test", "analysis_id": "a1", "step_id": "s1"},
    }
    if signal is not None:
        req["signal"] = [float(v) for v in signal]
    return req
