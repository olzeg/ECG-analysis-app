"""Zgodność z kontraktem shared/contracts (wejście/wyjście, błędy, JSON)."""

import json

import pytest

from modules.HRV1.src.config import MODULE_VERSION
from modules.HRV1.src.handler import handle
from shared.contracts.module_contract import ModuleResponse

from .conftest import make_request, synth_peaks


def test_ok_response_is_valid_contract_and_json(peaks_10min):
    resp = handle(make_request(peaks_10min, method="lomb_scargle"))
    ModuleResponse.model_validate(resp)
    json.dumps(resp, allow_nan=False)
    assert resp["status"] == "ok" and resp["module"] == "HRV1" and resp["version"] == MODULE_VERSION
    r = resp["results"]
    for key in ("mean_rr_ms", "sdnn_ms", "rmssd_ms", "pnn50", "mean_hr_bpm"):
        assert isinstance(r["time_domain"][key], float)
    for key in ("vlf", "lf", "hf", "tp", "lf_hf", "freqs", "psd"):
        assert key in r["frequency_domain"]
    assert len(r["rr_ms"]) == len(peaks_10min) - 1 == len(r["rr_t_s"]) == len(r["nn_mask"])
    assert r["input_source"] == "r_peaks"


def test_default_method_is_lomb_scargle(peaks_10min):
    resp = handle(make_request(peaks_10min))
    assert resp["results"]["method"] == "lomb_scargle"


def test_rr_ms_input_has_priority():
    rr = [800.0, 810.0] * 200
    resp = handle(make_request(None, RR={"rr_ms": rr}))
    assert resp["status"] == "ok" and resp["results"]["input_source"] == "rr_ms"
    assert resp["results"]["time_domain"]["mean_rr_ms"] == pytest.approx(805.0)


def test_params_are_merged_with_defaults(peaks_10min):
    resp = handle(make_request(peaks_10min, method="welch", params={"welch_segment_s": 60.0}))
    p = resp["results"]["params"]
    assert p["welch_segment_s"] == 60.0 and p["interp_fs_hz"] == 4.0


def test_unknown_param_is_warning(peaks_10min):
    resp = handle(make_request(peaks_10min, params={"foo": 1}))
    assert resp["status"] == "ok"
    assert any(w["code"] == "UNKNOWN_PARAM" for w in resp["results"]["warnings"])


@pytest.mark.parametrize("request_kwargs,code", [
    ({"r_peaks": None}, "MISSING_INPUT"),
    ({"r_peaks": [10]}, "TOO_FEW_PEAKS"),
    ({"r_peaks": [0, 360, 720], "method": "fft"}, "UNKNOWN_METHOD"),
    ({"r_peaks": [0, 360, 720], "params": {"rr_min_ms": "abc"}}, "INVALID_PARAMS"),
    ({"r_peaks": [0, 36, 72, 108]}, "TOO_FEW_NN"),     # RR = 100 ms -> wszystkie poza zakresem
])
def test_data_errors_return_status_error(request_kwargs, code):
    resp = handle(make_request(**request_kwargs))
    ModuleResponse.model_validate(resp)
    assert resp["status"] == "error"
    assert resp["errors"][0]["code"] == code
    assert resp["errors"][0]["message"]


def test_invalid_request_shape():
    resp = handle({"sampling_frequency": -1, "metadata": {"signal_id": "x"}})
    assert resp["status"] == "error" and resp["errors"][0]["code"] == "INVALID_REQUEST"


def test_low_quality_warning():
    peaks = synth_peaks(duration_s=300)
    noisy = sorted(set(peaks) | {p + 90 for p in peaks[::3]})   # dodatkowe fałszywe załamki co 3. uderzenie
    resp = handle(make_request(noisy))
    assert resp["status"] == "ok"
    assert any(w["code"] == "LOW_SIGNAL_QUALITY" for w in resp["results"]["warnings"])
