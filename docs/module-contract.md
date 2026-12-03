# Kontrakt modułu analitycznego (v1)

Dotyczy modułów: **ECG_PREPROCESSING, R_PEAKS, HRV1**. Kod kontraktu:
[`shared/contracts/module_contract.py`](../shared/contracts/module_contract.py).

## Jak moduł jest wywoływany

Moduł to worker Celery (broker i backend wyników: Redis z `REDIS_URL`), który
nasłuchuje na swojej kolejce i rejestruje **jedno** zadanie:

| Moduł | Zadanie | Kolejka |
| --- | --- | --- |
| ECG_PREPROCESSING | `ecg_preprocessing.analyze` | `ecg_queue` |
| R_PEAKS | `r_peaks.analyze` | `r_peaks_queue` |
| HRV1 | `hrv1.analyze` | `hrv1_queue` |

Zadanie ma jeden argument `request` (słownik = `ModuleRequest`) i zwraca słownik
(= `ModuleResponse`). Uruchomienie (jak w docker-compose):

```
celery -A modules.R_PEAKS.celery_app worker -Q r_peaks_queue
```

## Wejście - `ModuleRequest`

```json
{
  "signal_ref": "results/<analysis_id>/ecg_preprocessing/filtered.npy",
  "sampling_frequency": 360.0,
  "channel": 0,
  "method": "pan_tompkins",
  "params": {},
  "inputs": {"ECG_PREPROCESSING": {"signal_ref": "..."}},
  "output_prefix": "results/<analysis_id>/r_peaks",
  "metadata": {"signal_id": "...", "analysis_id": "...", "step_id": "...", "request_id": "...", "contract_version": "1"}
}
```

| Pole | ECG_PREPROCESSING | R_PEAKS | HRV1 |
| --- | --- | --- | --- |
| `signal_ref` | surowy sygnał, tablica 2D (próbki × kanały) | przefiltrowany sygnał 1D | `null` |
| `channel` | **który kanał przetworzyć** | (sygnał już 1D) | - |
| `inputs` | `{}` | `{"ECG_PREPROCESSING": {...wyniki}}` | `{"R_PEAKS": {"r_peaks": [...]}}` |
| `method` / `params` | metoda i parametry wybrane przez użytkownika (z domyślnymi z `backend/src/ecg_backend/modules.yaml`) | | |

Odczyt sygnału: `from shared.data_io import load_channel` →
`load_channel(req.signal_ref, req.channel)` (katalog z `DATA_DIR`).

## Wyjście - `ModuleResponse`

```json
{"status": "ok", "module": "R_PEAKS", "version": "1.0.0",
 "results": {"r_peaks": [370, 662, 948]}, "errors": []}
```

* `status: "error"` + `errors: [{"code": "...", "message": "..."}]` = błąd danych
  (np. za mało pików). Backend **nie ponawia** takiego wywołania.
* Wyjątek w module też jest traktowany jako błąd (bez ponawiania); ponawiane są tylko
  timeouty i problemy z brokerem.
* `results` musi być JSON-em (zamieniaj `numpy` na `list`/`float`/`int`).
* Duże tablice zapisuj do pliku: `save_signal(arr, f"{req.output_prefix}/filtered.npy")`
  i zwracaj referencję w `results["signal_ref"]`.

### Wymagane pola wyników (z nich korzystają kolejne moduły i frontend)

| Moduł | Wymagane | Zalecane |
| --- | --- | --- |
| ECG_PREPROCESSING | `signal_ref` (1D, ta sama fs) | `method` |
| R_PEAKS | `r_peaks` (indeksy próbek, int) | `count`, `method` |
| HRV1 | - | `time_domain` (`mean_rr_ms`, `sdnn_ms`, `rmssd_ms`, `pnn50`, `mean_hr_bpm`), `frequency_domain` (`vlf`, `lf`, `hf`, `tp`, `lf_hf`, `freqs`, `psd`), `rr_ms` |

## Szablon

Działający przykład modułu zgodnego z kontraktem (uproszczone algorytmy):
[`backend/src/ecg_backend/mock_modules/`](../backend/src/ecg_backend/mock_modules/).

## Dodanie nowego modułu (np. HRV2)

1. Moduł rejestruje zadanie `<nazwa>.analyze` na własnej kolejce.
2. Nazwa w `ModuleName`, `MODULE_TASK_NAMES`, `MODULE_QUEUES` (`shared/contracts`) i wpis w `backend/src/ecg_backend/modules.yaml` (task, queue, timeout_s, depends_on, signal_source, methods).
3. Usługa w `docker-compose.yml`. Orkiestrator nie wymaga zmian.
