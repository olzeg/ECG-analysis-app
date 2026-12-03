"""Orkiestrator: kolejność, statusy, błędy, ponowne dostarczenie, ponowne użycie wyników."""

from __future__ import annotations

from ecg_backend.db.models import Analysis, AnalysisStatus, StepStatus
from ecg_backend.schemas.analyses import AnalysisCreate
from ecg_backend.services.analysis_service import create_analysis
from ecg_backend.services.dispatcher import DispatchError


def new_analysis(container, signal_id, modules=("HRV1",), key=None) -> str:
    with container.session_factory() as s:
        body = AnalysisCreate(signal_id=signal_id, modules=[{"name": m} for m in modules])
        a, _ = create_analysis(s, container.registry, body, key, "req-1")
        return a.id


def load(container, analysis_id) -> Analysis:
    s = container.session_factory()
    return s.get(Analysis, analysis_id)


def test_full_chain_done(container, fake_dispatcher, uploaded_signal):
    aid = new_analysis(container, uploaded_signal["id"])
    assert container.orchestrator.run(aid) == AnalysisStatus.DONE
    a = load(container, aid)
    assert [s.module for s in a.steps] == ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]
    assert all(s.status == StepStatus.DONE for s in a.steps)
    assert fake_dispatcher.calls == ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]
    peaks = a.steps[1].result.results["r_peaks"]
    assert 20 <= len(peaks) <= 28  # ~72 bpm przez 20 s
    hr = a.steps[2].result.results["time_domain"]["mean_hr_bpm"]
    assert 60 < hr < 85
    assert a.steps[0].module_version and a.steps[0].duration_ms is not None


def test_failed_dependency_skips_dependants(container, fake_dispatcher, uploaded_signal):
    fake_dispatcher.overrides["R_PEAKS"] = lambda req: {
        "status": "error", "module": "R_PEAKS", "version": "1", "errors": [{"code": "NO_PEAKS", "message": "x"}]
    }
    aid = new_analysis(container, uploaded_signal["id"])
    assert container.orchestrator.run(aid) == AnalysisStatus.PARTIAL
    steps = {s.module: s for s in load(container, aid).steps}
    assert steps["ECG_PREPROCESSING"].status == StepStatus.DONE
    assert steps["R_PEAKS"].status == StepStatus.FAILED
    assert steps["R_PEAKS"].error["code"] == "NO_PEAKS"
    assert steps["HRV1"].status == StepStatus.SKIPPED
    assert steps["HRV1"].error["code"] == "DEPENDENCY_FAILED"
    assert "HRV1" not in fake_dispatcher.calls


def test_first_step_failure_fails_analysis(container, fake_dispatcher, uploaded_signal):
    fake_dispatcher.overrides["ECG_PREPROCESSING"] = lambda req: DispatchError("MODULE_TIMEOUT", "timeout", 3)
    aid = new_analysis(container, uploaded_signal["id"])
    assert container.orchestrator.run(aid) == AnalysisStatus.FAILED
    step = load(container, aid).steps[0]
    assert step.attempts == 3 and step.error["code"] == "MODULE_TIMEOUT"


def test_missing_signal_ref_from_preprocessing(container, fake_dispatcher, uploaded_signal):
    fake_dispatcher.overrides["ECG_PREPROCESSING"] = lambda req: {
        "status": "ok", "module": "ECG_PREPROCESSING", "version": "1", "results": {}
    }
    aid = new_analysis(container, uploaded_signal["id"], modules=("R_PEAKS",))
    container.orchestrator.run(aid)
    steps = load(container, aid).steps
    assert steps[1].status == StepStatus.FAILED and steps[1].error["code"] == "MISSING_INPUT"


def test_redelivery_does_not_recompute_done_steps(container, fake_dispatcher, uploaded_signal):
    aid = new_analysis(container, uploaded_signal["id"])
    # symulacja: worker padł po pierwszym kroku (analiza RUNNING, krok 1 DONE)
    fake_dispatcher.overrides["R_PEAKS"] = lambda req: (_ for _ in ()).throw(SystemExit())
    try:
        container.orchestrator.run(aid)
    except SystemExit:
        pass
    a = load(container, aid)
    assert a.status == AnalysisStatus.RUNNING
    assert a.steps[0].status == StepStatus.DONE and a.steps[1].status == StepStatus.RUNNING
    del fake_dispatcher.overrides["R_PEAKS"]
    fake_dispatcher.calls.clear()
    assert container.orchestrator.run(aid) == AnalysisStatus.DONE
    assert fake_dispatcher.calls == ["R_PEAKS", "HRV1"]


def test_finished_analysis_is_not_rerun(container, fake_dispatcher, uploaded_signal):
    aid = new_analysis(container, uploaded_signal["id"])
    container.orchestrator.run(aid)
    fake_dispatcher.calls.clear()
    assert container.orchestrator.run(aid) == AnalysisStatus.DONE
    assert fake_dispatcher.calls == []


def test_max_runs_exceeded(container, uploaded_signal):
    aid = new_analysis(container, uploaded_signal["id"])
    with container.session_factory() as s:
        s.get(Analysis, aid).runs = container.orchestrator.max_runs
        s.commit()
    assert container.orchestrator.run(aid) == AnalysisStatus.FAILED
    assert load(container, aid).error["code"] == "MAX_RUNS_EXCEEDED"


def test_results_are_reused_for_identical_input(container, fake_dispatcher, uploaded_signal):
    first = new_analysis(container, uploaded_signal["id"])
    container.orchestrator.run(first)
    fake_dispatcher.calls.clear()
    second = new_analysis(container, uploaded_signal["id"])
    assert container.orchestrator.run(second) == AnalysisStatus.DONE
    assert fake_dispatcher.calls == []
    a1, a2 = load(container, first), load(container, second)
    assert all(s.reused_from_step_id for s in a2.steps)
    assert a2.steps[2].result.results == a1.steps[2].result.results


def test_changed_params_are_not_reused(container, fake_dispatcher, uploaded_signal):
    container.orchestrator.run(new_analysis(container, uploaded_signal["id"]))
    fake_dispatcher.calls.clear()
    with container.session_factory() as s:
        body = AnalysisCreate(
            signal_id=uploaded_signal["id"],
            modules=[{"name": "ECG_PREPROCESSING", "params": {"high_hz": 30}}, {"name": "HRV1"}],
        )
        a, _ = create_analysis(s, container.registry, body, None, None)
    container.orchestrator.run(a.id)
    # zmiana parametrów preprocessingu zmienia hash wejścia całego łańcucha
    assert fake_dispatcher.calls == ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]


def test_internal_error_marks_analysis_failed(container, uploaded_signal, monkeypatch):
    aid = new_analysis(container, uploaded_signal["id"])

    def boom(*args, **kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(container.orchestrator, "_build_request", boom)
    assert container.orchestrator.run(aid) == AnalysisStatus.FAILED
    a = load(container, aid)
    assert a.error["code"] == "INTERNAL_ERROR"
    assert a.steps[0].status == StepStatus.FAILED
