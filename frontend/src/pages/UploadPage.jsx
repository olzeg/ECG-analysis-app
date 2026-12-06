import { useEffect, useState } from "react";
import ErrorBox from "../components/ErrorBox.jsx";
import EcgChart from "../components/EcgChart.jsx";
import { getSignals, uploadSignal } from "../api.js";
import { formatDate, formatDuration } from "../utils.js";

export default function UploadPage(props) {
  const [files, setFiles] = useState([]);
  const [samplingFrequency, setSamplingFrequency] = useState("360");
  const [source, setSource] = useState("MIT-BIH");
  const [name, setName] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState(null);
  const [uploaded, setUploaded] = useState(null);

  const [signals, setSignals] = useState([]);
  const [listError, setListError] = useState(null);

  let hasCsv = false;
  for (let i = 0; i < files.length; i++) {
    if (files[i].name.toLowerCase().endsWith(".csv")) hasCsv = true;
  }

  function loadSignals() {
    setListError(null);
    getSignals()
      .then(function (data) {
        setSignals(data.items);
      })
      .catch(function (e) {
        setListError(e);
      });
  }

  useEffect(loadSignals, []);

  function handleSubmit(event) {
    event.preventDefault();
    if (files.length === 0) {
      setError("Wybierz plik CSV albo pliki rekordu (.hea + .dat).");
      return;
    }
    setUploading(true);
    setError(null);
    setUploaded(null);
    uploadSignal(files, hasCsv ? samplingFrequency : null, source, name)
      .then(function (signal) {
        setUploaded(signal);
        props.onSignalSelected(signal.id);
        loadSignals();
      })
      .catch(function (e) {
        setError(e);
      })
      .finally(function () {
        setUploading(false);
      });
  }

  return (
    <div>
      <div className="card">
        <h2>Wczytanie sygnału EKG</h2>
        <p className="muted">
          Obsługiwane formaty: plik <strong>CSV</strong>
          albo rekord <strong>MIT-BIH / WFDB</strong>: pliki <code>.hea</code> + <code>.dat</code>, opcjonalnie <code>.atr</code> z anotacjami.
        </p>
        <form onSubmit={handleSubmit} className="form">
          <label>
            Pliki
            <input type="file" multiple accept=".csv,.hea,.dat,.atr"
              onChange={(e) => setFiles(Array.from(e.target.files))} />
          </label>
          {files.length > 0 && (
            <div className="muted small">Wybrano: {files.map((f) => f.name).join(", ")}</div>
          )}
          <div className="form-row">
            {hasCsv && (
              <label>
                Częstotliwość próbkowania [Hz]
                <input type="number" min="1" step="any" value={samplingFrequency}
                  onChange={(e) => setSamplingFrequency(e.target.value)} required />
              </label>
            )}
            <label>
              Źródło
              <input type="text" value={source} onChange={(e) => setSource(e.target.value)} maxLength={100} />
            </label>
            <label>
              Nazwa (opcjonalnie)
              <input type="text" value={name} onChange={(e) => setName(e.target.value)} maxLength={255} placeholder="np. Rekord 100" />
            </label>
          </div>
          <div>
            <button type="submit" className="btn btn-primary" disabled={uploading}>
              {uploading ? "Wysyłanie…" : "Wczytaj sygnał"}
            </button>
          </div>
        </form>
        <ErrorBox error={error} />
      </div>

      {uploaded && (
        <div className="card">
          <div className="card-header">
            <h3>Wczytano: {uploaded.name}</h3>
            <button className="btn btn-primary" onClick={() => props.onGoToAnalysis(uploaded.id)}>Przejdź do analizy →</button>
          </div>
          <SignalInfo signal={uploaded} />
          <h4>Podgląd (odprowadzenie {uploaded.channel_names[0] || "1"})</h4>
          <EcgChart signal={uploaded} channel={0} />
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <h3>Wczytane sygnały</h3>
          <button className="btn btn-small" onClick={loadSignals}>Odśwież</button>
        </div>
        <ErrorBox error={listError} />
        {signals.length === 0 && !listError ? (
          <p className="muted">Brak wczytanych sygnałów.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Nazwa</th>
                <th>Źródło</th>
                <th>Format</th>
                <th>fs [Hz]</th>
                <th>Czas trwania</th>
                <th>Kanały</th>
                <th>Anotacje</th>
                <th>Dodano</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {signals.map((s) => (
                <tr key={s.id}>
                  <td>{s.name}</td>
                  <td>{s.source || "—"}</td>
                  <td>{s.file_format}</td>
                  <td className="num">{s.sampling_frequency}</td>
                  <td>{formatDuration(s.duration_s)}</td>
                  <td>{s.channel_names.join(", ")}</td>
                  <td>{s.has_annotations ? s.n_annotations : "—"}</td>
                  <td>{formatDate(s.created_at)}</td>
                  <td><button className="btn btn-small" onClick={() => props.onGoToAnalysis(s.id)}>Analizuj</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export function SignalInfo(props) {
  const s = props.signal;
  return (
    <div className="stats-row">
      <div className="stat"><div className="stat-value">{s.sampling_frequency} Hz</div><div className="stat-label">częstotliwość</div></div>
      <div className="stat"><div className="stat-value">{s.n_samples.toLocaleString("pl-PL")}</div><div className="stat-label">ilość próbek</div></div>
      <div className="stat"><div className="stat-value">{formatDuration(s.duration_s)}</div><div className="stat-label">czas trwania</div></div>
      <div className="stat"><div className="stat-value">{s.channel_names.join(" / ")}</div><div className="stat-label">odprowadzenia</div></div>
      <div className="stat"><div className="stat-value">{s.has_annotations ? s.n_annotations : "brak"}</div><div className="stat-label">anotacji</div></div>
    </div>
  );
}
