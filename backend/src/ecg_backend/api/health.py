"""Sondy dla Azure Container Apps: /health (liveness), /ready (readiness), /version."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ecg_backend import API_VERSION, __version__
from ecg_backend.api.deps import ContainerDep
from ecg_backend.core.config import ExecutionMode, ModuleDispatch

router = APIRouter(tags=["health"])


@router.get("/health", summary="Czy proces żyje")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/ready",
    summary="Czy baza, magazyn plików i broker odpowiadają",
    responses={503: {"description": "Któraś z zależności nie odpowiada"}},
)
def ready(container: ContainerDep) -> JSONResponse:
    checks: dict[str, str] = {}

    def run(name: str, fn) -> None:  # noqa: ANN001
        try:
            fn()
            checks[name] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks[name] = f"error: {type(exc).__name__}"

    def db() -> None:
        with container.engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    run("database", db)
    run("storage", container.storage.check)
    if container.blob is not None:
        run("blob", container.blob.check)
    s = container.settings
    if container.celery_app is not None and (
        s.execution_mode == ExecutionMode.CELERY or s.module_dispatch == ModuleDispatch.CELERY
    ):
        def broker() -> None:
            with container.celery_app.connection_for_write() as conn:
                conn.ensure_connection(max_retries=1, timeout=2)

        run("broker", broker)
    ok = all(v == "ok" for v in checks.values())
    return JSONResponse({"status": "ok" if ok else "unavailable", "checks": checks}, 200 if ok else 503)


@router.get("/version", summary="Wersja backendu")
def version(container: ContainerDep) -> dict[str, object]:
    return {
        "service": "ecg-backend",
        "version": __version__,
        "api_version": API_VERSION,
        "git_sha": container.settings.git_sha,
        "environment": container.settings.app_env,
        "modules": [m.name for m in container.registry.all()],
    }
