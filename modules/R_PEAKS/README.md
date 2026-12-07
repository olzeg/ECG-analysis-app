# R_PEAKS – detekcja załamków R

Moduł znajduje położenia załamków R w jednym odprowadzeniu EKG. Wynik
(`r_peaks`) wykorzystują HRV1, HRV2, WAVES i frontend (zaznaczenie R na wykresie).

| | |
| --- | --- |
| Wersja | `0.1.0` (`modules/R_PEAKS/src/config.py`) |
| Kontrakt | v1, `shared/contracts/module_contract.py`, `docs/module-contract.md` |
| Zadanie Celery | `r_peaks.analyze`, kolejka `r_peaks_queue` (`celery_app.py`) |
| API HTTP | `POST /analyze`, `GET /health`, `GET /version` (`api.py`) |
| Zależy od | ECG_PREPROCESSING (`signal_ref` = przefiltrowany sygnał 1D) |
| Metody | `pan_tompkins` (gotowa), `hilbert`, `wavelet` (w przygotowaniu) |

## Struktura

```
modules/R_PEAKS/
├── celery_app.py          # worker Celery (docker-compose: usługa module-r-peaks)
├── api.py                 # samodzielne API (demo, testy, niezależne wdrożenie)
├── Dockerfile
├── example_request.json   # 10 s rekordu MIT-BIH 100 (sygnał w polu "signal")
├── src/
│   ├── config.py          # wersja, metody, parametry domyślne
│   ├── pan_tompkins.py    # algorytm Pana-Tompkinsa
│   ├── evaluation.py      # dopasowanie 1:1, TP/FP/FN, Se, PPV, F1
│   └── handler.py         # adapter ModuleRequest -> ModuleResponse
├── tests/                 # pytest
└── validation/            # pobranie MIT-BIH i walidacja ilościowa
```

## Wejście

```json
{
  "signal_ref": "results/<analysis_id>/ecg_preprocessing/filtered.npy",
  "sampling_frequency": 360.0,
  "method": "pan_tompkins",
  "params": {},
  "metadata": {"signal_id": "...", "analysis_id": "..."}
}
```

Zamiast `signal_ref` można podać `"signal": [...]` (lista próbek) – przydatne przy
testach API. Sygnał 2D: kanał wybiera `channel`.

## Wynik (`results`)

| Pole | Opis |
| --- | --- |
| `r_peaks` | indeksy próbek R (int, od 0, rosnąco) w sygnale wejściowym |
| `count` | liczba załamków |
| `method`, `params` | użyta metoda i pełne parametry |
| `mean_hr_bpm` | średnie tętno z wykrytych R |
| `n_samples`, `duration_s` | długość sygnału |
| `info` | diagnostyka: `polarity`, `n_searchback`, `n_t_waves_rejected` |
| `warnings` | ostrzeżenia, np. `UNKNOWN_PARAM` |
| `elapsed_ms` | czas obliczeń |

## Parametry `pan_tompkins`

| Parametr | Domyślnie | Znaczenie |
| --- | --- | --- |
| `low_hz`, `high_hz` | 5, 15 | filtr pasmowy Butterwortha (pasmo energii QRS) |
| `filter_order` | 2 | rząd filtru |
| `integration_window_ms` | 150 | okno całkowania (szerokość QRS) |
| `refractory_ms` | 200 | minimalny odstęp między R |
| `t_wave_window_ms` | 360 | okno, w którym sprawdzamy, czy kandydat to fala T |
| `searchback_factor` | 1.66 | searchback, gdy RR > 1.66 × średnie z 8 ostatnich RR |
| `search_window_ms` | 75 | okno (±) doprecyzowania pozycji R w sygnale wejściowym |
| `polarity` | `auto` | `auto` / `positive` / `negative` – kierunek załamka R |

## Kody błędów

| Kod | Kiedy |
| --- | --- |
| `INVALID_REQUEST` | JSON niezgodny z `ModuleRequest` |
| `MISSING_INPUT`, `SIGNAL_NOT_FOUND` | brak sygnału / pliku |
| `INVALID_SIGNAL` | sygnał nie 1D albo zawiera NaN/inf |
| `SIGNAL_TOO_SHORT`, `FLAT_SIGNAL`, `TOO_FEW_PEAKS` | za mało danych |
| `UNKNOWN_METHOD`, `METHOD_NOT_IMPLEMENTED`, `INVALID_PARAMS` | zła metoda / parametry |
| `INTERNAL_ERROR` | nieoczekiwany wyjątek (zalogowany) |

## Uruchomienie (z głównego folderu repo)

```powershell
uv run python -m modules.R_PEAKS.validation.download_mitdb       # rekord 100 do data/mitdb
uv run pytest modules/R_PEAKS/tests -q                            # testy
uv run python -m modules.R_PEAKS.validation.run_validation        # Se / PPV / F1
uv run uvicorn modules.R_PEAKS.api:app --port 8002                # API: http://localhost:8002/docs
```

## Walidacja

Tolerancja 150 ms (ANSI/AAMI EC57), dopasowanie 1:1, z anotacji usuwane są
symbole niebędące uderzeniami (`+`, `~`, `|`, ...). Anotacje służą tylko do oceny,
nie trafiają do detektora.

| Rekord | Kanał | Ref | TP | FP | FN | Se | PPV | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100 | MLII | 2273 | 2273 | 0 | 0 | 100% | 100% | 100% |

TODO: rozszerzyć na pozostałe rekordy MIT-BIH i porównać metody (RP-6-2).

## Źródła

* J. Pan, W. J. Tompkins, "A Real-Time QRS Detection Algorithm", IEEE TBME 32(3), 1985.
* ANSI/AAMI EC57: Testing and reporting performance results of cardiac rhythm and ST segment measurement algorithms.
* Moody G. B., Mark R. G., "The impact of the MIT-BIH Arrhythmia Database", IEEE EMB Magazine 20(3), 2001.
