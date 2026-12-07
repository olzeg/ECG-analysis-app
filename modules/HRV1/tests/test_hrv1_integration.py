"""HR-4-1: łańcuch EKG -> (mock) preprocessing -> (mock) R_PEAKS -> HRV1.

Używa uproszczonych modułów z backendu, żeby sprawdzić przekazanie wyniku detektora R
i przeliczenie indeksów przez fs. Gdy moduł R_PEAKS będzie gotowy, wystarczy
podmienić funkcję detektora.
"""

import numpy as np
import pytest

from ecg_backend.mock_modules.algorithms import ecg_preprocessing, r_peaks
from modules.HRV1.src.handler import handle
from shared.data_io import save_signal


def synthetic_ecg(seconds, fs, hr_bpm, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * fs)) / fs
    x = 0.05 * rng.normal(size=t.size)
    for beat in np.arange(0.5, seconds - 0.5, 60.0 / hr_bpm):
        x += 1.2 * np.exp(-((t - beat) ** 2) / (2 * 0.012**2))
    return np.c_[x, x]


@pytest.mark.parametrize("fs,hr", [(360.0, 72), (250.0, 60), (500.0, 90)])
def test_chain_with_r_peaks_output(tmp_path, fs, hr):
    data_dir = str(tmp_path)
    save_signal(synthetic_ecg(180, fs, hr), "signals/s1/signal.npy", data_dir)
    meta = {"signal_id": "s1", "analysis_id": "a1"}
    pre = ecg_preprocessing({"signal_ref": "signals/s1/signal.npy", "sampling_frequency": fs, "channel": 0,
                             "output_prefix": "results/a1/pre", "metadata": meta}, data_dir)
    rp = r_peaks({"signal_ref": pre["results"]["signal_ref"], "sampling_frequency": fs,
                  "inputs": {"ECG_PREPROCESSING": pre["results"]}, "metadata": meta}, data_dir)
    assert rp["status"] == "ok"
    resp = handle({"sampling_frequency": fs, "inputs": {"R_PEAKS": rp["results"]}, "metadata": meta})
    assert resp["status"] == "ok"
    td = resp["results"]["time_domain"]
    assert td["mean_hr_bpm"] == pytest.approx(hr, rel=0.02)      # poprawne przeliczenie przez fs
    assert td["mean_rr_ms"] == pytest.approx(60000 / hr, rel=0.02)
