"""Schematy API dla analiz."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ModuleSelection(BaseModel):
    name: str = Field(examples=["R_PEAKS"])
    method: str | None = Field(default=None, examples=["pan_tompkins"])
    params: dict[str, Any] = Field(default_factory=dict)


class AnalysisCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "signal_id": "3f0c6b0e-8a59-4f43-9d63-0d6f3f1c2a11",
                "channel": 0,
                "modules": [
                    {
                        "name": "ECG_PREPROCESSING",
                        "method": "butterworth_bandpass",
                        "params": {"low_hz": 0.5, "high_hz": 40},
                    },
                    {"name": "R_PEAKS", "method": "pan_tompkins"},
                    {"name": "HRV1", "method": "lomb_scargle"},
                ],
            }
        }
    )

    signal_id: str
    channel: int = Field(default=0, ge=0)
    modules: list[ModuleSelection] = Field(min_length=1)


class StepError(BaseModel):
    code: str
    message: str = ""
    details: dict[str, Any] = Field(default_factory=dict)


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    module: str
    method: str | None
    params: dict[str, Any]
    depends_on: list[str]
    requested: bool
    status: str
    attempts: int
    module_version: str | None
    reused: bool = False
    error: StepError | None
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None


class AnalysisOut(BaseModel):
    id: str
    signal_id: str
    channel: int
    status: str
    error: StepError | None = None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    steps: list[StepOut]
    links: dict[str, str] = Field(default_factory=dict)


class AnalysisSummary(BaseModel):
    id: str
    signal_id: str
    channel: int
    status: str
    modules: list[str]
    created_at: datetime
    finished_at: datetime | None


class AnalysisList(BaseModel):
    items: list[AnalysisSummary]
    total: int
    limit: int
    offset: int


class StepResult(BaseModel):
    module: str
    method: str | None
    params: dict[str, Any]
    status: str
    module_version: str | None
    reused: bool
    results: dict[str, Any] | None
    error: StepError | None


class AnalysisResults(BaseModel):
    analysis_id: str
    signal_id: str
    channel: int
    status: str
    results: dict[str, StepResult]
