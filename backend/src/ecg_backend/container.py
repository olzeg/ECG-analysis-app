"""Składanie zależności aplikacji (jedno miejsce, łatwe podmiany w testach)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from ecg_backend.core.config import ExecutionMode, ModuleDispatch, Settings
from ecg_backend.db.session import make_engine, make_session_factory
from ecg_backend.registry import ModuleRegistry, get_registry
from ecg_backend.services.dispatcher import CeleryDispatcher, Dispatcher, LocalDispatcher
from ecg_backend.services.orchestrator import Orchestrator
from ecg_backend.services.storage import BlobArchive, LocalStorage, make_blob_archive
from ecg_backend.services.task_queue import CeleryTaskQueue, InlineTaskQueue, TaskQueue


@dataclass
class Container:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    storage: LocalStorage
    registry: ModuleRegistry
    dispatcher: Dispatcher
    orchestrator: Orchestrator
    task_queue: TaskQueue
    blob: BlobArchive | None = None
    celery_app: Any = None
    extra: dict[str, Any] = field(default_factory=dict)


def build_container(
    settings: Settings,
    *,
    dispatcher: Dispatcher | None = None,
    task_queue: TaskQueue | None = None,
    registry: ModuleRegistry | None = None,
) -> Container:
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    storage = LocalStorage(settings.data_dir)
    registry = registry or get_registry()

    celery_app = None
    needs_celery = (
        (dispatcher is None and settings.module_dispatch == ModuleDispatch.CELERY)
        or (task_queue is None and settings.execution_mode == ExecutionMode.CELERY)
    )
    if needs_celery:
        from ecg_backend.celery_app import make_celery

        celery_app = make_celery(settings)

    if dispatcher is None:
        if settings.module_dispatch == ModuleDispatch.MOCK:
            from ecg_backend.mock_modules.algorithms import local_handlers

            dispatcher = LocalDispatcher(local_handlers(str(storage.root)))
        else:
            dispatcher = CeleryDispatcher(
                celery_app,
                max_attempts=settings.module_max_attempts,
                base_delay_s=settings.module_retry_base_s,
            )

    orchestrator = Orchestrator(
        session_factory,
        registry,
        dispatcher,
        storage,
        max_runs=settings.analysis_max_runs,
        reuse_results=settings.reuse_results,
    )
    if task_queue is None:
        if settings.execution_mode == ExecutionMode.INLINE:
            task_queue = InlineTaskQueue(orchestrator.run)
        else:
            task_queue = CeleryTaskQueue(celery_app, settings.backend_queue)

    return Container(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        storage=storage,
        registry=registry,
        dispatcher=dispatcher,
        orchestrator=orchestrator,
        task_queue=task_queue,
        blob=make_blob_archive(settings),
        celery_app=celery_app,
    )
