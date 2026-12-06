import { useEffect, useState } from "react";
import ErrorBox from "../components/ErrorBox.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { getAnalyses, getSignals } from "../api.js";
import { formatDate } from "../utils.js";

export default function HistoryPage(props) {
  const [analyses, setAnalyses] = useState([]);
  const [total, setTotal] = useState(0);
  const [signals, setSignals] = useState([]);
  const [signalFilter, setSignalFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    getSignals()
      .then(function (data) {
        setSignals(data.items);
      })
      .catch(function () {
        setSignals([]);
      });
  }, []);

  function load() {
    setLoading(true);
    setError(null);
    getAnalyses(signalFilter, statusFilter)
      .then(function (data) {
        setAnalyses(data.items);
        setTotal(data.total);
      })
      .catch(function (e) {
        setError(e);
      })
      .finally(function () {
        setLoading(false);
      });
  }

  useEffect(load, [signalFilter, statusFilter]);

  function signalName(id) {
    for (let i = 0; i < signals.length; i++) {
      if (signals[i].id === id) return signals[i].name;
    }
    return id.slice(0, 8) + "…";
  }

  function channelName(signalId, channel) {
    for (let i = 0; i < signals.length; i++) {
      if (signals[i].id === signalId) return signals[i].channel_names[channel] || channel;
    }
    return channel;
  }

  return (
    <div className="card">
      <div className="card-header">
        <h2>Historia analiz</h2>
        <button className="btn btn-small" onClick={load} disabled={loading}>{loading ? "Wczytywanie…" : "Odśwież"}</button>
      </div>
      <div className="form-row">
        <label>
          Sygnał
          <select value={signalFilter} onChange={(e) => setSignalFilter(e.target.value)}>
            <option value="">wszystkie</option>
            {signals.map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </select>
        </label>
        <label>
          Status
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">wszystkie</option>
            <option value="PENDING">Oczekuje</option>
            <option value="RUNNING">Trwa</option>
            <option value="DONE">Zakończona</option>
            <option value="PARTIAL">Częściowo</option>
            <option value="FAILED">Błąd</option>
          </select>
        </label>
      </div>

      <ErrorBox error={error} />

      {analyses.length === 0 && !loading && !error ? (
        <p className="muted">Brak zapisanych analiz.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Zlecono</th>
              <th>Sygnał</th>
              <th>Odprowadzenie</th>
              <th>Moduły</th>
              <th>Status</th>
              <th>Zakończono</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {analyses.map((a) => (
              <tr key={a.id}>
                <td>{formatDate(a.created_at)}</td>
                <td>{signalName(a.signal_id)}</td>
                <td>{channelName(a.signal_id, a.channel)}</td>
                <td>{a.modules.join(", ")}</td>
                <td><StatusBadge status={a.status} /></td>
                <td>{formatDate(a.finished_at)}</td>
                <td><button className="btn btn-small" onClick={() => props.onOpen(a)}>Otwórz</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {total > analyses.length && <p className="muted small">Pokazano {analyses.length} z {total} analiz.</p>}
    </div>
  );
}
