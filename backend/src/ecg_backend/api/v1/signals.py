"""Endpointy sygnałów EKG."""

from __future__ import annotations

from typing import Annotated

import numpy as np
from fastapi import APIRouter, File, Form, Query, UploadFile, status
from sqlalchemy import func, select

from ecg_backend.api.deps import ContainerDep, SessionDep
from ecg_backend.core.errors import NotFoundError, ValidationFailed
from ecg_backend.db.models import Signal
from ecg_backend.schemas.signals import Annotations, SignalData, SignalList, SignalOut
from ecg_backend.services.downsample import minmax_downsample
from ecg_backend.services.signal_reader import parse_upload
from ecg_backend.services.signal_service import load_annotations, slice_window, store_signal

router = APIRouter(prefix="/signals", tags=["signals"])

ERRORS = {
    404: {"description": "Nie znaleziono sygnału"},
    413: {"description": "Plik za duży"},
    415: {"description": "Nieobsługiwany format"},
    422: {"description": "Błąd walidacji sygnału"},
}


def to_out(signal: Signal) -> SignalOut:
    return SignalOut.model_validate(
        {**{c: getattr(signal, c) for c in SignalOut.model_fields if hasattr(signal, c)},
         "has_annotations": signal.annotations_ref is not None}
    )


def get_signal_or_404(session: SessionDep, signal_id: str) -> Signal:
    signal = session.get(Signal, signal_id)
    if signal is None:
        raise NotFoundError("SIGNAL_NOT_FOUND", f"Nie ma sygnału {signal_id}")
    return signal


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=SignalOut,
    summary="Wgraj sygnał EKG",
    description=(
        "Przyjmuje plik CSV (wymagane `sampling_frequency` albo komentarz `# fs=360`) "
        "albo rekord WFDB/MIT-BIH: `.hea` + `.dat`, opcjonalnie `.atr` z anotacjami."
    ),
    responses=ERRORS,
)
def upload_signal(
    container: ContainerDep,
    session: SessionDep,
    files: Annotated[list[UploadFile], File(description="Plik CSV albo pliki rekordu WFDB")],
    sampling_frequency: Annotated[float | None, Form(gt=0)] = None,
    source: Annotated[str | None, Form(max_length=100, examples=["MIT-BIH"])] = None,
    name: Annotated[str | None, Form(max_length=255)] = None,
) -> SignalOut:
    limit = container.settings.max_upload_bytes
    contents: dict[str, bytes] = {}
    total = 0
    for f in files:
        data = f.file.read(limit + 1)  # endpoint synchroniczny -> threadpool, nie blokuje pętli
        total += len(data)
        if total > limit:
            raise ValidationFailed(
                "FILE_TOO_LARGE", f"Pliki przekraczają limit {container.settings.max_upload_mb} MB", status_code=413
            )
        fname = (f.filename or "upload").replace("\\", "/").split("/")[-1]
        if fname in contents:
            raise ValidationFailed("DUPLICATE_FILE", f"Plik {fname} przesłano dwa razy")
        contents[fname] = data
    parsed = parse_upload(contents, container.settings, sampling_frequency)
    signal = store_signal(session, container.storage, container.blob, parsed, contents, source, name)
    return to_out(signal)


@router.get("", response_model=SignalList, summary="Lista sygnałów")
def list_signals(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SignalList:
    total = session.scalar(select(func.count()).select_from(Signal)) or 0
    rows = session.scalars(select(Signal).order_by(Signal.created_at.desc()).limit(limit).offset(offset)).all()
    return SignalList(items=[to_out(s) for s in rows], total=total, limit=limit, offset=offset)


@router.get("/{signal_id}", response_model=SignalOut, summary="Metadane sygnału", responses={404: ERRORS[404]})
def get_signal(session: SessionDep, signal_id: str) -> SignalOut:
    return to_out(get_signal_or_404(session, signal_id))


def window_response(
    signal_id: str,
    array: np.ndarray,
    channel: int,
    fs: float,
    start_s: float,
    end_s: float | None,
    max_points: int,
) -> SignalData:
    column = array if array.ndim == 1 else array[:, channel]
    a, b = slice_window(column, fs, start_s, end_s)
    idx, values = minmax_downsample(np.asarray(column[a:b]), max_points)
    return SignalData(
        signal_id=signal_id,
        channel=channel,
        sampling_frequency=fs,
        start_s=a / fs,
        end_s=b / fs,
        downsampled=(b - a) > max_points,
        n_points=int(idx.size),
        t=((idx + a) / fs).round(6).tolist(),
        values=np.asarray(values, dtype=np.float64).round(6).tolist(),
    )


@router.get(
    "/{signal_id}/data",
    response_model=SignalData,
    summary="Fragment sygnału do wykresu",
    description="Zwraca fragment [start_s, end_s) jednego kanału; dłuższe fragmenty są przerzedzane metodą min-max.",
    responses={404: ERRORS[404], 422: ERRORS[422]},
)
def get_signal_data(
    container: ContainerDep,
    session: SessionDep,
    signal_id: str,
    channel: Annotated[int, Query(ge=0)] = 0,
    start_s: Annotated[float, Query(ge=0)] = 0.0,
    end_s: Annotated[float | None, Query(gt=0)] = None,
    max_points: Annotated[int, Query(ge=10, le=100_000)] = 5000,
) -> SignalData:
    signal = get_signal_or_404(session, signal_id)
    if channel >= signal.n_channels:
        raise ValidationFailed("INVALID_CHANNEL", f"Sygnał ma {signal.n_channels} kanał(y/ów)")
    array = container.storage.load_array(signal.data_ref, mmap=True)
    return window_response(signal.id, array, channel, signal.sampling_frequency, start_s, end_s, max_points)


@router.get(
    "/{signal_id}/annotations",
    response_model=Annotations,
    summary="Anotacje referencyjne (np. .atr z MIT-BIH)",
    responses={404: {"description": "Brak sygnału albo anotacji"}},
)
def get_annotations(
    container: ContainerDep,
    session: SessionDep,
    signal_id: str,
    start_s: Annotated[float, Query(ge=0)] = 0.0,
    end_s: Annotated[float | None, Query(gt=0)] = None,
) -> Annotations:
    signal = get_signal_or_404(session, signal_id)
    ann = load_annotations(container.storage, signal)
    if ann is None:
        raise NotFoundError("ANNOTATIONS_NOT_FOUND", "Ten sygnał nie ma anotacji")
    fs = signal.sampling_frequency
    lo = start_s * fs
    hi = float("inf") if end_s is None else end_s * fs
    pairs = [(s, sym) for s, sym in zip(ann["sample"], ann["symbol"], strict=True) if lo <= s < hi]
    return Annotations(
        signal_id=signal.id,
        sampling_frequency=fs,
        count=len(pairs),
        sample=[p[0] for p in pairs],
        time_s=[round(p[0] / fs, 6) for p in pairs],
        symbol=[p[1] for p in pairs],
    )
