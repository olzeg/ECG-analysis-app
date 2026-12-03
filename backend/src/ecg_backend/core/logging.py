"""Logi w formacie JSON z request_id i analysis_id.

Do logów nie trafiają sygnały ani sekrety - tylko identyfikatory i rozmiary.
W Azure Container Apps stdout trafia do Log Analytics / Application Insights.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from ecg_backend.core.context import analysis_id_var, request_id_var

_STD_ATTRS = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if rid := request_id_var.get():
            payload["request_id"] = rid
        if aid := analysis_id_var.get():
            payload["analysis_id"] = aid
        for key, value in record.__dict__.items():
            if key not in _STD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(level: str = "INFO", json_format: bool = True) -> None:
    # sys.__stdout__: Celery podmienia sys.stdout w workerach na proxy do loggera,
    # przez co logi pisane do sys.stdout by znikały
    handler = logging.StreamHandler(sys.__stdout__ or sys.stdout)
    if json_format:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    for noisy in ("uvicorn.access", "multipart", "python_multipart"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
