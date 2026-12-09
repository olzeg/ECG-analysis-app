
import pytest
from pydantic import ValidationError

from shared.contracts.module_contract import ModuleRequest, ModuleResponse


# Przygotowanie przykładowych, poprawnych danych
def poprawne_dane():
    return {
        "signal_ref": "signals/test/signal.npy",
        "sampling_frequency": 360,
        "channel": 0,
        "metadata": {
            "signal_id": "test-001"
        }
    }


# TEST 1 - Poprawne dane
def test_qa_valid_request():
    dane = poprawne_dane()

    wynik = ModuleRequest.model_validate(dane)

    assert wynik.sampling_frequency == 360
    assert wynik.channel == 0


# TEST 2 - Częstotliwość próbkowania równa zero
def test_qa_invalid_sampling_frequency():
    dane = poprawne_dane()
    dane["sampling_frequency"] = 0

    with pytest.raises(ValidationError):
        ModuleRequest.model_validate(dane)


# TEST 3 - Ujemna częstotliwość próbkowania
def test_qa_negative_sampling_frequency():
    dane = poprawne_dane()
    dane["sampling_frequency"] = -250

    with pytest.raises(ValidationError):
        ModuleRequest.model_validate(dane)


# TEST 4 - Nieprawidłowy numer kanału
def test_qa_negative_channel():
    dane = poprawne_dane()
    dane["channel"] = -1

    with pytest.raises(ValidationError):
        ModuleRequest.model_validate(dane)


# TEST 5 - Brak wymaganych metadanych
def test_qa_missing_metadata():
    dane = poprawne_dane()
    del dane["metadata"]

    with pytest.raises(ValidationError):
        ModuleRequest.model_validate(dane)


# TEST 6 - Poprawna odpowiedz z bledem
def test_qa_valid_error_response():
    odpowiedz = {
        "status": "error",
        "module": "R_PEAKS",
        "version": "1.0.0",
        "errors": [
            {
                "code": "INVALID_R_PEAKS",
                "message": "Nieprawidlowe pozycje R"
            }
        ]
    }

    wynik = ModuleResponse.model_validate(odpowiedz)

    assert wynik.status == "error"
    assert wynik.errors[0].code == "INVALID_R_PEAKS"


# TEST 7 - Nieprawidlowy status odpowiedzi
def test_qa_invalid_response_status():
    odpowiedz = {
        "status": "finished",
        "module": "R_PEAKS",
        "version": "1.0.0"
    }

    with pytest.raises(ValidationError):
        ModuleResponse.model_validate(odpowiedz)
