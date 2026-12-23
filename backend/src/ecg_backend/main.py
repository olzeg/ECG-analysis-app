"""Aplikacja FastAPI.

uvicorn ecg_backend.main:app --host 0.0.0.0 --port 8000
Swagger: /docs, ReDoc: /redoc, OpenAPI: /openapi.json
"""

from __future__ import annotations

import logging
import time
import uuid
from functools import cache

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from ecg_backend import __version__
from ecg_backend.api import health
from ecg_backend.api.v1 import router as v1_router
from ecg_backend.container import Container, build_container
from ecg_backend.core.config import Settings, get_settings
from ecg_backend.core.context import REQUEST_ID_HEADER, request_id_var
from ecg_backend.core.errors import register_error_handlers
from ecg_backend.core.logging import configure_logging

logger = logging.getLogger("ecg_backend.access")

DESCRIPTION = """
Backend chmurowej platformy analizy sygnałów EKG.

**Przepływ:** `POST /api/v1/signals` (upload) → `POST /api/v1/analyses` (202 + id) →
`GET /api/v1/analyses/{id}` (status, polling) → `GET /api/v1/analyses/{id}/results`.

Wszystkie błędy mają format `{"error": {"code", "message", "details", "request_id"}}`.
Nagłówek `X-Request-ID` jest przyjmowany albo generowany i zwracany w odpowiedzi.
"""


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or (container.settings if container else get_settings())
    configure_logging(settings.log_level, settings.log_json)
    container = container or build_container(settings)

    app = FastAPI(
        title="ECG Analysis API",
        version=__version__,
        description=DESCRIPTION,
        # Request logging is handled by request_context below.
        telemetry={"logs": False},
        openapi_tags=[
            {"name": "signals", "description": "Wgrywanie i odczyt sygnałów EKG"},
            {"name": "analyses", "description": "Zlecanie analiz, statusy i wyniki"},
            {"name": "modules", "description": "Dostępne moduły analityczne"},
            {"name": "health", "description": "Sondy i wersja"},
        ],
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER, "Location", "Idempotent-Replayed"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # noqa: ANN001, ANN202
        rid = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        rid = rid[:64]
        request.state.request_id = rid
        token = request_id_var.set(rid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers[REQUEST_ID_HEADER] = rid
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        if request.url.path not in ("/health", "/ready"):
            logger.info(
                "request",
                extra={
                    "request_id": rid,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
        return response

    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(v1_router)
    return app


@cache
def _default_app() -> FastAPI:
    return create_app()


def __getattr__(name: str) -> FastAPI:
    if name == "app":
        return _default_app()
    raise AttributeError(name)
