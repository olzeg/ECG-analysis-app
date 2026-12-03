# ADR 0001: Backend jako API + worker orkiestratora (Celery)

**Status:** przyjęta · **Autor:** Backend/API

## Kontekst
Analiza długiego EKG trwa od sekund do minut. DevOps wybrał Celery + Redis, a moduły
są workerami Celery na osobnych kolejkach. Wymagania na 5.0: asynchroniczność, kolejka,
retry/timeout, odporność na awarie.

## Decyzja
Dwa procesy z tego samego obrazu: API (FastAPI) tylko zapisuje analizę i wrzuca
`backend.run_analysis` na `backend_queue`; worker orkiestratora wykonuje kroki,
wywołując moduły `send_task` i czekając na wynik z timeoutem. `acks_late` +
`reject_on_worker_lost` + pomijanie zakończonych kroków = bezpieczne ponowne dostarczenie.

## Alternatywy
* BackgroundTasks w API - zadanie ginie przy restarcie, brak skalowania. Zostawione
  tylko jako tryb `inline` do developmentu.
* Łańcuch Celery `chain()` między modułami - statusy kroków musiałyby zapisywać moduły
  (nie mają dostępu do bazy); trudniejsze SKIPPED/PARTIAL.
* HTTP do modułów + Azure Storage Queue (pierwotny plan) - niezgodne z ustaloną
  infrastrukturą zespołu.

## Konsekwencje
Worker skaluje się niezależnie (KEDA na długość kolejki w Azure Container Apps).
Wątek workera jest zajęty na czas analizy - liczba równoległych analiz = concurrency × repliki.
