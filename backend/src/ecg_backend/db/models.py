"""Model danych backendu (SQLAlchemy 2).

signals          - metadane wgranego sygnału (sam sygnał w pliku / Blob)
analyses         - zlecenie analizy jednego kanału sygnału
analysis_steps   - jeden krok = jeden moduł w analizie (status, próby, czas, błąd)
module_results   - wynik kroku + wersja modułu + hash wejścia (ponowne użycie)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text, desc, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class AnalysisStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class StepStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


FINAL_ANALYSIS_STATUSES = {AnalysisStatus.DONE, AnalysisStatus.PARTIAL, AnalysisStatus.FAILED}
FINAL_STEP_STATUSES = {StepStatus.DONE, StepStatus.FAILED, StepStatus.SKIPPED}


class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str | None] = mapped_column(String(100))
    file_format: Mapped[str] = mapped_column(String(16))
    original_filename: Mapped[str] = mapped_column(String(255))
    sampling_frequency: Mapped[float] = mapped_column(Float)
    n_samples: Mapped[int] = mapped_column(Integer)
    n_channels: Mapped[int] = mapped_column(Integer)
    channel_names: Mapped[list[str]] = mapped_column(JSONType, default=list)
    units: Mapped[list[str]] = mapped_column(JSONType, default=list)
    duration_s: Mapped[float] = mapped_column(Float)
    data_ref: Mapped[str] = mapped_column(String(512))
    original_ref: Mapped[str] = mapped_column(String(512))
    annotations_ref: Mapped[str | None] = mapped_column(String(512))
    n_annotations: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    extra: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    analyses: Mapped[list[Analysis]] = relationship(back_populates="signal")


class Analysis(Base):
    __tablename__ = "analyses"
    __table_args__ = (
        Index("ix_analyses_signal_created", "signal_id", desc("created_at")),
        Index(
            "ix_analyses_active",
            "created_at",
            postgresql_where=text("status IN ('PENDING', 'RUNNING')"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    signal_id: Mapped[str] = mapped_column(ForeignKey("signals.id", ondelete="CASCADE"), index=True)
    channel: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default=AnalysisStatus.PENDING, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(64))
    runs: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    signal: Mapped[Signal] = relationship(back_populates="analyses")
    steps: Mapped[list[AnalysisStep]] = relationship(
        back_populates="analysis",
        order_by="AnalysisStep.position",
        cascade="all, delete-orphan",
    )


class AnalysisStep(Base):
    __tablename__ = "analysis_steps"
    __table_args__ = (Index("ix_steps_analysis_position", "analysis_id", "position"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    module: Mapped[str] = mapped_column(String(64))
    method: Mapped[str | None] = mapped_column(String(64))
    params: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    depends_on: Mapped[list[str]] = mapped_column(JSONType, default=list)
    requested: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(16), default=StepStatus.PENDING)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    module_version: Mapped[str | None] = mapped_column(String(64))
    input_hash: Mapped[str | None] = mapped_column(String(64))
    reused_from_step_id: Mapped[str | None] = mapped_column(String(36))
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    analysis: Mapped[Analysis] = relationship(back_populates="steps")
    result: Mapped[ModuleResult | None] = relationship(
        back_populates="step", cascade="all, delete-orphan", uselist=False
    )


class ModuleResult(Base):
    __tablename__ = "module_results"
    __table_args__ = (Index("ix_results_cache", "module", "module_version", "input_hash"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    step_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_steps.id", ondelete="CASCADE"), unique=True
    )
    module: Mapped[str] = mapped_column(String(64))
    module_version: Mapped[str] = mapped_column(String(64))
    input_hash: Mapped[str] = mapped_column(String(64), index=True)
    results: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    step: Mapped[AnalysisStep] = relationship(back_populates="result")
