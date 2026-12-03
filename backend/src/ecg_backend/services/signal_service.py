"""Zapis wgranego sygnału: oryginał + tablica .npy + metadane w bazie."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session

from ecg_backend.db.models import Signal, new_id
from ecg_backend.services.signal_reader import ParsedSignal
from ecg_backend.services.storage import BlobArchive, LocalStorage

logger = logging.getLogger(__name__)


def store_signal(
    session: Session,
    storage: LocalStorage,
    blob: BlobArchive | None,
    parsed: ParsedSignal,
    files: dict[str, bytes],
    source: str | None,
    name: str | None,
) -> Signal:
    signal_id = new_id()
    prefix = f"signals/{signal_id}"
    digest = hashlib.sha256()
    for fname in sorted(files):
        digest.update(fname.encode())
        digest.update(files[fname])

    original_refs = []
    for fname, content in files.items():
        ref = f"{prefix}/original/{Path(fname).name}"
        storage.save_bytes(ref, content)
        original_refs.append(ref)
        if blob is not None:
            blob.upload(ref, content)

    data_ref = storage.save_array(f"{prefix}/signal.npy", parsed.data)
    annotations_ref = None
    if parsed.annotations:
        annotations_ref = storage.save_bytes(
            f"{prefix}/annotations.json", json.dumps(parsed.annotations).encode()
        )

    signal = Signal(
        id=signal_id,
        name=name or parsed.name,
        source=source,
        file_format=parsed.file_format,
        original_filename=", ".join(sorted(Path(f).name for f in files)),
        sampling_frequency=parsed.sampling_frequency,
        n_samples=parsed.n_samples,
        n_channels=parsed.n_channels,
        channel_names=parsed.channel_names,
        units=parsed.units,
        duration_s=parsed.duration_s,
        data_ref=data_ref,
        original_ref=f"{prefix}/original",
        annotations_ref=annotations_ref,
        n_annotations=len(parsed.annotations["sample"]) if parsed.annotations else 0,
        sha256=digest.hexdigest(),
        extra=parsed.extra,
    )
    session.add(signal)
    session.commit()
    logger.info(
        "signal_stored",
        extra={
            "signal_id": signal.id,
            "format": signal.file_format,
            "n_samples": signal.n_samples,
            "n_channels": signal.n_channels,
            "fs": signal.sampling_frequency,
        },
    )
    return signal


def load_annotations(storage: LocalStorage, signal: Signal) -> dict | None:
    if not signal.annotations_ref:
        return None
    return json.loads(storage.read_bytes(signal.annotations_ref))


def slice_window(
    array: np.ndarray, fs: float, start_s: float, end_s: float | None
) -> tuple[int, int]:
    n = int(array.shape[0])
    a = max(0, min(n, int(round(start_s * fs))))
    b = n if end_s is None else max(a, min(n, int(round(end_s * fs))))
    return a, b
