"""Testy jednostkowe: downsampling, rejestr modułów, retry, dispatcher, kontrakt."""

from __future__ import annotations

import numpy as np
import pytest
from celery.exceptions import TimeoutError as CeleryTimeout

from ecg_backend.core.errors import ValidationFailed
from ecg_backend.registry import ModuleRegistry, ModuleSpec, get_registry
from ecg_backend.services.dispatcher import CeleryDispatcher, DispatchError
from ecg_backend.services.downsample import minmax_downsample
from ecg_backend.services.retry import RetryExhausted, call_with_retry
from shared.contracts.module_contract import MODULE_QUEUES, MODULE_TASK_NAMES, ModuleRequest, RequestMetadata
from shared.data_io.signal_store import load_channel, resolve_ref, save_signal

# ------------------------------------------------------------------ downsampling


def test_downsample_keeps_extremes():
    x = np.zeros(100_000)
    x[12_345] = 5.0
    x[77_777] = -3.0
    idx, vals = minmax_downsample(x, 1000)
    assert len(idx) <= 1000
    assert 5.0 in vals and -3.0 in vals
    assert np.all(np.diff(idx) > 0)


def test_downsample_short_passthrough():
    x = np.arange(10.0)
    idx, vals = minmax_downsample(x, 100)
    assert idx.tolist() == list(range(10))


# ---------------------------------------------------------------------- registry


def test_registry_adds_dependencies_in_order():
    reg = get_registry()
    assert reg.with_dependencies(["HRV1"]) == ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]
    assert reg.with_dependencies(["R_PEAKS", "ECG_PREPROCESSING"]) == ["ECG_PREPROCESSING", "R_PEAKS"]


def test_registry_matches_shared_contract():
    reg = get_registry()
    for spec in reg.all():
        assert MODULE_TASK_NAMES[spec.name] == spec.task
        assert MODULE_QUEUES[spec.name] == spec.queue


def test_registry_unknown_module_and_method():
    reg = get_registry()
    with pytest.raises(ValidationFailed) as e1:
        reg.with_dependencies(["HEART_CLASS"])
    assert e1.value.code == "UNKNOWN_MODULE"
    with pytest.raises(ValidationFailed) as e2:
        reg.get("R_PEAKS").resolve_method("magic", {})
    assert e2.value.code == "UNKNOWN_METHOD"


def test_registry_merges_default_params():
    method, params = get_registry().get("ECG_PREPROCESSING").resolve_method(None, {"high_hz": 35})
    assert method == "butterworth_bandpass"
    assert params == {"low_hz": 0.5, "high_hz": 35, "order": 4}


def test_registry_detects_cycles():
    specs = {
        "A": ModuleSpec(name="A", task="a", queue="q", depends_on=["B"]),
        "B": ModuleSpec(name="B", task="b", queue="q", depends_on=["A"]),
    }
    with pytest.raises(ValueError):
        ModuleRegistry(specs)


# ------------------------------------------------------------------------- retry


def test_retry_backoff_then_success():
    sleeps: list[float] = []
    calls = {"n": 0}

    def fn(_attempt):
        calls["n"] += 1
        if calls["n"] < 3:
            raise TimeoutError()
        return "ok"

    result, attempts = call_with_retry(fn, is_transient=lambda e: isinstance(e, TimeoutError), sleep=sleeps.append)
    assert (result, attempts) == ("ok", 3)
    assert sleeps == [1.0, 2.0]


def test_retry_non_transient_not_retried():
    sleeps: list[float] = []
    with pytest.raises(ValueError):
        call_with_retry(lambda _: (_ for _ in ()).throw(ValueError("x")), is_transient=lambda e: False, sleep=sleeps.append)
    assert sleeps == []


def test_retry_exhausted():
    with pytest.raises(RetryExhausted) as exc:
        call_with_retry(lambda _: (_ for _ in ()).throw(TimeoutError()), is_transient=lambda e: True, sleep=lambda s: None)
    assert exc.value.attempts == 3


# -------------------------------------------------------------------- dispatcher


class FakeAsyncResult:
    def __init__(self, outcome):
        self.outcome = outcome
        self.revoked = False

    def get(self, **_):
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome

    def revoke(self):
        self.revoked = True


class FakeCelery:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.sent: list[tuple[str, str]] = []

    def send_task(self, name, kwargs=None, queue=None, headers=None):
        self.sent.append((name, queue))
        return FakeAsyncResult(self.outcomes.pop(0))


SPEC = get_registry().get("R_PEAKS")
OK = {"status": "ok", "module": "R_PEAKS", "version": "1.0", "results": {"r_peaks": [1, 2]}, "errors": []}


def dispatcher(outcomes):
    return CeleryDispatcher(FakeCelery(outcomes), sleep=lambda s: None)


def test_celery_dispatcher_sends_to_module_queue():
    d = dispatcher([OK])
    resp, attempts = d.call(SPEC, {"metadata": {}})
    assert resp.results["r_peaks"] == [1, 2] and attempts == 1
    assert d.celery_app.sent == [("r_peaks.analyze", "r_peaks_queue")]


def test_celery_dispatcher_retries_timeouts():
    resp, attempts = dispatcher([CeleryTimeout(), CeleryTimeout(), OK]).call(SPEC, {"metadata": {}})
    assert attempts == 3 and resp.status == "ok"


def test_celery_dispatcher_gives_up_after_timeouts():
    with pytest.raises(DispatchError) as exc:
        dispatcher([CeleryTimeout()] * 3).call(SPEC, {"metadata": {}})
    assert exc.value.code == "MODULE_TIMEOUT" and exc.value.attempts == 3


def test_celery_dispatcher_module_exception_not_retried():
    d = dispatcher([ZeroDivisionError("boom"), OK])
    with pytest.raises(DispatchError) as exc:
        d.call(SPEC, {"metadata": {}})
    assert exc.value.code == "MODULE_EXCEPTION" and exc.value.attempts == 1
    assert len(d.celery_app.sent) == 1


def test_celery_dispatcher_contract_violation():
    with pytest.raises(DispatchError) as exc:
        dispatcher([{"foo": "bar"}]).call(SPEC, {"metadata": {}})
    assert exc.value.code == "MODULE_CONTRACT_VIOLATION"


# ---------------------------------------------------------------------- contract


def test_module_request_roundtrip():
    req = ModuleRequest(
        signal_ref="signals/x/signal.npy",
        sampling_frequency=360,
        method="pan_tompkins",
        metadata=RequestMetadata(signal_id="x"),
    )
    again = ModuleRequest.model_validate(req.model_dump(mode="json"))
    assert again == req


def test_signal_store_roundtrip_and_traversal(tmp_path):
    ref = save_signal(np.arange(20).reshape(10, 2), "signals/a/signal.npy", tmp_path)
    assert load_channel(ref, 1, tmp_path).tolist() == list(range(1, 20, 2))
    for bad in ("../etc/passwd", "/abs/path.npy", "a/../../x.npy"):
        with pytest.raises(ValueError):
            resolve_ref(bad, tmp_path)
