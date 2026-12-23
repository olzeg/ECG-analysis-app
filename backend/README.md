# Backend / API

REST API (FastAPI) + worker orkiestratora (Celery). Przyjmuje sygnały EKG, zapisuje
je, uruchamia moduły **ECG_PREPROCESSING → R_PEAKS → HRV1** i zwraca wyniki.

```
Frontend ──HTTP──▶ API (FastAPI) ──▶ PostgreSQL (metadane, statusy, wyniki)
                      │  └─────────▶ wolumen danych / Blob (pliki EKG, .npy)
                      ▼ backend_queue (Redis)
               Worker orkiestratora ──send_task──▶ ecg_queue      ─▶ ECG_PREPROCESSING
                                                 ▶ r_peaks_queue  ─▶ R_PEAKS
                                                 ▶ hrv1_queue     ─▶ HRV1
```

* API odpowiada od razu (`202 Accepted`), analiza liczy się w workerze.
* Worker woła moduły po kolei (kolejność z zależności), z timeoutem i ponawianiem.
* Sygnał nie jest przesyłany w wiadomości - moduły dostają referencję `signal_ref`
  do pliku `.npy` na współdzielonym wolumenie. Kontrakt: [docs/module-contract.md](../docs/module-contract.md).
* Decyzje architektoniczne: [docs/adr/](../docs/adr/).

## Struktura

```
backend/src/ecg_backend/
  main.py              aplikacja FastAPI (middleware request_id, CORS, błędy)
  worker.py            worker Celery: zadanie backend.run_analysis
  celery_app.py        konfiguracja Celery (acks_late, prefetch=1)
  container.py         składanie zależności (łatwe podmiany w testach)
  modules.yaml         REJESTR MODUŁÓW - nowy moduł = nowy wpis
  registry.py          wczytanie rejestru, rozwijanie zależności
  api/                 /health /ready /version + /api/v1/{signals,analyses,modules}
  core/                config, logi JSON, wspólny format błędów
  db/                  modele SQLAlchemy
  schemas/             modele Pydantic odpowiedzi/zapytań
  services/            signal_reader, storage, orchestrator, dispatcher, retry, ...
  mock_modules/        uproszczone moduły do developmentu (szablon dla autorów modułów)
backend/tests/         testy backendu (pytest)
database/              alembic.ini + migrations/ (schemat backendu)
shared/contracts/      kontrakt modułu (ModuleRequest / ModuleResponse)
shared/data_io/        zapis/odczyt sygnałów .npy (backend i moduły)
shared/celery_config.py wspólny transport Redis i serializacja JSON
```

## Uruchomienie lokalne bez Dockera (SQLite, wbudowane moduły)

```powershell
uv sync --locked
$env:DATABASE_URL = "sqlite:///./data/ecg_backend.db"
$env:EXECUTION_MODE = "inline"     # analiza w procesie API, bez Redis
$env:MODULE_DISPATCH = "mock"      # uproszczone moduły zamiast prawdziwych
uv run alembic -c database/alembic.ini upgrade head
$env:PYTHONPATH = "backend/src;."
uv run uvicorn ecg_backend.main:app --reload --port 8000
```

Swagger: http://localhost:8000/docs

## Uruchomienie w Docker Compose

```powershell
docker compose up --build                   # prawdziwe moduły
docker compose --profile mock up --build    # + uproszczone moduły (gdy prawdziwych jeszcze nie ma)
```

Usługi backendu: `backend` (API, port 8000, przed startem robi migracje) i
`backend-worker` (orkiestrator, kolejka `backend_queue`). Flower: http://localhost:5555.

## Testy

```powershell
uv run pytest
```

Domyślny zestaw obejmuje backend, moduły analityczne i testy integracyjne.
Testy backendu używają SQLite w pamięci i modułów testowych. Przepływy pełnego
stosu Docker są w `tests/e2e/`. CI uruchamia testy backendu przez
`.github/workflows/backend-tests.yml`.

## Konfiguracja (zmienne środowiskowe)

Lokalnie można też użyć sekcji `[backend]` w `config.local.toml` (zmienne środowiskowe mają pierwszeństwo).

| Zmienna | Domyślnie | Opis |
| --- | --- | --- |
| `APP_ENV` | `local` | local / dev / test / prod |
| `DATABASE_URL` | `sqlite:///./data/ecg_backend.db` | np. `postgresql+psycopg://user:pass@host:5432/ecg_db` |
| `REDIS_URL` | `redis://localhost:6379/0` | broker i backend wyników Celery |
| `DATA_DIR` | `data` | współdzielony katalog na pliki (w Azure: Azure Files) |
| `EXECUTION_MODE` | `celery` | `celery` (worker) albo `inline` (w procesie API) |
| `MODULE_DISPATCH` | `celery` | `celery` (prawdziwe moduły) albo `mock` |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | lista JSON domen frontendu |
| `MAX_UPLOAD_MB` | `100` | limit uploadu |
| `MIN_SIGNAL_SECONDS` | `10` | minimalna długość sygnału |
| `MODULE_MAX_ATTEMPTS` | `3` | próby wywołania modułu przy błędach przejściowych |
| `MODULE_RETRY_BASE_S` | `1` | odstęp ponowień: 1 s, 2 s, 4 s |
| `ANALYSIS_MAX_RUNS` | `5` | ile razy analiza może być dostarczona (potem FAILED) |
| `REUSE_RESULTS` | `true` | ponowne użycie wyników dla identycznego wejścia |
| `AZURE_BLOB_CONNECTION_STRING` / `AZURE_BLOB_ACCOUNT_URL` | - | włącza kopię oryginałów w Blob (URL = managed identity, wymaga `azure-identity`) |
| `AZURE_BLOB_CONTAINER` | `ecg-signals` | kontener Blob |
| `LOG_LEVEL`, `LOG_JSON` | `INFO`, `true` | logi JSON na stdout |
| `GIT_SHA` | `unknown` | pokazywane w `/version` (ustawia CI) |

## API

| Metoda i ścieżka | Opis | Odpowiedź |
| --- | --- | --- |
| `POST /api/v1/signals` | upload (multipart `files`): CSV + `sampling_frequency`, albo WFDB `.hea`+`.dat`(+`.atr`); opcj. `source`, `name` | 201 / 413 / 415 / 422 |
| `GET /api/v1/signals` | lista (`limit`, `offset`) | 200 |
| `GET /api/v1/signals/{id}` | metadane: fs, długość, kanały, anotacje | 200 / 404 |
| `GET /api/v1/signals/{id}/data` | fragment do wykresu: `channel`, `start_s`, `end_s`, `max_points` (min-max) | 200 / 404 / 422 |
| `GET /api/v1/signals/{id}/annotations` | anotacje referencyjne (`start_s`, `end_s`) | 200 / 404 |
| `GET /api/v1/modules` | moduły, metody, parametry domyślne, zależności | 200 |
| `POST /api/v1/analyses` | start analizy, nagłówek `Idempotency-Key` | 202 / 404 / 409 / 422 / 503 |
| `GET /api/v1/analyses` | historia (`signal_id`, `status`, `limit`, `offset`) | 200 |
| `GET /api/v1/analyses/{id}` | status analizy i każdego kroku | 200 / 404 |
| `GET /api/v1/analyses/{id}/results` | wyniki wszystkich kroków | 200 / 404 / 409 (trwa) |
| `GET /api/v1/analyses/{id}/steps/{module}/signal` | sygnał wynikowy kroku (np. po filtracji) | 200 / 404 / 409 / 422 |
| `GET /health` | liveness | 200 |
| `GET /ready` | baza + pliki + broker (+ Blob) | 200 / 503 |
| `GET /version` | wersja, commit, środowisko, moduły | 200 |

Przykład zlecenia:

```http
POST /api/v1/analyses
Idempotency-Key: 6f1c2a9e-0b8e-4b7e-9d43-1c1f0a5f2b11
Content-Type: application/json

{
  "signal_id": "3f0c6b0e-...",
  "channel": 0,
  "modules": [
    {"name": "ECG_PREPROCESSING", "method": "butterworth_bandpass", "params": {"low_hz": 0.5, "high_hz": 40}},
    {"name": "R_PEAKS", "method": "pan_tompkins"},
    {"name": "HRV1", "method": "lomb_scargle"}
  ]
}
```

Brakujące zależności są dopisywane (wybranie tylko `HRV1` uruchomi też preprocessing
i R_PEAKS; mają wtedy `requested: false` i metody domyślne). Frontend odpytuje
`GET /api/v1/analyses/{id}` co kilka sekund, aż status będzie końcowy.

### Statusy

| Status | Znaczenie |
| --- | --- |
| `PENDING` | w kolejce |
| `RUNNING` | worker liczy, część kroków może być gotowa |
| `DONE` | wszystkie kroki OK |
| `PARTIAL` | część kroków OK, wyniki udanych dostępne |
| `FAILED` | żaden krok się nie udał / analiza przerwana |
| `SKIPPED` | (tylko krok) nie liczony, bo padł krok, od którego zależy |

### Format błędów

```json
{"error": {"code": "SIGNAL_TOO_SHORT", "message": "Sygnał musi mieć co najmniej 10 s",
           "details": {"duration_s": 4.2}, "request_id": "c81f..."}}
```

Kody: `VALIDATION_ERROR`, `NO_FILE`, `FILE_TOO_LARGE`, `UNSUPPORTED_FORMAT`, `CSV_PARSE_ERROR`,
`WFDB_PARSE_ERROR`, `ANNOTATION_PARSE_ERROR`, `MISSING_SAMPLING_FREQUENCY`,
`INVALID_SAMPLING_FREQUENCY`, `SIGNAL_TOO_SHORT`, `TOO_MANY_CHANNELS`, `SIGNAL_CONTAINS_NAN`,
`SIGNAL_INVALID_VALUES`, `AMPLITUDE_OUT_OF_RANGE`, `SIGNAL_FLAT`, `SIGNAL_NOT_FOUND`,
`ANNOTATIONS_NOT_FOUND`, `INVALID_CHANNEL`, `UNKNOWN_MODULE`, `UNKNOWN_METHOD`, `DUPLICATE_MODULE`,
`IDEMPOTENCY_KEY_REUSED`, `ANALYSIS_NOT_FOUND`, `ANALYSIS_NOT_FINISHED`, `STEP_NOT_FOUND`,
`STEP_NOT_DONE`, `NO_SIGNAL_OUTPUT`, `QUEUE_UNAVAILABLE`, `INTERNAL_ERROR`.

Błędy kroków (w `steps[].error`): `MODULE_TIMEOUT`, `MODULE_EXCEPTION`, `MODULE_CONTRACT_VIOLATION`,
`MODULE_UNAVAILABLE`, `MISSING_INPUT`, `DEPENDENCY_FAILED`, `MAX_RUNS_EXCEEDED`, `INTERNAL_ERROR`
oraz kody zwrócone przez sam moduł.

## Odporność na błędy

| Sytuacja | Zachowanie |
| --- | --- |
| moduł nie odpowiada w `timeout_s` | revoke + ponowienie (1 s, 2 s, 4 s), potem krok `FAILED` (`MODULE_TIMEOUT`) |
| brak połączenia z brokerem | jak wyżej |
| moduł zwraca `status: "error"` / rzuca wyjątek | bez ponawiania, krok `FAILED`, zależne `SKIPPED` |
| worker orkiestratora padnie | `acks_late` - zadanie wraca do kolejki, gotowe kroki nie są liczone drugi raz |
| zadanie wraca w kółko | po `ANALYSIS_MAX_RUNS` analiza `FAILED` (`MAX_RUNS_EXCEEDED`) |
| podwójne kliknięcie „Analizuj” | ten sam `Idempotency-Key` → ta sama analiza (`Idempotent-Replayed: true`) |
| ten sam sygnał, kanał, moduł, metoda, parametry i wersja | wynik kopiowany z bazy (`reused: true`) |
| kolejka niedostępna przy zleceniu | 503 `QUEUE_UNAVAILABLE`, analiza `FAILED` |
| baza / pliki / broker niedostępne | `/ready` → 503, Container Apps nie kieruje ruchu |

## Logi

JSON na stdout, każdy wpis ma `request_id` (nagłówek `X-Request-ID`, przyjmowany albo
generowany i zwracany), przy analizie także `analysis_id`. `request_id` trafia do zadań
modułów (`metadata.request_id`), więc w Log Analytics / Application Insights da się
prześledzić analizę od żądania frontendu do ostatniego modułu. Do logów nie trafiają
sygnały ani sekrety.
