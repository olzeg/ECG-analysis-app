"""Worker orkiestratora analiz.

celery -A ecg_backend.worker worker -Q backend_queue --loglevel=info
"""

from __future__ import annotations

import logging

from celery.signals import worker_process_init

from ecg_backend.celery_app import celery_app
from ecg_backend.container import Container, build_container
from ecg_backend.core.config import ExecutionMode, get_settings
from ecg_backend.core.context import request_id_var
from ecg_backend.core.logging import configure_logging

app = celery_app
logger = logging.getLogger(__name__)
_container: Container | None = None


def get_container() -> Container:
    global _container
    if _container is None:
        settings = get_settings().model_copy(update={"execution_mode": ExecutionMode.CELERY})
        _container = build_container(settings)
    return _container


@worker_process_init.connect
def _init_worker(**_: object) -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    global _container
    _container = None  # nowe połączenia DB po forku


@celery_app.task(name="backend.run_analysis", bind=True, acks_late=True, reject_on_worker_lost=True)
def run_analysis(self, analysis_id: str, request_id: str | None = None) -> str | None:  # noqa: ANN001
    token = request_id_var.set(request_id)
    try:
        logger.info("run_analysis_received", extra={"analysis_id": analysis_id, "delivery": self.request.retries})
        return get_container().orchestrator.run(analysis_id)
    finally:
        request_id_var.reset(token)
