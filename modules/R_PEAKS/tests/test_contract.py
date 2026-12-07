"""Zgodność z kontraktem (shared/contracts) - tak woła nas backend."""

import numpy as np

from modules.R_PEAKS.src.handler import handle
from modules.R_PEAKS.tests.conftest import make_request
from shared.contracts.module_contract import ModuleResponse
from shared.data_io.signal_store import save_signal


def test_ok_response_with_signal_ref(ecg, tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    ref = save_signal(ecg[0], "results/a1/ecg_preprocessing/filtered.npy")
    resp = handle(make_request(signal_ref=ref))
    ModuleResponse.model_validate(resp)
    assert resp["status"] == "ok" and resp["module"] == "R_PEAKS"
    r = resp["results"]
    assert r["count"] == len(r["r_peaks"]) == len(ecg[1])
    assert all(type(i) is int for i in r["r_peaks"])
    assert r["method"] == "pan_tompkins"


def test_signal_inline(ecg):
    resp = handle(make_request(signal=ecg[0]))
    assert resp["status"] == "ok"


def test_2d_signal_uses_channel(ecg, tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    two = np.column_stack([np.zeros_like(ecg[0]), ecg[0]])
    ref = save_signal(two, "signals/s1/signal.npy")
    req = make_request(signal_ref=ref)
    req["channel"] = 1
    assert handle(req)["status"] == "ok"


def _code(resp):
    assert resp["status"] == "error"
    return resp["errors"][0]["code"]


def test_errors(ecg):
    assert _code(handle({"metadata": {"signal_id": "x"}})) == "INVALID_REQUEST"
    assert _code(handle(make_request())) == "MISSING_INPUT"
    assert _code(handle(make_request(signal_ref="nie/ma/takiego.npy"))) == "SIGNAL_NOT_FOUND"
    assert _code(handle(make_request(signal=ecg[0][:100]))) == "SIGNAL_TOO_SHORT"
    assert _code(handle(make_request(signal=np.ones(5000)))) == "FLAT_SIGNAL"
    assert _code(handle(make_request(signal=ecg[0], method="xyz"))) == "UNKNOWN_METHOD"
    assert _code(handle(make_request(signal=ecg[0], method="hilbert"))) == "METHOD_NOT_IMPLEMENTED"
    assert _code(handle(make_request(signal=ecg[0], params={"low_hz": -1}))) == "INVALID_PARAMS"
    bad = ecg[0].copy()
    bad[10] = np.nan
    assert _code(handle(make_request(signal=bad))) == "INVALID_SIGNAL"


def test_unknown_param_is_warning(ecg):
    resp = handle(make_request(signal=ecg[0], params={"cos_tam": 1}))
    assert resp["status"] == "ok"
    assert resp["results"]["warnings"][0]["code"] == "UNKNOWN_PARAM"


def test_user_params_override_defaults(ecg):
    resp = handle(make_request(signal=ecg[0], params={"refractory_ms": 250}))
    assert resp["results"]["params"]["refractory_ms"] == 250
