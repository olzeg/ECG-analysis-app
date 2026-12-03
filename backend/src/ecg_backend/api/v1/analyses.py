"""Endpointy analiz."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status
from sqlalchemy import func, select

from ecg_backend.api.deps import ContainerDep, SessionDep
from ecg_backend.api.v1.signals import window_response
from ecg_backend.core.context import request_id_var
from ecg_backend.core.errors import ConflictError, NotFoundError, ServiceUnavailable, ValidationFailed
from ecg_backend.db.models import (
    FINAL_ANALYSIS_STATUSES,
    Analysis,
    AnalysisStatus,
    AnalysisStep,
    StepStatus,
    utcnow,
)
from ecg_backend.schemas.analyses import (
    AnalysisCreate,
    AnalysisList,
    AnalysisOut,
    AnalysisResults,
    AnalysisSummary,
    StepOut,
    StepResult,
)
from ecg_backend.schemas.signals import SignalData
from ecg_backend.services.analysis_service import create_analysis

router = APIRouter(prefix="/analyses", tags=["analyses"])

NOT_FOUND = {404: {"description": "Nie znaleziono analizy"}}


def step_out(step: AnalysisStep) -> StepOut:
    return StepOut.model_validate(
        {
            **{c: getattr(step, c) for c in StepOut.model_fields if hasattr(step, c)},
            "reused": step.reused_from_step_id is not None,
        }
    )


def analysis_out(a: Analysis) -> AnalysisOut:
    base = f"/api/v1/analyses/{a.id}"
    return AnalysisOut(
        id=a.id,
        signal_id=a.signal_id,
        channel=a.channel,
        status=a.status,
        error=a.error,
        created_at=a.created_at,
        started_at=a.started_at,
        finished_at=a.finished_at,
        steps=[step_out(s) for s in a.steps],
        links={"self": base, "results": f"{base}/results", "signal": f"/api/v1/signals/{a.signal_id}"},
    )


def get_analysis_or_404(session: SessionDep, analysis_id: str) -> Analysis:
    a = session.get(Analysis, analysis_id)
    if a is None:
        raise NotFoundError("ANALYSIS_NOT_FOUND", f"Nie ma analizy {analysis_id}")
    return a


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AnalysisOut,
    summary="Zleć analizę",
    description=(
        "Tworzy analizę i wrzuca ją do kolejki. Brakujące zależności są dodawane automatycznie "
        "(np. HRV1 => ECG_PREPROCESSING + R_PEAKS). Nagłówek `Idempotency-Key` sprawia, że "
        "powtórzone żądanie zwraca tę samą analizę zamiast tworzyć nową."
    ),
    responses={
        404: {"description": "Nie ma sygnału"},
        409: {"description": "Idempotency-Key użyty dla innego zlecenia"},
        422: {"description": "Nieznany moduł / metoda / kanał"},
        503: {"description": "Kolejka niedostępna"},
    },
)
def start_analysis(
    container: ContainerDep,
    session: SessionDep,
    body: AnalysisCreate,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
) -> AnalysisOut:
    analysis, created = create_analysis(
        session, container.registry, body, idempotency_key, request_id_var.get()
    )
    response.headers["Location"] = f"/api/v1/analyses/{analysis.id}"
    if not created:
        response.headers["Idempotent-Replayed"] = "true"
        return analysis_out(analysis)
    try:
        container.task_queue.enqueue(analysis.id, request_id_var.get())
    except Exception as exc:
        analysis.status = AnalysisStatus.FAILED
        analysis.error = {"code": "QUEUE_UNAVAILABLE", "message": "Nie udało się zakolejkować analizy"}
        analysis.finished_at = utcnow()
        for step in analysis.steps:
            step.status = StepStatus.SKIPPED
        session.commit()
        raise ServiceUnavailable(
            "QUEUE_UNAVAILABLE", "Kolejka zadań jest niedostępna", details={"analysis_id": analysis.id}
        ) from exc
    session.refresh(analysis)
    return analysis_out(analysis)


@router.get("", response_model=AnalysisList, summary="Historia analiz")
def list_analyses(
    session: SessionDep,
    signal_id: str | None = None,
    status_filter: Annotated[AnalysisStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AnalysisList:
    query = select(Analysis)
    if signal_id:
        query = query.where(Analysis.signal_id == signal_id)
    if status_filter:
        query = query.where(Analysis.status == status_filter)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(Analysis.created_at.desc()).limit(limit).offset(offset)).all()
    items = [
        AnalysisSummary(
            id=a.id,
            signal_id=a.signal_id,
            channel=a.channel,
            status=a.status,
            modules=[s.module for s in a.steps],
            created_at=a.created_at,
            finished_at=a.finished_at,
        )
        for a in rows
    ]
    return AnalysisList(items=items, total=total, limit=limit, offset=offset)


@router.get("/{analysis_id}", response_model=AnalysisOut, summary="Status analizy i kroków", responses=NOT_FOUND)
def get_analysis(session: SessionDep, analysis_id: str) -> AnalysisOut:
    return analysis_out(get_analysis_or_404(session, analysis_id))


@router.get(
    "/{analysis_id}/results",
    response_model=AnalysisResults,
    summary="Wyniki wszystkich kroków",
    responses={**NOT_FOUND, 409: {"description": "Analiza jeszcze trwa"}},
)
def get_results(session: SessionDep, analysis_id: str) -> AnalysisResults:
    a = get_analysis_or_404(session, analysis_id)
    if a.status not in FINAL_ANALYSIS_STATUSES:
        raise ConflictError(
            "ANALYSIS_NOT_FINISHED", "Analiza jeszcze trwa", details={"status": a.status}
        )
    return AnalysisResults(
        analysis_id=a.id,
        signal_id=a.signal_id,
        channel=a.channel,
        status=a.status,
        results={
            s.module: StepResult(
                module=s.module,
                method=s.method,
                params=s.params,
                status=s.status,
                module_version=s.module_version,
                reused=s.reused_from_step_id is not None,
                results=s.result.results if s.result else None,
                error=s.error,
            )
            for s in a.steps
        },
    )


@router.get(
    "/{analysis_id}/steps/{module}/signal",
    response_model=SignalData,
    summary="Fragment sygnału wynikowego kroku (np. po filtracji)",
    responses={**NOT_FOUND, 409: {"description": "Krok nie zakończył się"}},
)
def get_step_signal(
    container: ContainerDep,
    session: SessionDep,
    analysis_id: str,
    module: str,
    start_s: Annotated[float, Query(ge=0)] = 0.0,
    end_s: Annotated[float | None, Query(gt=0)] = None,
    max_points: Annotated[int, Query(ge=10, le=100_000)] = 5000,
) -> SignalData:
    a = get_analysis_or_404(session, analysis_id)
    step = next((s for s in a.steps if s.module == module), None)
    if step is None:
        raise NotFoundError("STEP_NOT_FOUND", f"Analiza nie zawiera modułu {module}")
    if step.status != StepStatus.DONE or step.result is None:
        raise ConflictError("STEP_NOT_DONE", "Krok nie zakończył się sukcesem", details={"status": step.status})
    ref = step.result.results.get("signal_ref")
    if not ref:
        raise ValidationFailed("NO_SIGNAL_OUTPUT", f"Moduł {module} nie zwraca sygnału")
    array = container.storage.load_array(ref, mmap=True)
    return window_response(a.signal_id, array, 0, a.signal.sampling_frequency, start_s, end_s, max_points)
