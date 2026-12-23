"""Kontrakt modułu analitycznego (wersja 1).

Każdy moduł jest workerem Celery nasłuchującym na własnej kolejce i rejestruje
JEDNO zadanie o nazwie z ``MODULE_TASK_NAMES``. Zadanie przyjmuje jeden argument
nazwany ``request`` (słownik zgodny z ``ModuleRequest``) i zwraca słownik zgodny
z ``ModuleResponse``.

Przykład po stronie modułu::

    @celery_app.task(name="r_peaks.analyze")
    def analyze(request: dict) -> dict:
        req = ModuleRequest.model_validate(request)
        signal = load_channel(req.signal_ref, req.channel)
        peaks = pan_tompkins(signal, req.sampling_frequency, **req.params)
        return ModuleResponse(
            status="ok", module="R_PEAKS", version="1.0.0",
            results={"r_peaks": peaks.tolist()},
        ).model_dump()

Sygnał NIE jest przesyłany w wiadomości - przesyłana jest referencja
(``signal_ref``) do pliku ``.npy`` na współdzielonym wolumenie (``DATA_DIR``).
Do odczytu/zapisu służy ``shared.data_io.signal_store``.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError

CONTRACT_VERSION = "1"


class ModuleName(StrEnum):
    ECG_PREPROCESSING = "ECG_PREPROCESSING"
    R_PEAKS = "R_PEAKS"
    HRV1 = "HRV1"


MODULE_TASK_NAMES: dict[str, str] = {
    ModuleName.ECG_PREPROCESSING: "ecg_preprocessing.analyze",
    ModuleName.R_PEAKS: "r_peaks.analyze",
    ModuleName.HRV1: "hrv1.analyze",
}

MODULE_QUEUES: dict[str, str] = {
    ModuleName.ECG_PREPROCESSING: "ecg_queue",
    ModuleName.R_PEAKS: "r_peaks_queue",
    ModuleName.HRV1: "hrv1_queue",
}


class RequestMetadata(BaseModel):
    """Informacje pomocnicze - moduł używa ich tylko do logów i nazw plików."""

    signal_id: str
    analysis_id: str | None = None
    step_id: str | None = None
    request_id: str | None = None
    contract_version: str = CONTRACT_VERSION


class ModuleRequest(BaseModel):
    """Wejście zadania ``<moduł>.analyze``."""

    model_config = ConfigDict(extra="ignore")

    signal_ref: str | None = Field(
        default=None,
        description=(
            "Ścieżka pliku .npy względem DATA_DIR. Dla ECG_PREPROCESSING to surowy sygnał "
            "(2D: próbki x kanały), dla R_PEAKS przefiltrowany sygnał (1D). Dla HRV1 brak."
        ),
    )
    sampling_frequency: float = Field(gt=0, description="Częstotliwość próbkowania [Hz]")
    channel: int = Field(default=0, ge=0, description="Kanał (odprowadzenie) do analizy")
    method: str | None = Field(default=None, description="Wybrana metoda, np. pan_tompkins")
    params: dict[str, Any] = Field(default_factory=dict, description="Parametry metody")
    inputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Wyniki modułów, od których zależy ten krok, np. {'R_PEAKS': {'r_peaks': [...]}}",
    )
    output_prefix: str | None = Field(
        default=None,
        description="Prefiks (względem DATA_DIR), pod którym moduł może zapisać duże wyniki",
    )
    metadata: RequestMetadata


class ModuleError(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ModuleResponse(BaseModel):
    """Wyjście zadania ``<moduł>.analyze``.

    ``status="error"`` oznacza błąd danych / algorytmu (backend NIE ponawia).
    Duże tablice (np. przefiltrowany sygnał) zapisuj do pliku i zwracaj w
    ``results["signal_ref"]``.
    """

    model_config = ConfigDict(extra="ignore")

    status: Literal["ok", "error"]
    module: str
    version: str
    results: dict[str, Any] = Field(default_factory=dict)
    errors: list[ModuleError] = Field(default_factory=list)

    @classmethod
    def failure(
        cls, module: str, version: str, code: str, message: str, details: dict[str, Any] | None = None
    ) -> Self:
        return cls(
            status="error",
            module=module,
            version=version,
            errors=[ModuleError(code=code, message=message, details=details or {})],
        )

    @classmethod
    def invalid_request(cls, module: str, version: str, exc: ValidationError) -> Self:
        return cls.failure(
            module,
            version,
            "INVALID_REQUEST",
            "Żądanie niezgodne z kontraktem ModuleRequest.",
            {"errors": exc.errors(include_url=False, include_context=False)},
        )
