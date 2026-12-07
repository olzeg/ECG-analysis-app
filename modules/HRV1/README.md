# HRV1 – parametry czasowe i częstotliwościowe HRV

Moduł liczy zmienność rytmu serca (HRV) z położeń załamków R (wynik modułu
R_PEAKS) albo z gotowych odstępów RR. Daje parametry czasowe, widmo mocy
trzema metodami (DFT, Lomb–Scargle, Welch) oraz dane do wykresów: tabeli
parametrów, tachogramu RR i widma z pasmami VLF/LF/HF/TP.

| | |
| --- | --- |
| Wersja | `1.0.0` (`modules/HRV1/src/config.py`) |
| Kontrakt | v1, `shared/contracts/module_contract.py`, `docs/module-contract.md` |
| Zadanie Celery | `hrv1.analyze`, kolejka `hrv1_queue` (`modules/HRV1/celery_app.py`) |
| API HTTP | `POST /analyze`, `GET /health`, `GET /version` (`modules/HRV1/api.py`) |
| Zależy od | R_PEAKS (`inputs.R_PEAKS.r_peaks`), nie czyta sygnału EKG |
| Biblioteki | numpy, scipy (dodane przez `uv add scipy`), pydantic, celery, fastapi |

## Struktura

```
modules/HRV1/
├── celery_app.py          # worker Celery (docker-compose: usługa module-hrv1)
├── api.py                 # samodzielne API (niezależne wdrożenie, demo, testy)
├── Dockerfile             # obraz samodzielny (API lub worker)
├── example_request.json   # przykładowe żądanie (5 min, 360 Hz)
├── src/
│   ├── config.py          # pasma, parametry domyślne, wersja
│   ├── rr.py              # R -> RR -> NN, reguły artefaktów i korekcja
│   ├── time_domain.py     # parametry czasowe
│   ├── frequency_domain.py# DFT, Lomb–Scargle, Welch, moce pasm
│   ├── analysis.py        # składa całość, ostrzeżenia, walidacja parametrów
│   └── handler.py         # adapter kontraktu ModuleRequest -> ModuleResponse
├── tests/                 # 62 testy pytest
└── validation/            # walidacja na MIT-BIH i NSR DB + raport
```

## Wejście

To samo dla Celery i HTTP (`ModuleRequest`):

```json
{
  "sampling_frequency": 360.0,
  "method": "lomb_scargle",
  "params": {"correction": "remove"},
  "inputs": {"R_PEAKS": {"r_peaks": [77, 370, 662, 946]}},
  "metadata": {"signal_id": "...", "analysis_id": "..."}
}
```

* `inputs.R_PEAKS.r_peaks`: indeksy próbek załamków R (int, liczone od 0) w
  sygnale o częstotliwości `sampling_frequency` [Hz]. Moduł liczy
  `RR = diff(r_peaks) / fs · 1000` [ms].
* Alternatywnie `inputs.<krok>.rr_ms` (+ opcjonalnie `rr_t_s`): gotowe RR w ms,
  np. jeśli backend przygotuje osobny krok RR. Ma pierwszeństwo.
* Opcjonalnie `beat_labels`: etykiety uderzeń (np. z anotacji MIT-BIH), tyle
  elementów co `r_peaks`. Para jest NN tylko gdy oba uderzenia są prawidłowe.
* `method`: `lomb_scargle` (domyślna), `dft`, `welch`. Brak = domyślna.

## Parametry (`params`)

Nieznany parametr daje ostrzeżenie `UNKNOWN_PARAM`. Zły typ albo wartość daje
błąd `INVALID_PARAMS`.

| Parametr | Domyślnie | Znaczenie |
| --- | --- | --- |
| `rr_min_ms`, `rr_max_ms` | 300, 2000 | Zakres fizjologiczny RR (200–30 bpm). |
| `ectopic_threshold` | 0.20 | Odrzuć RR różniący się o więcej niż 20% od mediany lokalnej. |
| `median_window` | 11 | Liczba RR w oknie mediany lokalnej. |
| `correction` | `remove` | `remove` / `interpolate` / `none` (opis niżej). |
| `interp_fs_hz` | 4.0 | Próbkowanie tachogramu dla DFT i Welcha. |
| `detrend` | `linear` | `linear` / `constant` / `none` (średnia jest zawsze odejmowana). |
| `window` | `hann` | Okno DFT/Welch: `hann`, `hamming`, `blackman`, `boxcar`. |
| `welch_segment_s`, `welch_overlap` | 120, 0.5 | Długość segmentu Welcha [s] i zakładka. |
| `ls_oversampling` | 4.0 | Gęstość siatki Lomb–Scargle (krok = 1 / (4·T)). |
| `f_max_hz`, `max_psd_points` | 0.5, 1000 | Zakres i liczba punktów zwracanego widma (wykres). |
| `compare_methods` | `true` | Dodatkowo moce pasm wszystkimi metodami (`results.comparison`). |
| `max_artifact_percent` | 20 | Powyżej: ostrzeżenie `LOW_SIGNAL_QUALITY`. |
| `min_nn` | 3 | Mniej NN: błąd `TOO_FEW_NN`. |

Wartości domyślne metod są też wpisane w `backend/src/ecg_backend/modules.yaml`.

## Wynik (`results`)

```jsonc
{
  "method": "lomb_scargle", "params": {...pełne, użyte parametry...},
  "time_domain": {
    "n_nn", "mean_rr_ms", "median_rr_ms", "min_rr_ms", "max_rr_ms",
    "sdnn_ms", "rmssd_ms", "sdsd_ms", "nn50", "pnn50", "nn20", "pnn20",
    "mean_hr_bpm", "min_hr_bpm", "max_hr_bpm", "std_hr_bpm", "cvnn_pct",
    "sdann_ms", "sdnn_index_ms"            // null, jeśli < 2 pełne okna 5 min
  },
  "frequency_domain": {
    "method", "units": "ms^2", "duration_s", "resolution_hz",
    "vlf", "lf", "hf", "tp", "lf_hf", "lf_nu", "hf_nu",
    "vlf_pct", "lf_pct", "hf_pct", "lf_peak_hz", "hf_peak_hz",
    "bands": {"vlf": [0.0033, 0.04], "lf": [0.04, 0.15], "hf": [0.15, 0.4], "tp": [0.0033, 0.4]},
    "freqs": [...], "psd": [...]           // Hz, ms²/Hz – wykres widma
  },
  "comparison": {"dft": {...}, "lomb_scargle": {...}, "welch": {...}},
  "rr_ms": [...], "rr_t_s": [...], "nn_mask": [...],   // tachogram + które RR są NN
  "quality": {"n_rr", "n_nn", "n_rejected", "rejected_by_rule", "artifact_percent", "correction", "duration_s"},
  "units": {...}, "warnings": [{"code", "message"}], "input_source": "r_peaks", "elapsed_ms": 12.3
}
```

**Brak wartości to `null`, nigdy 0.** Ostrzeżenie oznacza, że wynik ma
ograniczenie. Błąd oznacza, że kroku nie dało się wykonać. Kontrakt nie ma
pola `warnings` na najwyższym poziomie, dlatego ostrzeżenia są w
`results.warnings`.

### Wskazówki dla frontendu (wizualizacje z instrukcji projektu)

* Tabela parametrów: `time_domain` + `frequency_domain` (bez `freqs`/`psd`).
* Tachogram: x = `rr_t_s`, y = `rr_ms`. Punkty z `nn_mask == false` oznaczyć jako artefakty.
* Widmo: x = `freqs`, y = `psd`. Pasma zacieniować według `bands`, a moce wpisać w legendę.
* Porównanie metod: `comparison`.

### Kody błędów (`status: "error"`) i ostrzeżeń

| Błąd | Kiedy |
| --- | --- |
| `INVALID_REQUEST` | JSON niezgodny z `ModuleRequest` |
| `MISSING_INPUT` | brak `inputs.R_PEAKS.r_peaks` i `rr_ms` |
| `INVALID_SAMPLING_FREQUENCY`, `INVALID_R_PEAKS`, `INVALID_RR`, `INVALID_LABELS` | złe dane |
| `TOO_FEW_PEAKS`, `TOO_FEW_RR`, `TOO_FEW_NN` | za mało danych |
| `UNKNOWN_METHOD`, `INVALID_PARAMS` | zła metoda lub parametry |
| `INTERNAL_ERROR` | nieoczekiwany wyjątek (zalogowany) |

| Ostrzeżenie | Kiedy |
| --- | --- |
| `SHORT_RECORDING` | zapis < 300 s (standard krótkoterminowy) |
| `TOO_SHORT_FOR_FREQUENCY` | < 60 s: cała analiza widmowa = null |
| `TOO_SHORT_FOR_LF`, `TOO_SHORT_FOR_VLF` | < 120 s: LF = null, < 300 s: VLF = null |
| `ARTIFACTS_CORRECTED`, `ARTIFACTS_NOT_CORRECTED` | wykryto artefakty |
| `LOW_SIGNAL_QUALITY` | odrzucono > `max_artifact_percent` RR |
| `UNSORTED_PEAKS`, `NON_INTEGER_PEAKS`, `UNKNOWN_PARAM` | dane poprawione lub pominięte |

API HTTP zwraca kod 200 (ok), 422 (błąd danych) albo 500 (`INTERNAL_ERROR`).

## Obliczenia

### RR i NN

1. `RR_i = (r_{i+1} − r_i) / fs · 1000` [ms]. Czas RR to chwila jego końca, `r_{i+1}/fs` [s].
2. Odrzucanie: (a) RR poza `[rr_min_ms, rr_max_ms]`; (b) |RR − mediana lokalna|
   > 20% mediany (pobudzenia przedwczesne, pominięte lub fałszywe załamki);
   (c) opcjonalnie etykiety uderzeń.
3. Korekcja:
   * `remove`: odrzucone RR są pomijane. Różnice kolejnych RR (RMSSD, pNN50)
     liczone są tylko z par sąsiednich NN, żeby łączenie nie tworzyło
     sztucznych skoków. Lomb–Scargle działa wprost na nierównych odstępach.
   * `interpolate`: odrzucone RR zastępuje interpolacja liniowa sąsiednich NN.
   * `none`: bez korekcji, do porównań.

### Parametry czasowe (Task Force 1996)

| Parametr | Wzór | Jednostka |
| --- | --- | --- |
| mean RR | (1/N) Σ NNᵢ | ms |
| SDNN | √( 1/(N−1) Σ (NNᵢ − mean)² ) | ms |
| RMSSD | √( (1/M) Σ (NNᵢ₊₁ − NNᵢ)² ) | ms |
| SDSD | odchylenie standardowe różnic (ddof = 1) | ms |
| NN50 / pNN50 | liczba / odsetek par z \|ΔNN\| > 50 ms | – / % |
| mean HR | 60000 / mean RR | bpm |
| CVNN | 100 · SDNN / mean RR | % |
| SDANN, SDNN index | SD średnich / średnia SD z pełnych okien 5 min | ms |

### Parametry częstotliwościowe

Pasma: VLF 0.0033–0.04 Hz, LF 0.04–0.15 Hz, HF 0.15–0.40 Hz, TP 0.0033–0.40 Hz.
Każda metoda zwraca jednostronną gęstość widmową mocy w ms²/Hz, dlatego
całka widma ≈ wariancja NN. Moc pasma to całka trapezowa z interpolacją na
krawędziach pasma.

* **DFT**: tachogram NN interpolowany funkcją sklejaną 3. stopnia do 4 Hz,
  usunięcie trendu liniowego, okno Hanna, FFT,
  `PSD_k = 2·|X_k|² / (fs·Σw²)`.
* **Lomb–Scargle**: periodogram Lomba (1976) z przesunięciem τ, liczony bez
  interpolacji na nierównomiernych czasach NN; `PSD = 2·P(f)·T/N`.
  Implementacja własna (numpy), zgodna z `scipy.signal.lombscargle` co do
  1e-8 (test `test_lomb_scargle_matches_scipy_implementation`).
* **Welch** (metoda dodatkowa): jak DFT, ale uśrednia periodogramy segmentów
  120 s z zakładką 50%. Ma mniejszą wariancję estymaty i gorszą rozdzielczość.
* LF/HF, LF nu = 100·LF/(LF+HF), HF nu = 100·HF/(LF+HF), szczyty LF i HF w Hz.
* Minimalne długości: HF ≥ 60 s, LF ≥ 120 s, VLF ≥ 300 s. Krótszy zapis daje
  wartość `null` i ostrzeżenie (zadanie HR-2-2).

## Uruchomienie

Z głównego folderu repo (po `uv sync --locked`):

```powershell
uv run pytest modules/HRV1/tests -q                        # testy (62)
uv run uvicorn modules.HRV1.api:app --port 8001            # API: http://localhost:8001/docs
curl.exe -s -X POST -H "Content-Type: application/json" -d "@modules/HRV1/example_request.json" http://localhost:8001/analyze
uv run celery -A modules.HRV1.celery_app worker -Q hrv1_queue --loglevel=info   # worker (wymaga Redis)
docker compose up --build -d                               # cała aplikacja; HRV1 = usługa module-hrv1
docker build -f modules/HRV1/Dockerfile -t hrv1:1.0.0 .    # obraz samodzielny
docker run --rm -p 8001:8000 hrv1:1.0.0
```

W Windows Celery potrzebuje opcji `--pool=solo`. Konfiguracja bez sekretów:
jedyna zmienna to `REDIS_URL` (worker) i opcjonalnie `LOG_LEVEL`.

## Testy

`modules/HRV1/tests`: 62 testy.

* `test_hrv1_rr.py`: przeliczenie indeksów przez fs, reguły artefaktów, trzy tryby korekcji, błędne dane.
* `test_hrv1_time_domain.py`: wartości policzone ręcznie, próg pNN50, `null` zamiast 0, zgodność z numpy.
* `test_hrv1_frequency_domain.py`: sinusy o znanej mocy (LF = A²/2), szczyty 0.1 i 0.25 Hz, TP ≈ wariancja, zgodność z scipy, krótkie zapisy.
* `test_hrv1_contract.py`: zgodność z `ModuleResponse`, czysty JSON, kody błędów, ostrzeżenia, parametry.
* `test_hrv1_api_and_worker.py`: endpointy HTTP, rejestracja `hrv1.analyze` na `hrv1_queue`, wykonanie zadania.
* `test_hrv1_integration.py`: syntetyczny EKG → (mock) preprocessing → (mock) R_PEAKS → HRV1 dla fs 250/360/500 Hz.

## Walidacja

Pełny raport jest w [`validation/results/validation_report.md`](validation/results/validation_report.md).
Uruchomienie: `uv run python -m modules.HRV1.validation.run_validation --download data`,
potem `uv run python -m modules.HRV1.validation.run_validation --mitdb-dir data/mitdb --nsrdb-dir data/nsrdb`
(około 5 minut).

Najważniejsze wyniki (wersja 1.0.0):

* **Sygnały o znanym widmie (E1):** mediana błędu LF ≤ 0.9%, HF ≤ 2.5%,
  LF/HF ≤ 2.6% dla wszystkich metod przy zapisach 150–600 s.
* **MIT-BIH Arrhythmia (E2):** przeanalizowano 46 z 48 rekordów z anotacjami
  referencyjnymi. Rekordy 107 i 232 zostały poprawnie odrzucone kodem
  `TOO_FEW_NN`, bo nie mają prawidłowych par NN (107 ma rytm stymulowany,
  w 232 przeważają pobudzenia przedsionkowe A z długimi pauzami). W rekordach z ≤ 5%
  artefaktów różnica HF między metodami wynosi 2.5–4.4%, a LF/HF 15–20%.
* **Detektor → HRV1 vs anotacje (E3):** na rekordach z detekcją ≥ 99%
  (zastępczy detektor, do czasu wyników R_PEAKS) mediana błędu wynosi:
  mean RR 0.07%, SDNN 5.9%, RMSSD 6.4%, LF 7.4%, HF 6.7%. Bez korekcji
  artefaktów błąd SDNN to 109%, a RMSSD 296%.
* **Artefakty (E4):** 1% pominiętych załamków bez korekcji zawyża RMSSD
  o 340% i HF o 1113%. Z korekcją `remove` błąd spada do 0.4% i 12%, z
  `interpolate` do 0.2% i 4%. Jitter detekcji 5 ms zwiększa RMSSD o 12%,
  a pNN50 o 40%. Korekcja tu nie pomaga, bo to nie są odrzucane artefakty,
  tylko precyzja detektora.
* **Stabilność (E5):** VLF/LF są poprawnie `null` dla okien 1–2 min.
  Bland–Altman LF/HF (okna 5 min) dla DFT i Welcha względem Lomb–Scargle:
  średni iloraz 0.99–1.00, 95% LoA ≈ 0.5–2.0. Czas obliczeń dla 30 min:
  DFT/Welch < 0.01 s, Lomb–Scargle 0.6 s. Dla 24 h Lomb–Scargle trwa 27 s
  (limit kroku to 60 s).
* **Niezależny kontener:** obraz `modules/HRV1/Dockerfile` zbudowany i
  sprawdzony (`/health`, `/analyze`, kod 422 dla złych danych, healthcheck,
  użytkownik bez uprawnień root). Ten sam obraz działał jako worker Celery z
  Redis (`hrv1.analyze` na `hrv1_queue`).

## Ograniczenia

* Moduł nie widzi EKG. Jakość wyniku zależy od R_PEAKS. Jitter detekcji
  ≥ 5 ms wyraźnie zawyża RMSSD i pNN50 (E4).
* Reguła 20% nie odróżnia arytmii zatokowej o dużej amplitudzie od pobudzeń
  ektopowych. Przy silnej niemiarowości warto porównać wynik z `correction: none`.
* `remove` lepiej sprawdza się w rekordach z długimi epizodami arytmii (E3).
  `interpolate` daje mniejszy błąd widma przy pojedynczych artefaktach (E4).
  Domyślnie wybrano `remove` jako bezpieczniejsze dla danych MIT-BIH.
* Lomb–Scargle przy wolnym rytmie (< 55 bpm) zawyża moc blisko 0.4 Hz,
  bo średnia częstość uderzeń zbliża się do 2 × 0.4 Hz (rekord 117 w E2).
* Zapis < 5 min: wartości porównuj tylko między zapisami tej samej długości.
  VLF z zapisów krótkoterminowych ma ograniczoną interpretację (Task Force).

## Źródła

* Task Force of the ESC and NASPE. Heart rate variability: standards of measurement,
  physiological interpretation and clinical use. *Circulation* 1996;93:1043–1065.
* Lomb NR. Least-squares frequency analysis of unequally spaced data. *Astrophys Space Sci* 1976;39:447–462.
* Scargle JD. Studies in astronomical time series analysis II. *ApJ* 1982;263:835–853.
* Welch PD. The use of FFT for the estimation of power spectra. *IEEE Trans Audio Electroacoust* 1967;15:70–73.
* Clifford GD, Tarassenko L. Quantifying errors in spectral estimates of HRV due to beat replacement
  and resampling. *IEEE Trans Biomed Eng* 2005;52:630–638.
* Moody GB, Mark RG. The impact of the MIT-BIH Arrhythmia Database. *IEEE EMB Mag* 2001;20:45–50.
* Goldberger AL i in. PhysioBank, PhysioToolkit, and PhysioNet. *Circulation* 2000;101:e215–e220.
  Dane: MIT-BIH Arrhythmia DB i MIT-BIH Normal Sinus Rhythm DB (PhysioNet, ODC-By).
