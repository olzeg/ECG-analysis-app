import { useState } from "react";
import UploadPage from "./pages/UploadPage.jsx";
import AnalysisPage from "./pages/AnalysisPage.jsx";
import HistoryPage from "./pages/HistoryPage.jsx";

const TABS = [
  { id: "upload", label: "1. Wczytanie sygnału" },
  { id: "analysis", label: "2. Analiza i wyniki" },
  { id: "history", label: "3. Historia" },
];

export default function App() {
  const [page, setPage] = useState("upload");
  const [signalId, setSignalId] = useState(null);
  const [analysisId, setAnalysisId] = useState(null);

  function goToAnalysis(id) {
    if (id !== signalId) setAnalysisId(null);
    setSignalId(id);
    setPage("analysis");
  }

  function openAnalysis(analysis) {
    setSignalId(analysis.signal_id);
    setAnalysisId(analysis.id);
    setPage("analysis");
  }

  return (
    <div className="app">
      <header className="header">
        <div className="container header-inner">
          <div>
            <h1>Analiza EKG</h1>
            <div className="subtitle">ECG_PREPROCESSING · R_PEAKS · WAVES · HRV1</div>
          </div>
          <nav className="tabs">
            {TABS.map((tab) => (
              <button key={tab.id} className={"tab" + (page === tab.id ? " active" : "")} onClick={() => setPage(tab.id)}>
                {tab.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="container">
        {page === "upload" && <UploadPage onSignalSelected={setSignalId} onGoToAnalysis={goToAnalysis} />}
        {page === "analysis" && (
          <AnalysisPage
            signalId={signalId}
            analysisId={analysisId}
            onSignalChange={setSignalId}
            onAnalysisChange={setAnalysisId}
          />
        )}
        {page === "history" && <HistoryPage onOpen={openAnalysis} />}
      </main>

      <footer className="footer container muted small">Platforma analizy EKG || dane: MIT-BIH Arrhythmia Database</footer>
    </div>
  );
}
