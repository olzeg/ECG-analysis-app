# ADR 0005: Wspólny format błędów, idempotencja, ponowne użycie wyników

**Status:** przyjęta

## Decyzja
* Każdy błąd API: `{"error": {"code", "message", "details", "request_id"}}` - stały
  `code` do obsługi we frontendzie i testach QA.
* `POST /api/v1/analyses` przyjmuje `Idempotency-Key`; ten sam klucz i treść zwraca
  istniejącą analizę, ten sam klucz z inną treścią - 409.
* Hash wejścia kroku = sygnał (sha256) + kanał + moduł + metoda + parametry + hashe
  kroków poprzednich. Identyczny hash przy tej samej (najnowszej) wersji modułu =
  kopiowanie gotowego wyniku zamiast liczenia.

## Konsekwencje
Retry jest bezpieczny, bo moduły to czyste obliczenia. Wynik po zmianie wersji modułu
jest liczony od nowa.
