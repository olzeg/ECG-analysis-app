from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ecg_backend.container import Container, build_container
from ecg_backend.core.config import ExecutionMode, ModuleDispatch, Settings
from ecg_backend.db.models import Base
from ecg_backend.main import create_app
from ecg_backend.mock_modules.algorithms import local_handlers
from ecg_backend.registry import ModuleSpec
from ecg_backend.services.dispatcher import DispatchError, LocalDispatcher
from ecg_backend.services.task_queue import InlineTaskQueue
from shared.contracts.module_contract import ModuleResponse

FS = 250.0


def synthetic_ecg(seconds: float = 20.0, fs: float = FS, hr_bpm: float = 72, seed: int = 0) -> np.ndarray:
    """Prosty syntetyczny EKG: wąskie piki R + linia bazowa + szum."""
    rng = np.random.default_rng(seed)
    n = int(seconds * fs)
    t = np.arange(n) / fs
    x = 0.15 * np.sin(2 * np.pi * 0.3 * t) + 0.02 * rng.standard_normal(n)
    rr = 60.0 / hr_bpm
    beat = 0.4
    while beat < seconds:
        x += 1.2 * np.exp(-((t - beat) ** 2) / (2 * 0.012**2))
        x += 0.25 * np.exp(-((t - beat - 0.25) ** 2) / (2 * 0.04**2))
        beat += rr * (1 + 0.05 * rng.standard_normal())
    return x


def ecg_csv(seconds: float = 20.0, fs: float = FS, channels: int = 2, header: bool = True, fs_comment: bool = False) -> bytes:
    cols = [synthetic_ecg(seconds, fs, seed=i) for i in range(channels)]
    lines = []
    if fs_comment:
        lines.append(f"# fs={fs:g}")
    if header:
        lines.append(",".join(["time"] + [f"lead{i}" for i in range(channels)]))
    for i in range(len(cols[0])):
        lines.append(",".join([f"{i / fs:.4f}"] + [f"{c[i]:.5f}" for c in cols]))
    return ("\n".join(lines) + "\n").encode()


class FakeDispatcher:
    """Dispatcher z podmienialnym zachowaniem per moduł; zapisuje wywołania."""

    def __init__(self, data_dir: str, overrides: dict[str, Callable[[dict], Any]] | None = None) -> None:
        self.inner = LocalDispatcher(local_handlers(data_dir))
        self.overrides = overrides or {}
        self.calls: list[str] = []

    def call(self, spec: ModuleSpec, request: dict[str, Any]) -> tuple[ModuleResponse, int]:
        self.calls.append(spec.name)
        if spec.name in self.overrides:
            out = self.overrides[spec.name](request)
            if isinstance(out, DispatchError):
                raise out
            return ModuleResponse.model_validate(out), 1
        return self.inner.call(spec, request)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        database_url="sqlite://",
        data_dir=tmp_path / "data",
        execution_mode=ExecutionMode.INLINE,
        module_dispatch=ModuleDispatch.MOCK,
        log_json=True,
        log_level="DEBUG",  # wszystkie wywołania logów muszą działać
        min_signal_seconds=10,
    )


@pytest.fixture
def fake_dispatcher(settings) -> FakeDispatcher:
    return FakeDispatcher(str(settings.data_dir.resolve()))


@pytest.fixture
def container(settings, fake_dispatcher) -> Container:
    holder: dict[str, Container] = {}
    c = build_container(
        settings,
        dispatcher=fake_dispatcher,
        task_queue=InlineTaskQueue(lambda aid: holder["c"].orchestrator.run(aid), synchronous=True),
    )
    holder["c"] = c
    Base.metadata.create_all(c.engine)
    return c


@pytest.fixture
def client(container) -> TestClient:
    with TestClient(create_app(container=container)) as c:
        yield c


@pytest.fixture
def uploaded_signal(client) -> dict:
    resp = client.post(
        "/api/v1/signals",
        files=[("files", ("rec.csv", ecg_csv(), "text/csv"))],
        data={"sampling_frequency": str(FS), "source": "synthetic"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()
