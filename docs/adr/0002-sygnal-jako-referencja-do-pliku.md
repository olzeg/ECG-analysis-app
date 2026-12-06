# ADR 0002: Sygnał przekazywany jako referencja do pliku

**Status:** przyjęta

## Kontekst
Rekord MIT-BIH to ~650 tys. próbek × 2 kanały; w JSON kilkanaście MB na wywołanie.
Redis nie nadaje się do przesyłania takich wiadomości.

## Decyzja
Backend zapisuje sygnał jako `.npy` na współdzielonym wolumenie (`DATA_DIR`; lokalnie
`shared_data`, w Azure - Azure Files). Wiadomość zawiera tylko `signal_ref`. Duże wyniki
(przefiltrowany sygnał) moduły zapisują pod `output_prefix` i zwracają referencję.
Oryginalne pliki można dodatkowo archiwizować w Azure Blob Storage.

## Konsekwencje
Małe wiadomości, szybkie kolejki. Wszystkie kontenery muszą montować ten sam wolumen.
Ścieżki są względne i walidowane (brak wyjścia poza `DATA_DIR`).
