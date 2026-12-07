"""Samodzielne API HTTP modułu R_PEAKS.

    uv run uvicorn modules.R_PEAKS.api:app --port 8002

* ``GET  /health``  - stan usługi
* ``GET  /version`` - nazwa, wersja, metody i parametry domyślne
* ``POST /analyze`` - ten sam JSON co zadanie Celery ``r_peaks.analyze``;
  dodatkowo można podać sygnał wprost w polu ``signal`` (lista liczb).
"""

from __future__ import annotations

from typing import Any

from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse

from modules.R_PEAKS.src.config import DEFAULT_METHOD, IMPLEMENTED_METHODS, METHODS, MODULE_NAME, MODULE_VERSION
from modules.R_PEAKS.src.handler import handle
from shared.contracts.module_contract import CONTRACT_VERSION

# Telemetria FastAPI wyłączona - tak samo jak w HRV1 (błąd w wersjach z uv.lock).
app = FastAPI(title="R_PEAKS - detekcja załamków R", version=MODULE_VERSION,
              telemetry={"tracing": False, "metrics": False, "logs": False})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "module": MODULE_NAME}


@app.get("/version")
def version() -> dict[str, Any]:
    return {"module": MODULE_NAME, "version": MODULE_VERSION, "contract_version": CONTRACT_VERSION,
            "methods": list(METHODS), "implemented_methods": list(IMPLEMENTED_METHODS),
            "default_method": DEFAULT_METHOD, "default_params": METHODS}


@app.post("/analyze")
def analyze(request: dict[str, Any] = Body(...)) -> JSONResponse:
    response = handle(request)
    if response["status"] == "ok":
        return JSONResponse(response, status_code=200)
    code = response["errors"][0]["code"] if response["errors"] else ""
    return JSONResponse(response, status_code=500 if code == "INTERNAL_ERROR" else 422)
