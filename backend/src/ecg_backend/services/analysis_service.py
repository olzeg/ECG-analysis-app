"""Tworzenie analiz: rozwijanie zależności, idempotencja, hash zlecenia."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ecg_backend.core.errors import ConflictError, NotFoundError, ValidationFailed
from ecg_backend.db.models import Analysis, AnalysisStep, Signal
from ecg_backend.registry import ModuleRegistry
from ecg_backend.schemas.analyses import AnalysisCreate


def stable_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def plan_steps(registry: ModuleRegistry, body: AnalysisCreate) -> list[dict[str, Any]]:
    selected = {m.name: m for m in body.modules}
    if len(selected) != len(body.modules):
        raise ValidationFailed("DUPLICATE_MODULE", "Każdy moduł można wybrać tylko raz")
    steps = []
    for position, name in enumerate(registry.with_dependencies(list(selected))):
        spec = registry.get(name)
        choice = selected.get(name)
        method, params = spec.resolve_method(
            choice.method if choice else None, choice.params if choice else None
        )
        steps.append(
            {
                "position": position,
                "module": name,
                "method": method,
                "params": params,
                "depends_on": list(spec.depends_on),
                "requested": choice is not None,
            }
        )
    return steps


def create_analysis(
    session: Session,
    registry: ModuleRegistry,
    body: AnalysisCreate,
    idempotency_key: str | None,
    request_id: str | None,
) -> tuple[Analysis, bool]:
    """Zwraca (analiza, czy_utworzona). Dla powtórzonego Idempotency-Key zwraca istniejącą."""
    signal = session.get(Signal, body.signal_id)
    if signal is None:
        raise NotFoundError("SIGNAL_NOT_FOUND", f"Nie ma sygnału {body.signal_id}")
    if body.channel >= signal.n_channels:
        raise ValidationFailed(
            "INVALID_CHANNEL",
            f"Sygnał ma {signal.n_channels} kanał(y/ów)",
            details={"channel": body.channel, "n_channels": signal.n_channels},
        )
    steps = plan_steps(registry, body)
    request_hash = stable_hash({"signal_id": signal.id, "channel": body.channel, "steps": steps})

    if idempotency_key:
        existing = session.scalar(select(Analysis).where(Analysis.idempotency_key == idempotency_key))
        if existing is not None:
            if existing.request_hash != request_hash:
                raise ConflictError(
                    "IDEMPOTENCY_KEY_REUSED",
                    "Ten Idempotency-Key był użyty dla innego zlecenia",
                    details={"analysis_id": existing.id},
                )
            return existing, False

    analysis = Analysis(
        signal_id=signal.id,
        channel=body.channel,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        request_id=request_id,
        steps=[AnalysisStep(**s) for s in steps],
    )
    session.add(analysis)
    try:
        session.commit()
    except IntegrityError:
        # wyścig dwóch żądań z tym samym kluczem
        session.rollback()
        existing = session.scalar(select(Analysis).where(Analysis.idempotency_key == idempotency_key))
        if existing is None or existing.request_hash != request_hash:
            raise ConflictError("IDEMPOTENCY_KEY_REUSED", "Konflikt Idempotency-Key") from None
        return existing, False
    return analysis, True
