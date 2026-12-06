import { useMemo } from "react";
import Plot from "./Plot.jsx";
import StatusBadge from "./StatusBadge.jsx";
import { formatNumber } from "../utils.js";

const LABELS = {
  mean_rr_ms: "Średni RR [ms]",
  sdnn_ms: "SDNN [ms]",
  rmssd_ms: "RMSSD [ms]",
  pnn50: "pNN50 [%]",
  mean_hr_bpm: "Średnie HR [bpm]",
  sdann_ms: "SDANN [ms]",
  sdnn_index_ms: "SDNN index [ms]",
  sdsd_ms: "SDSD [ms]",
  vlf: "VLF", lf: "LF", hf: "HF", lf_hf: "LF/HF", total_power: "Moc całkowita",
  tinn_ms: "TINN [ms]",
  triangular_index: "Indeks trójkątny",
  sd1_ms: "SD1 [ms]",
  sd2_ms: "SD2 [ms]",
  sd1: "SD1", sd2: "SD2",
  alpha1: "DFA α1", alpha2: "DFA α2",
  count: "Liczba",
  n_samples: "Liczba próbek",
};

const MODULE_TITLES = {
  ECG_PREPROCESSING: "ECG_PREPROCESSING – filtracja sygnału",
  R_PEAKS: "R_PEAKS – detekcja załamków R",
  WAVES: "WAVES – detekcja fal P, QRS, T",
  HRV1: "HRV1 – analiza czasowa i częstotliwościowa",
};

const MODULE_ORDER = ["ECG_PREPROCESSING", "R_PEAKS", "WAVES", "HRV1"];

function scalarRows(object, prefix) {
  const rows = [];
  if (!object) return rows;
  for (const key in object) {
    const value = object[key];
    const name = prefix ? prefix + "." + key : key;
    if (key === "signal_ref" || key === "method") continue;
    if (value === null || typeof value === "number" || typeof value === "string" || typeof value === "boolean") {
      rows.push({ key: name, label: LABELS[key] || name, value: value });
    } else if (Array.isArray(value)) {
      rows.push({ key: name, label: LABELS[key] || name, value: "[" + value.length + " wartości]" });
    } else if (typeof value === "object" && !prefix) {
      const inner = scalarRows(value, name);
      for (let i = 0; i < inner.length; i++) rows.push(inner[i]);
    }
  }
  return rows;
}

function ValueTable(props) {
  if (props.rows.length === 0) return <p className="muted">Brak wartości liczbowych.</p>;
  return (
    <table className="table table-compact">
      <tbody>
        {props.rows.map((row) => (
          <tr key={row.key}>
            <td>{row.label}</td>
            <td className="num">
              {row.value === null ? <span className="muted">brak</span> : typeof row.value === "number" ? formatNumber(row.value, 3) : String(row.value)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function getRR(results, fs) {
  const hrv1 = results.HRV1 && results.HRV1.results;
  if (hrv1 && Array.isArray(hrv1.rr_ms)) return hrv1.rr_ms;
  const peaks = results.R_PEAKS && results.R_PEAKS.results ? results.R_PEAKS.results.r_peaks : null;
  if (!peaks || peaks.length < 2) return [];
  const rr = [];
  for (let i = 1; i < peaks.length; i++) rr.push(((peaks[i] - peaks[i - 1]) / fs) * 1000);
  return rr;
}

function PreprocessingView(props) {
  return (
    <div>
      <p className="muted">Przefiltrowany sygnał jest nałożony na wykres EKG</p>
      <ValueTable rows={scalarRows(props.step.results)} />
    </div>
  );
}

function RPeaksView(props) {
  const peaks = props.step.results.r_peaks || [];
  const rr = getRR({ R_PEAKS: props.step }, props.fs);
  const tachogram = useMemo(() => {
    const x = [];
    for (let i = 1; i < peaks.length; i++) x.push(peaks[i] / props.fs);
    return [{ x: x, y: rr, type: "scattergl", mode: "lines+markers", marker: { size: 3 }, line: { color: "#ff4f31" }, name: "RR" }];
  }, [peaks, rr, props.fs]);
  let meanHr = null;
  if (rr.length > 0) {
    let sum = 0;
    for (let i = 0; i < rr.length; i++) sum += rr[i];
    meanHr = 60000 / (sum / rr.length);
  }
  return (
    <div>
      <div className="stats-row">
        <div className="stat"><div className="stat-value">{peaks.length}</div><div className="stat-label">wykrytych załamków R</div></div>
        <div className="stat"><div className="stat-value">{formatNumber(meanHr, 1)}</div><div className="stat-label">średnie HR [bpm]</div></div>
      </div>
      <h4>Tachogram RR</h4>
      <Plot data={tachogram} height={260}
        layout={{ xaxis: { title: { text: "Czas [s]" } }, yaxis: { title: { text: "RR [ms]" } }, showlegend: false }} />
    </div>
  );
}

function Hrv1View(props) {
  const results = props.step.results;
  const rr = results.rr_ms || [];
  const psd = results.psd || results.spectrum || null;
  const tachogram = useMemo(() => {
    const x = [];
    for (let i = 0; i < rr.length; i++) x.push(i + 1);
    return [{ x: x, y: rr, type: "scattergl", mode: "lines", line: { color: "#ff4f31" }, name: "RR" }];
  }, [rr]);
  return (
    <div className="grid-2">
      <div>
        <h4>Wskaźniki</h4>
        <ValueTable rows={scalarRows(results)} />
      </div>
      <div>
        <h4>Tachogram RR</h4>
        <Plot data={tachogram} height={250} layout={{ xaxis: { title: { text: "Nr interwału" } }, yaxis: { title: { text: "RR [ms]" } }, showlegend: false }} />
        {psd && psd.frequency && psd.power && (
          <div>
            <h4>Widmo mocy</h4>
            <Plot height={250}
              data={[{ x: psd.frequency, y: psd.power, type: "scatter", mode: "lines", line: { color: "#9333ea" } }]}
              layout={{ xaxis: { title: { text: "Częstotliwość [Hz]" } }, yaxis: { title: { text: "Moc" } }, showlegend: false }} />
          </div>
        )}
      </div>
    </div>
  );
}

function WavesView(props) {
  const results = props.step.results;
  const rows = [];
  for (const key in results) {
    const value = results[key];
    if (Array.isArray(value)) {
      let missing = 0;
      for (let i = 0; i < value.length; i++) if (value[i] === null) missing++;
      rows.push({ key: key, label: key, value: value.length - missing + " wykrytych, " + missing + " brakujących" });
    }
  }
  return (
    <div>
      <p className="muted">Punkty charakterystyczne są nałożone na wykres EKG powyżej.</p>
      <ValueTable rows={rows.length > 0 ? rows : scalarRows(results)} />
    </div>
  );
}

function ModuleCard(props) {
  const step = props.step;
  const name = props.name;
  const warnings = step.results && step.results.warnings ? step.results.warnings : [];

  let body = null;
  if (step.status === "DONE" && step.results) {
    if (name === "ECG_PREPROCESSING") body = <PreprocessingView step={step} />;
    else if (name === "R_PEAKS") body = <RPeaksView step={step} fs={props.fs} />;
    else if (name === "HRV1") body = <Hrv1View step={step} />;
    else if (name === "WAVES") body = <WavesView step={step} />;
    else body = <ValueTable rows={scalarRows(step.results)} />;
  } else if (step.status === "SKIPPED") {
    body = <p className="muted">Krok pominięty – brak wymaganego wyniku wcześniejszego modułu.</p>;
  }

  return (
    <div className="card">
      <div className="card-header">
        <h3>{MODULE_TITLES[name] || name}</h3>
        <StatusBadge status={step.status} />
      </div>
      <p className="muted small">
        Metoda: <strong>{step.method || "domyślna"}</strong>
        {step.params && Object.keys(step.params).length > 0 ? " · parametry: " + JSON.stringify(step.params) : ""}
      </p>
      {step.error && (
        <div className="alert alert-error">
          <strong>{step.error.code}:</strong> {step.error.message}
        </div>
      )}
      {warnings.map((w, i) => (
        <div key={i} className="alert alert-warning">{typeof w === "string" ? w : w.message || JSON.stringify(w)}</div>
      ))}
      {body}
    </div>
  );
}

export default function ModuleResults(props) {
  const results = props.results.results;
  const names = [];
  for (let i = 0; i < MODULE_ORDER.length; i++) {
    if (results[MODULE_ORDER[i]]) names.push(MODULE_ORDER[i]);
  }
  for (const name in results) {
    if (names.indexOf(name) === -1) names.push(name);
  }
  return (
    <div>
      {names.map((name) => (
        <ModuleCard key={name} name={name} step={results[name]} fs={props.fs} allResults={results} />
      ))}
    </div>
  );
}
