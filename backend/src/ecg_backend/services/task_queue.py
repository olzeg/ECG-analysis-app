"""Kolejkowanie analiz do wykonania.

* ``CeleryTaskQueue`` - zadanie ``backend.run_analysis`` na kolejce backendu
  (Redis), wykonywane przez osobny worker orkiestratora.
* ``InlineTaskQueue`` - wykonanie w wątku procesu API (development bez Redis).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Protocol

logger = logging.getLogger(__name__)

RUN_ANALYSIS_TASK = "backend.run_analysis"


class TaskQueue(Protocol):
    def enqueue(self, analysis_id: str, request_id: str | None) -> None: ...


class CeleryTaskQueue:
    def __init__(self, celery_app: Any, queue: str) -> None:
        self.celery_app = celery_app
        self.queue = queue

    def enqueue(self, analysis_id: str, request_id: str | None) -> None:
        self.celery_app.send_task(
            RUN_ANALYSIS_TASK,
            args=[analysis_id],
            kwargs={"request_id": request_id},
            queue=self.queue,
            task_id=f"analysis-{analysis_id}",
        )
        logger.info("analysis_enqueued", extra={"analysis_id": analysis_id, "queue": self.queue})


class InlineTaskQueue:
    def __init__(self, run: Callable[[str], Any], synchronous: bool = False, workers: int = 2) -> None:
        self.run = run
        self.synchronous = synchronous
        self._pool = None if synchronous else ThreadPoolExecutor(max_workers=workers, thread_name_prefix="analysis")

    def enqueue(self, analysis_id: str, request_id: str | None) -> None:
        if self._pool is None:
            self._safe_run(analysis_id)
        else:
            self._pool.submit(self._safe_run, analysis_id)

    def _safe_run(self, analysis_id: str) -> None:
        # błąd analizy to nie błąd kolejki - zostaje w statusie analizy i w logach
        try:
            self.run(analysis_id)
        except Exception:
            logger.exception("inline_analysis_failed", extra={"analysis_id": analysis_id})
