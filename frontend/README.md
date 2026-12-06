# Frontend – platforma analizy EKG

Budowany w React + Plotly


## Dostępne widoki

1. **Wczytanie sygnału** – upload CSV albo rekordu z bazy MIT-BIH. Możliwość wyboru sygnału do analizy z dostępnych już (wcześniej wczytanych) sygnałów
2. **Analiza i wyniki** – wybór sygnału, odpowiedniego odprowadzenia, modułów (jeden lub kilka na raz), metod i parametrów
   status kroków (odpytywanie co 1,5 s), wykres EKG (może być z nakładkami) + wyniki modułów
3. **Historia** – lista analiz z filtrem sygnału i statusu, otwarcie zapisanej analizy

Wykres EKG: powiększanie, przesuwanie, zaznaczanie fragmentu (statystyki zaznaczenia), nakładanie sygnału po filtracji,
załamków R, punktów WAVES i anotacji referencyjnych. Pobierany jest tylko widoczny fragment sygnału


## Uruchomienie lokalne

Wymagany Node.js 20+.

```
cd frontend
npm install
npm run dev
```
docker compose up --build frontend

http://localhost:3000
(uruchomienie backendu we własnym zakresie)


## Budowanie

npm run build


## Struktura

```
src/
  api.js                 wszystkie zapytania do backendu
  utils.js               formatowanie i proste obliczenia
  App.jsx                nagłówek, zakładki, wspólny stan (sygnał, analiza)
  pages/                 UploadPage, AnalysisPage, HistoryPage
  components/
    Plot.jsx             cienki wrapper na Plotly
    EcgChart.jsx         wykres EKG z nakładkami wyników
    ModuleResults.jsx    widoki wyników modułów (R_PEAKS, WAVES, HRV1, HRV2, …)
    StatusBadge.jsx, ErrorBox.jsx
```
