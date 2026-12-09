
import pytest
from fastapi.testclient import TestClient

from ecg_backend.main import create_app
from ecg_backend.core.config import (
    Settings,
    ExecutionMode,
    ModuleDispatch,
)


# Przygotowanie aplikacji do testow
@pytest.fixture
def client(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url="sqlite://",
        data_dir=tmp_path / "data",
        execution_mode=ExecutionMode.INLINE,
        module_dispatch=ModuleDispatch.MOCK,
    )

    app = create_app(settings=settings)

    with TestClient(app) as test_client:
        yield test_client


# TEST 1 - Czy backend odpowiada?
def test_qa_health_api(client):
    odpowiedz = client.get("/health")

    assert odpowiedz.status_code == 200
    assert odpowiedz.json()["status"] == "ok"


# TEST 2 - Nieistniejacy adres API
def test_qa_unknown_endpoint(client):
    odpowiedz = client.get("/api/v1/nieistniejacy")

    assert odpowiedz.status_code == 404

    blad = odpowiedz.json()["error"]

    assert blad["code"] == "NOT_FOUND"
    assert blad["message"]
    assert blad["request_id"] == odpowiedz.headers["X-Request-ID"]


# TEST 3 - Brak pliku EKG podczas uploadu
def test_qa_upload_without_file(client):
    odpowiedz = client.post("/api/v1/signals")

    assert odpowiedz.status_code == 422

    blad = odpowiedz.json()["error"]

    assert blad["code"] == "VALIDATION_ERROR"
    assert blad["message"]
    assert blad["request_id"] == odpowiedz.headers["X-Request-ID"]
