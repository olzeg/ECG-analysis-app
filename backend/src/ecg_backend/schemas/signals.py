"""Schematy API dla sygnałów."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class SignalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    source: str | None
    file_format: str
    original_filename: str
    sampling_frequency: float
    n_samples: int
    n_channels: int
    channel_names: list[str]
    units: list[str]
    duration_s: float
    has_annotations: bool
    n_annotations: int
    extra: dict[str, Any]
    created_at: datetime


class SignalList(BaseModel):
    items: list[SignalOut]
    total: int
    limit: int
    offset: int


class SignalData(BaseModel):
    signal_id: str
    channel: int
    sampling_frequency: float
    start_s: float
    end_s: float
    downsampled: bool
    n_points: int
    t: list[float]
    values: list[float]


class Annotations(BaseModel):
    signal_id: str
    sampling_frequency: float
    count: int
    sample: list[int]
    time_s: list[float]
    symbol: list[str]
