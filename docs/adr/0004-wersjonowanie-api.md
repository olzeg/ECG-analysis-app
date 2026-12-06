# ADR 0004: Wersjonowanie API prefiksem ścieżki

**Status:** przyjęta

## Decyzja
Wszystkie endpointy biznesowe są pod `/api/v1`. Sondy (`/health`, `/ready`, `/version`)
są poza wersją. Niekompatybilne zmiany trafią do `/api/v2`, a v1 zostanie utrzymane
przez okres przejściowy. Wersje modułów i parametry są zapisywane przy każdym wyniku
(`module_results.module_version`), co daje wersjonowanie wyników.
