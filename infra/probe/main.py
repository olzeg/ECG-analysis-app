"""ecg-probe — próbna usługa Cloud (CL-3-1).

Cel: sprawdzić całą ścieżkę chmurową (ACR -> Container Apps -> logi/metryki w Azure Monitor)
zanim powstanie właściwa aplikacja. Udostępnia minimalny kontrakt modułu:
GET /health, GET /version, POST /analyze, a dodatkowo GET /fail do testu alertów.
"""
import logging
import os
import time
import uuid

# Application Insights włączamy tylko, gdy jest connection string (w Azure ustawia go Bicep).
# Musi być wywołane PRZED importem FastAPI, żeby żądania HTTP były automatycznie śledzone.
if os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING"):
    from azure.monitor.opentelemetry import configure_azure_monitor

    configure_azure_monitor(logger_name="ecg")

from fastapi import FastAPI  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("ecg")

VERSION = os.getenv("APP_VERSION", "0.1.0")
MODULE = "PROBE"

app = FastAPI(title="ecg-probe", version=VERSION)


class AnalyzeRequest(BaseModel):
    signal: list[float] = Field(min_length=1)
    sampling_frequency: float = Field(gt=0)
    metadata: dict = Field(default_factory=dict)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/version")
def version() -> dict:
    return {"module": MODULE, "version": VERSION, "environment": os.getenv("APP_ENV", "local")}


@app.post("/analyze")
def analyze(req: AnalyzeRequest) -> dict:
    analysis_id = str(uuid.uuid4())
    started = time.perf_counter()
    # "extra" trafia do customDimensions w Application Insights -> można filtrować po analysis_id
    log.info("analysis started", extra={"analysis_id": analysis_id, "ecg_module": MODULE, "samples": len(req.signal)})

    mean = sum(req.signal) / len(req.signal)

    duration_ms = round((time.perf_counter() - started) * 1000, 3)
    log.info(
        "analysis finished",
        extra={"analysis_id": analysis_id, "ecg_module": MODULE, "duration_ms": duration_ms},
    )
    return {
        "status": "success",
        "module": MODULE,
        "version": VERSION,
        "analysis_id": analysis_id,
        "results": {"mean": mean, "samples": len(req.signal), "sampling_frequency": req.sampling_frequency},
        "errors": [],
        "warnings": [],
    }


@app.get("/fail")
def fail() -> dict:
    """Celowy błąd 500 — do demonstracji wyjątku w App Insights i alertu."""
    log.error("simulated failure requested", extra={"ecg_module": MODULE})
    raise RuntimeError("Simulated failure for monitoring demo")
