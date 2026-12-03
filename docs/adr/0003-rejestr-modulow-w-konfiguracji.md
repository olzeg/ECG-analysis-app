# ADR 0003: Rejestr modułów w konfiguracji

**Status:** przyjęta

## Decyzja
Moduły, ich zadania, kolejki, timeouty, zależności, źródło sygnału i metody z
parametrami domyślnymi są opisane w `backend/src/ecg_backend/modules.yaml`.
Orkiestrator rozwija zależności i kolejność (sortowanie topologiczne) z rejestru.

## Konsekwencje
Dodanie modułu (np. HRV2, jeśli powstanie) = wpis w rejestrze + usługa w compose,
bez zmian w kodzie orkiestratora. `GET /api/v1/modules` pokazuje frontendowi metody
i parametry, więc UI też nie wymaga zmian w kodzie.
