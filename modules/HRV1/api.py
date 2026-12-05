"""Samodzielne API HTTP modułu HRV1 (minimalny kontrakt z instrukcji projektu).

    uv run uvicorn modules.HRV1.api:app --port 8001

* ``GET  /health``  - stan usługi
* ``GET  /version`` - nazwa, wersja modułu i kontraktu, dostępne metody
* ``POST /analyze`` - ten sam JSON co zadanie Celery ``hrv1.analyze``
  (``ModuleRequest``), odpowiedź ``ModuleResponse``.

W docker-compose moduł działa jako worker Celery; API służy do niezależnego
wdrożenia (np. Azure Container Apps), testów i demonstracji.
"""

from __future__ import annotations

from typing import Any

from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse

from modules.HRV1.src.config import DEFAULT_METHOD, DEFAULT_PARAMS, METHODS, MODULE_NAME, MODULE_VERSION
from modules.HRV1.src.handler import handle
from shared.contracts.module_contract import CONTRACT_VERSION

# Wbudowana telemetria FastAPI wyłączona: w wersjach z uv.lock (fastapi 0.165 +
# opentelemetry-api 1.46) jej middleware rzuca TypeError przy każdym żądaniu.
# Monitoring zapewnia platforma (Azure Monitor / logi kontenera).
app = FastAPI(title="HRV1 - analiza HRV", version=MODULE_VERSION,
              telemetry={"tracing": False, "metrics": False, "logs": False})

EXAMPLE = {
    "sampling_frequency": 360.0,
    "method": "lomb_scargle",
    "params": {},
    "inputs": {"R_PEAKS": {"r_peaks": [77, 370, 662, 946, 1231, 1515, 1809, 2044, 2402, 2706, 2998, 3282]}},
    "metadata": {"signal_id": "demo"},
}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "module": MODULE_NAME}


@app.get("/version")
def version() -> dict[str, Any]:
    return {"module": MODULE_NAME, "version": MODULE_VERSION, "contract_version": CONTRACT_VERSION,
            "methods": list(METHODS), "default_method": DEFAULT_METHOD, "default_params": DEFAULT_PARAMS}


@app.post("/analyze")
def analyze(request: dict[str, Any] = Body(..., examples=[EXAMPLE])) -> JSONResponse:
    response = handle(request)
    if response["status"] == "ok":
        return JSONResponse(response, status_code=200)
    code = response["errors"][0]["code"] if response["errors"] else ""
    return JSONResponse(response, status_code=500 if code == "INTERNAL_ERROR" else 422)
