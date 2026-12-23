// wybór metody i odpowiednich parametrów modułów:
// backend określa, co można wybrac i jakie są wartości domyślne
// frontend pokazuje formularz i wysyła wybrane opcje do backendu, który wykonuje analizę


import { useEffect, useState } from "react";
import ErrorBox from "../components/ErrorBox.jsx";
import EcgChart from "../components/EcgChart.jsx";
import ModuleResults from "../components/ModuleResults.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { SignalInfo } from "./UploadPage.jsx";
import { isFinalAnalysisStatus } from "../analysisStatus.js";
import {
  getAnalysis,
  getAnalysisResults,
  getModules,
  getSignal,
  getSignals,
  newIdempotencyKey,
  startAnalysis,
} from "../api.js";
import { formatDate } from "../utils.js";

const POLL_INTERVAL_MS = 1500;

export default function AnalysisPage(props) {
  const signalId = props.signalId;
  const analysisId = props.analysisId;

  const [signals, setSignals] = useState([]);
  const [signal, setSignal] = useState(null);
  const [channel, setChannel] = useState(0);

  const [modules, setModules] = useState([]);
  const [config, setConfig] = useState({});

  const [analysis, setAnalysis] = useState(null);
  const [results, setResults] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    getSignals()
      .then(function (data) {
        setSignals(data.items);
      })
      .catch(function (e) {
        setError(e);
      });
    getModules() // wartości domyślne i dostępne metody dla każdego modułu, żeby frontend mógł wygenerować formularz
      .then(function (list) {
        setModules(list);
        const initial = {};
        for (let i = 0; i < list.length; i++) {
          const m = list[i];
          const method = m.default_method || (m.methods[0] ? m.methods[0].name : null);
          initial[m.name] = { selected: false, method: method, params: defaultParams(m, method) };
        }
        setConfig(initial);
      })
      .catch(function (e) {
        setError(e);
      });
  }, []);

  useEffect(() => {
    if (!signalId) {
      setSignal(null);
      return;
    }
    let cancelled = false;
    getSignal(signalId)
      .then(function (data) {
        if (!cancelled) setSignal(data);
      })
      .catch(function (e) {
        if (!cancelled) setError(e);
      });
    return function () {
      cancelled = true;
    };
  }, [signalId]);

  useEffect(() => {
    setAnalysis(null);
    setResults(null);
    if (!analysisId) return;
    let stopped = false;
    let timer = null;

    function check() {
      getAnalysis(analysisId)
        .then(function (a) {
          if (stopped) return;
          setAnalysis(a);
          if (a.signal_id !== signalId) props.onSignalChange(a.signal_id);
          setChannel(a.channel);
          if (isFinalAnalysisStatus(a.status)) {
            return getAnalysisResults(analysisId).then(function (r) {
              if (!stopped) setResults(r);
            });
          }
          timer = setTimeout(check, POLL_INTERVAL_MS);
        })
        .catch(function (e) {
          if (!stopped) setError(e);
        });
    }

    check();
    return function () {
      stopped = true;
      clearTimeout(timer);
    };
  }, [analysisId]);

  function defaultParams(module, methodName) {
    for (let i = 0; i < module.methods.length; i++) {
      if (module.methods[i].name === methodName) return Object.assign({}, module.methods[i].default_params);
    }
    return {};
  }

  function updateModule(name, changes) {
    const next = Object.assign({}, config);
    next[name] = Object.assign({}, config[name], changes);
    setConfig(next);
  }

  function updateParam(name, key, value) {
    const params = Object.assign({}, config[name].params);
    params[key] = value;
    updateModule(name, { params: params });
  }

  function handleSignalChange(id) {
    props.onAnalysisChange(null);
    props.onSignalChange(id);
    setChannel(0);
  }

  function handleAnalyze() {
    const selected = [];
    for (let i = 0; i < modules.length; i++) {
      const c = config[modules[i].name];
      if (c && c.selected) {
        selected.push({ name: modules[i].name, method: c.method, params: c.params });
      }
    }
    if (selected.length === 0) {
      setError("Wybierz co najmniej jeden moduł.");
      return;
    }
    setSubmitting(true);
    setError(null);
    startAnalysis({ signal_id: signalId, channel: channel, modules: selected }, newIdempotencyKey())
      .then(function (a) {
        props.onAnalysisChange(a.id);
      })
      .catch(function (e) {
        setError(e);
      })
      .finally(function () {
        setSubmitting(false);
      });
  }

  const running = analysis && !isFinalAnalysisStatus(analysis.status);

  return (
    <div>
      <div className="card">
        <h2>Analiza sygnału</h2>
        <div className="form-row">
          <label>
            Sygnał
            <select value={signalId || ""} onChange={(e) => handleSignalChange(e.target.value)}>
              <option value="">Wybierz sygnał :D</option>
              {signals.map((s) => (
                <option key={s.id} value={s.id}>{s.name} ({s.source || s.file_format})</option>
              ))}
            </select>
          </label>
          {signal && (
            <label>
              Odprowadzenie
              <select value={channel} onChange={(e) => setChannel(Number(e.target.value))} disabled={!!analysis}>
                {signal.channel_names.map((ch, i) => (
                  <option key={i} value={i}>{ch}</option>
                ))}
              </select>
            </label>
          )}
        </div>
        {signal && <SignalInfo signal={signal} />}
        {!signalId && <p className="muted">Wybierz sygnał z listy albo wczytaj nowy w zakładce „Wczytanie sygnału”.</p>}
      </div>

      {signal && !analysis && (
        <div className="card">
          <h3>Moduły analityczne</h3>
          <p className="muted small">Brakujące zależności (np. R_PEAKS dla HRV1) backend doda automatycznie.</p>
          <div className="module-list">
            {modules.map((m) => {
              const c = config[m.name];
              if (!c) return null;
              return (
                <div key={m.name} className={"module-item" + (c.selected ? " selected" : "")}>
                  <label className="check module-title">
                    <input type="checkbox" checked={c.selected} onChange={(e) => updateModule(m.name, { selected: e.target.checked })} />
                    <strong>{m.name}</strong>
                  </label>
                  <div className="muted small">{m.description}</div>
                  {m.depends_on.length > 0 && <div className="muted small">Wymaga: {m.depends_on.join(", ")}</div>}
                  {c.selected && (
                    <div className="module-options">
                      <label>
                        Metoda
                        <select value={c.method || ""}
                          onChange={(e) => updateModule(m.name, { method: e.target.value, params: defaultParams(m, e.target.value) })}>
                          {m.methods.map((method) => (
                            <option key={method.name} value={method.name}>{method.name}</option>
                          ))}
                        </select>
                      </label>
                      {Object.keys(c.params).map((key) => ( // dla każdego parametru modułu generujemy odpowiednie pole formularza
                        <ParamInput key={key} name={key} value={c.params[key]} onChange={(v) => updateParam(m.name, key, v)} />
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          <button className="btn btn-primary" onClick={handleAnalyze} disabled={submitting}>
            {submitting ? "Wysyłanie…" : "Analizuj"}
          </button>
        </div>
      )}

      <ErrorBox error={error} />

      {analysis && (
        <div className="card">
          <div className="card-header">
            <h3>Status analizy <StatusBadge status={analysis.status} /></h3>
            <button className="btn" onClick={() => props.onAnalysisChange(null)} disabled={running}>Nowa analiza</button>
          </div>
          <p className="muted small">
            ID: {analysis.id} · zlecono: {formatDate(analysis.created_at)} · zakończono: {formatDate(analysis.finished_at)}
          </p>
          {running && <div className="progress"><div className="progress-bar" /></div>}
          {analysis.status === "PARTIAL" && (
            <div className="alert alert-warning">Część modułów zakończyła się błędem – poniżej wyniki tych, które się udały.</div>
          )}
          {analysis.error && (
            <div className="alert alert-error"><strong>{analysis.error.code}:</strong> {analysis.error.message}</div>
          )}
          <table className="table">
            <thead>
              <tr>
                <th>Moduł</th>
                <th>Metoda</th>
                <th>Status</th>
                <th>Czas [ms]</th>
                <th>Wersja</th>
                <th>Uwagi</th>
              </tr>
            </thead>
            <tbody>
              {analysis.steps.map((step) => (
                <tr key={step.id}>
                  <td>{step.module}{!step.requested && <span className="muted small"> (zależność)</span>}</td>
                  <td>{step.method || "—"}</td>
                  <td><StatusBadge status={step.status} /></td>
                  <td className="num">{step.duration_ms === null ? "—" : step.duration_ms}</td>
                  <td>{step.module_version || "—"}</td>
                  <td>
                    {step.error ? <span className="text-error">{step.error.message || step.error.code}</span> : step.reused ? "wynik ponownie użyty" : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {signal && (
        <div className="card">
          <h3>Wykres EKG – {signal.channel_names[channel] || "kanał " + (channel + 1)}</h3>
          <EcgChart
            signal={signal}
            channel={channel}
            analysisId={results ? results.analysis_id : null}
            results={results ? results.results : null}
          />
        </div>
      )}

      {results && <ModuleResults results={results} fs={signal ? signal.sampling_frequency : 360} />}
    </div>
  );
}

function ParamInput(props) { // generuje odpowiednie pole formularza w zależności od typu parametru (boolean, number, string)
  const value = props.value;
  if (typeof value === "boolean") {
    return (
      <label className="check">
        <input type="checkbox" checked={value} onChange={(e) => props.onChange(e.target.checked)} /> {props.name}
      </label>
    );
  }
  if (typeof value === "number" || value === null) {
    return (
      <label>
        {props.name}
        <input type="number" step="any" value={value === null ? "" : value} onChange={(e) => props.onChange(e.target.value === "" ? null : Number(e.target.value))} />
      </label>
    );
  }
  return (
    <label>
      {props.name}
      <input type="text" value={String(value)} onChange={(e) => props.onChange(e.target.value)} />
    </label>
  );
}
