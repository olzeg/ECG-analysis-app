# QA — testy integracyjne, systemowe i wyniki (stan: 8 grudnia 2026)

## 1. Cel i zakres

Celem testów QA jest weryfikacja **współpracy modułów oraz działania całej aplikacji**, a nie powtarzanie testów jednostkowych algorytmów przygotowanych przez ich autorów.

Zakres własnych testów QA:

| Obszar | Lokalizacja | Liczba przypadków |
|---|---|---:|
| Kontrakty danych między modułami | `tests/integration/test_qa_module_contract.py` | 7 |
| Podstawowe odpowiedzi backend API | `tests/integration/test_qa_api.py` | 3 |
| Integracja rzeczywistego R_PEAKS i HRV1 przez API testowe | `tests/integration/test_qa_rpeaks_hrv1_api_flow.py` | 5 |
| Docker E2E: świeża analiza i cache | `tests/e2e/test_qa_docker_e2e.py` | 2 |
| Docker: negatywne scenariusze API | `tests/e2e/test_qa_docker_api_negative.py` | 19 |
| **Razem własne testy QA** | | **36** |

Dodatkowo wykonano ręczny test niedostępności workera R_PEAKS i pomiary wydajności (`tests/performance/bench_qa_docker.py`). **Nie są one liczone jako przypadki pytest.**

## 2. Warunki uruchomienia

- Katalog główny repozytorium i środowisko Python zgodne z `uv.lock` (`uv sync --locked`).
- Testy E2E/negatywne wymagają **lokalnego środowiska TESTOWEGO Docker Compose** z backendem dostępnym pod `http://localhost:8000`, PostgreSQL i Redis; testy tworzą rekordy w bazie.
- Dla scenariuszy z rzeczywistymi algorytmami: `ECG_PREPROCESSING` jako mock (kolejka `ecg_queue`), rzeczywisty worker `R_PEAKS` (`r_peaks_queue`), rzeczywisty `HRV1` (`hrv1_queue`).
- **Nie uruchamiać pełnego kontenera `mock-modules` równolegle z rzeczywistym workerem R_PEAKS**, ponieważ oba mogą wtedy obsługiwać kolejkę `r_peaks_queue`.
- Testy E2E nie są zwykłymi testami jednostkowymi: wymagają uruchomionych usług i nie powinny być bez przygotowania dodawane do standardowego CI.

### 2.1. Przygotowanie próbki EKG

W katalogu głównym repozytorium:

```powershell
uv run --locked python tests/prepare_qa_ecg.py
```

Skrypt przygotowuje `data/qa_mitbih_30s.csv` z rekordu MIT-BIH Arrhythmia Database nr 100 (pierwsze 30 s, 360 Hz, 10 800 próbek, kanał 0). Jeśli rekord nie jest dostępny lokalnie, może wymagać pobrania go z PhysioNet (dostęp do internetu). Pliki w `data/` pozostają poza Gitem.

### 2.2. Uruchomienie testów

```powershell
# Testy własne niezależne od uruchomionych kontenerów:
uv run --locked pytest tests/integration -v

# Na uruchomionym lokalnym Dockerze:
uv run --locked pytest tests/e2e -v -s

# Pełna regresja projektu razem z QA (przy działającym Dockerze):
uv run --locked pytest backend/tests modules/HRV1/tests modules/R_PEAKS/tests tests/integration tests/e2e -q

# Lokalny benchmark (nie jest testem pytest):
uv run --locked python tests/performance/bench_qa_docker.py --runs 5
```

Dla testów E2E można wskazać inny backend przez zmienną `QA_E2E_BASE_URL`; standardowo używane jest `http://localhost:8000`. Test E2E korzysta z `data/qa_mitbih_30s.csv` (alternatywnie `QA_E2E_CSV`).

## 3. Wyniki automatyczne — 8 grudnia 2026

- **36/36 własnych testów QA zaliczonych.**
- **176 passed, 8 warnings, 0 failed** podczas pełnej regresji w 11,32 s. W tej liczbie jest 36 przypadków QA i 140 pozostałych testów backendu i modułów; nie przypisujemy ich autorstwa QA.
- Ostrzeżenia: deprecacje Starlette/httpx oraz funkcji `wfdb.rdrecord` / `wfdb.rdann`. Nie są to niezaliczone testy, ale wymagają uwzględnienia przy przyszłej aktualizacji zależności.

### 3.1. E2E — przepływ i cache

Na nagraniu MIT-BIH 100 testowano `upload -> zlecenie analizy -> orkiestracja/Celery -> wyniki -> historia`.

- Pierwsza analiza: wszystkie trzy etapy `DONE`, `attempts=1`, `reused=False`.
- Powtórzenie analizy tego samego sygnału: wszystkie etapy `DONE`, `attempts=0`, `reused=True`, wyniki identyczne.
- Weryfikowane wersje środowiska testowego: `ECG_PREPROCESSING=0.1.0-mock`, **`R_PEAKS=0.1.0` (rzeczywisty)**, **`HRV1=1.0.0` (rzeczywisty)**.
- Przykładowy wynik: 37 załamków R, 36 interwałów RR i 35 zaakceptowanych NN. To weryfikacja spójności przepływu danych, **nie klinicznej dokładności detekcji**.
- Ze względu na długość 30 s metryki widmowe LF/HF są niedostępne i system zgłasza odpowiednie ostrzeżenia.

### 3.2. Negatywne API

19/19 przypadków zaliczonych. Sprawdzono m.in. nieobsługiwane i puste pliki, brak lub złą częstotliwość próbkowania, zbyt krótki sygnał, brak pliku, nieistniejące zasoby (`404`), nieprawidłowy kanał, nieznany moduł/metodę, puste lub powielone zlecenia modułów, oraz konflikt klucza idempotencji (`409`). W odpowiednich przypadkach sprawdzono, że odrzucone żądania nie tworzą nowych danych.

## 4. Benchmark lokalny — 5 powtórzeń

Środowisko: Docker Compose na komputerze lokalnym. Dane: MIT-BIH 100, 30 s, 360 Hz; pierwsza analiza wykorzystuje rzeczywisty R_PEAKS i HRV1, a ECG_PREPROCESSING pozostaje mockiem. Sprawdzanie statusu co 0,1 s. Oryginalny raport zapisany lokalnie jako `outputs/qa_performance_20261208_190453.md` / `.json` (ignorowany przez Git).

| Metryka | Mediana | Minimum | Maksimum |
|---|---:|---:|---:|
| Upload sygnału | 67,65 ms | 66,51 ms | 117,73 ms |
| Nowa analiza (POST → DONE) | 165,72 ms | 123,88 ms | 169,91 ms |
| Analiza z cache (POST → DONE) | 167,66 ms | 164,70 ms | 169,15 ms |
| Samo zlecenie (POST) | 53,58 ms | 12,00 ms | 57,04 ms |
| Pobranie wyników (GET) | 7,58 ms | 7,47 ms | 8,10 ms |

W tym ograniczonym pomiarze cache **nie skrócił widocznie** całkowitego czasu analizy. Możliwe znaczenie mają koszty orkiestracji i interwał odpytywania statusu; na podstawie pięciu przebiegów nie można wskazać przyczyny z pewnością. **Nie jest to test obciążeniowy, niezależny benchmark infrastruktury ani weryfikacja SLA.**

## 5. Ręczny test odporności — niedostępność R_PEAKS

Przeprowadzono na osobnym, świeżo przesłanym nagraniu MIT-BIH 100:

1. Zatrzymano kontener rzeczywistego workera `module-r-peaks` (pozostałe usługi działały).
2. Zlecono analizę żądającą HRV1, która wymaga wcześniejszych etapów.
3. Po około 5 sekundach uzyskano:
   - analiza `RUNNING`;
   - ECG_PREPROCESSING `DONE`, próba 1;
   - R_PEAKS `RUNNING`, próby 0;
   - HRV1 `PENDING`, próby 0.
4. Przywrócono worker `docker compose start module-r-peaks`.
5. Ta sama analiza osiągnęła status `DONE` bez ponownego zlecenia; wszystkie etapy `DONE`, każda próba 1, wszystkie `reused=False`.

Identyfikator analizy kontrolnej: `6f2cee41-1f50-406a-909b-313a64637d00` (lokalne środowisko testowe).

**Wniosek:** w tym scenariuszu tymczasowe wyłączenie workera **przed odebraniem zadania** nie spowodowało utraty analizy, a zależny HRV1 nie uruchomił się przed ukończeniem R_PEAKS. Nie badano awarii podczas obliczeń, długiej niedostępności ani wyczerpania limitów ponowień.

## 6. Ograniczenia i dalsze kroki

- `ECG_PREPROCESSING` w scenariuszu Docker jest **mockiem**, a nie rzeczywistą implementacją. Weryfikację całego łańcucha z prawdziwym preprocessingiem wykonać, gdy będzie dostępny.
- Prawdziwy R_PEAKS + HRV1 są przetestowane również lokalnie w testach integracyjnych przy 250/360/500 Hz.
- Testy wydajności przeprowadzono na jednym 30-sekundowym sygnale, bez współbieżności; nie wnioskujemy o wynikach produkcyjnych.
- Testy UI użytkownika zależą od gotowości i połączenia frontendu z backendem.
- Ewentualne dodanie QA E2E do GitHub Actions uzgodnić z osobą prowadzącą DevOps. Wymaga startu usług i przygotowania testowego EKG.
- W przyszłości można dodać testy awarii podczas wykonywania zadania, ograniczone testy współbieżności i testy interfejsu; nie są konieczne do przedstawienia obecnego postępu prac.

## 7. Bezpieczeństwo uruchamiania

Testy systemowe i benchmark **tworzą sygnały i analizy w bazie danych**. Uruchamiać tylko na lokalnym środowisku testowym, nigdy na produkcyjnym API. Celowe zatrzymanie workera wykonywać wyłącznie w odizolowanym środowisku i zawsze przywracać usługę.
