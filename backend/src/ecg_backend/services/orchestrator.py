"""Orkiestrator analizy: uruchamia kroki w kolejności zależności.

Ten sam kod działa w workerze Celery (tryb docelowy) i w procesie API (tryb
``inline``). Jest odporny na ponowne dostarczenie zadania: kroki zakończone
(DONE/FAILED/SKIPPED) nie są liczone drugi raz.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ecg_backend.core.context import analysis_id_var, request_id_var
from ecg_backend.db.models import (
    FINAL_ANALYSIS_STATUSES,
    FINAL_STEP_STATUSES,
    Analysis,
    AnalysisStatus,
    AnalysisStep,
    ModuleResult,
    Signal,
    StepStatus,
    utcnow,
)
from ecg_backend.registry import ModuleRegistry, ModuleSpec
from ecg_backend.services.analysis_service import stable_hash
from ecg_backend.services.dispatcher import DispatchError, Dispatcher
from ecg_backend.services.storage import LocalStorage
from shared.contracts.module_contract import ModuleRequest, RequestMetadata

logger = logging.getLogger(__name__)


class StepInputError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class Orchestrator:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        registry: ModuleRegistry,
        dispatcher: Dispatcher,
        storage: LocalStorage,
        max_runs: int = 5,
        reuse_results: bool = True,
    ) -> None:
        self.session_factory = session_factory
        self.registry = registry
        self.dispatcher = dispatcher
        self.storage = storage
        self.max_runs = max_runs
        self.reuse_results = reuse_results

    # ------------------------------------------------------------------ public
    def run(self, analysis_id: str) -> str | None:
        token = analysis_id_var.set(analysis_id)
        try:
            with self.session_factory() as session:
                analysis = session.get(Analysis, analysis_id)
                if analysis is None:
                    logger.error("analysis_not_found")
                    return None
                rid_token = request_id_var.set(analysis.request_id)
                try:
                    return self._run(session, analysis)
                except Exception:
                    # nieoczekiwany błąd backendu: analiza nie może zostać w RUNNING na zawsze
                    logger.exception("analysis_internal_error")
                    session.rollback()
                    analysis = session.get(Analysis, analysis_id)
                    self._abort(session, analysis, "INTERNAL_ERROR", "Wewnętrzny błąd orkiestratora")
                    return analysis.status
                finally:
                    request_id_var.reset(rid_token)
        finally:
            analysis_id_var.reset(token)

    # ----------------------------------------------------------------- private
    def _run(self, session: Session, analysis: Analysis) -> str:
        if analysis.status in FINAL_ANALYSIS_STATUSES:
            logger.info("analysis_already_finished", extra={"status": analysis.status})
            return analysis.status

        analysis.runs += 1
        if analysis.runs > self.max_runs:
            self._abort(session, analysis, "MAX_RUNS_EXCEEDED", "Analiza przerwana po zbyt wielu próbach")
            return analysis.status

        analysis.status = AnalysisStatus.RUNNING
        analysis.started_at = analysis.started_at or utcnow()
        session.commit()
        logger.info("analysis_started", extra={"run": analysis.runs, "steps": len(analysis.steps)})

        signal = analysis.signal
        by_module = {s.module: s for s in analysis.steps}
        for step in analysis.steps:
            if step.status in FINAL_STEP_STATUSES:
                continue
            self._run_step(session, analysis, signal, step, by_module)

        statuses = [s.status for s in analysis.steps]
        if all(s == StepStatus.DONE for s in statuses):
            analysis.status = AnalysisStatus.DONE
        elif any(s == StepStatus.DONE for s in statuses):
            analysis.status = AnalysisStatus.PARTIAL
        else:
            analysis.status = AnalysisStatus.FAILED
        analysis.finished_at = utcnow()
        session.commit()
        logger.info("analysis_finished", extra={"status": analysis.status})
        return analysis.status

    def _abort(self, session: Session, analysis: Analysis, code: str, message: str) -> None:
        for step in analysis.steps:
            if step.status not in FINAL_STEP_STATUSES:
                step.status = StepStatus.FAILED
                step.error = {"code": code, "message": message}
                step.finished_at = utcnow()
        analysis.status = AnalysisStatus.FAILED
        analysis.error = {"code": code, "message": message}
        analysis.finished_at = utcnow()
        session.commit()
        logger.error("analysis_aborted", extra={"code": code})

    def _finish_step(self, session: Session, step: AnalysisStep, status: StepStatus, error: dict | None = None) -> None:
        step.status = status
        step.error = error
        step.finished_at = utcnow()
        if step.started_at:
            step.duration_ms = int((step.finished_at - _aware(step.started_at)).total_seconds() * 1000)
        session.commit()
        logger.info(
            "step_finished",
            extra={"module_name": step.module, "status": status, "attempts": step.attempts, "duration_ms": step.duration_ms},
        )

    def _run_step(
        self,
        session: Session,
        analysis: Analysis,
        signal: Signal,
        step: AnalysisStep,
        by_module: dict[str, AnalysisStep],
    ) -> None:
        if step.module not in self.registry:
            self._finish_step(session, step, StepStatus.FAILED, {"code": "UNKNOWN_MODULE", "message": step.module})
            return
        spec = self.registry.get(step.module)
        deps = [by_module[d] for d in step.depends_on if d in by_module]
        failed_deps = [d.module for d in deps if d.status != StepStatus.DONE]
        if failed_deps:
            self._finish_step(
                session,
                step,
                StepStatus.SKIPPED,
                {
                    "code": "DEPENDENCY_FAILED",
                    "message": f"Nie wykonano, bo nie powiodły się: {', '.join(failed_deps)}",
                    "details": {"modules": failed_deps},
                },
            )
            return

        step.input_hash = stable_hash(
            {
                "signal": signal.sha256,
                "channel": analysis.channel,
                "module": step.module,
                "method": step.method,
                "params": step.params,
                "deps": [d.input_hash for d in deps],
            }
        )
        if self.reuse_results and self._try_reuse(session, step):
            return

        try:
            request = self._build_request(analysis, signal, step, spec, deps, by_module)
        except StepInputError as exc:
            self._finish_step(session, step, StepStatus.FAILED, {"code": exc.code, "message": exc.message})
            return

        step.status = StepStatus.RUNNING
        step.started_at = utcnow()
        session.commit()
        started = time.perf_counter()
        try:
            response, attempts = self.dispatcher.call(spec, request)
        except DispatchError as exc:
            step.attempts += exc.attempts
            self._finish_step(
                session, step, StepStatus.FAILED, {"code": exc.code, "message": exc.message, "details": exc.details}
            )
            return
        step.attempts += attempts
        step.module_version = response.version
        if response.status == "ok":
            step.result = ModuleResult(
                module=step.module,
                module_version=response.version,
                input_hash=step.input_hash,
                results=response.results,
            )
            self._finish_step(session, step, StepStatus.DONE)
        else:
            errors = [e.model_dump() for e in response.errors]
            first = errors[0] if errors else {"code": "MODULE_ERROR", "message": "Moduł zwrócił błąd"}
            self._finish_step(
                session,
                step,
                StepStatus.FAILED,
                {"code": first.get("code", "MODULE_ERROR"), "message": first.get("message", ""), "details": {"errors": errors}},
            )
        logger.debug("step_elapsed", extra={"elapsed_s": round(time.perf_counter() - started, 3)})

    def _try_reuse(self, session: Session, step: AnalysisStep) -> bool:
        latest_version = session.scalar(
            select(ModuleResult.module_version)
            .where(ModuleResult.module == step.module)
            .order_by(ModuleResult.created_at.desc())
            .limit(1)
        )
        if latest_version is None:
            return False
        previous = session.scalar(
            select(ModuleResult)
            .join(AnalysisStep, ModuleResult.step_id == AnalysisStep.id)
            .where(
                ModuleResult.input_hash == step.input_hash,
                ModuleResult.module_version == latest_version,
                AnalysisStep.status == StepStatus.DONE,
                AnalysisStep.id != step.id,
            )
            .order_by(ModuleResult.created_at.desc())
            .limit(1)
        )
        if previous is None:
            return False
        ref = previous.results.get("signal_ref") if isinstance(previous.results, dict) else None
        if ref and not self.storage.exists(ref):
            return False
        step.started_at = utcnow()
        step.module_version = previous.module_version
        step.reused_from_step_id = previous.step_id
        step.result = ModuleResult(
            module=step.module,
            module_version=previous.module_version,
            input_hash=step.input_hash,
            results=previous.results,
        )
        logger.info("step_result_reused", extra={"module_name": step.module, "from_step": previous.step_id})
        self._finish_step(session, step, StepStatus.DONE)
        return True

    def _build_request(
        self,
        analysis: Analysis,
        signal: Signal,
        step: AnalysisStep,
        spec: ModuleSpec,
        deps: list[AnalysisStep],
        by_module: dict[str, AnalysisStep],
    ) -> dict[str, Any]:
        if spec.signal_source == "raw":
            signal_ref: str | None = signal.data_ref
        elif spec.signal_source == "none":
            signal_ref = None
        else:
            source = by_module.get(spec.signal_source)
            results = source.result.results if source and source.result else {}
            signal_ref = results.get("signal_ref")
            if not signal_ref:
                raise StepInputError(
                    "MISSING_INPUT",
                    f"Moduł {spec.signal_source} nie zwrócił results.signal_ref wymaganego przez {spec.name}",
                )
        request = ModuleRequest(
            signal_ref=signal_ref,
            sampling_frequency=signal.sampling_frequency,
            channel=analysis.channel,
            method=step.method,
            params=step.params or {},
            inputs={d.module: d.result.results for d in deps if d.result},
            output_prefix=f"results/{analysis.id}/{step.module.lower()}",
            metadata=RequestMetadata(
                signal_id=signal.id,
                analysis_id=analysis.id,
                step_id=step.id,
                request_id=analysis.request_id,
            ),
        )
        return request.model_dump(mode="json")


def _aware(dt):  # noqa: ANN001, ANN202 - SQLite zwraca daty bez strefy
    from datetime import UTC

    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
