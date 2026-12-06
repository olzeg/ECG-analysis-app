import { useEffect, useMemo, useState } from "react";
import Plot from "./Plot.jsx";
import ErrorBox from "./ErrorBox.jsx";
import { getAnnotations, getSignalData, getStepSignal } from "../api.js";
import { formatNumber, stats, valueAtTime } from "../utils.js";

const MAX_POINTS = 5000;
const EMPTY_LIST = [];
const EMPTY_OBJECT = {};
const WAVE_COLORS = ["#16a34a", "#9333ea", "#ea580c", "#0891b2", "#be185d", "#4d7c0f", "#a16207"];

export default function EcgChart(props) {
  const signal = props.signal;
  const channel = props.channel || 0;
  const fs = signal.sampling_frequency;
  const results = props.results || EMPTY_OBJECT;

  const [start, setStart] = useState(0);
  const [length, setLength] = useState(10);

  const [raw, setRaw] = useState(null);
  const [filtered, setFiltered] = useState(null);
  const [annotations, setAnnotations] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const [showRaw, setShowRaw] = useState(true);
  const [showFiltered, setShowFiltered] = useState(true);
  const [showPeaks, setShowPeaks] = useState(true);
  const [showWaves, setShowWaves] = useState(true);
  const [showAnnotations, setShowAnnotations] = useState(false);
  const [dragMode, setDragMode] = useState("zoom");
  const [selection, setSelection] = useState(null);

  const end = Math.min(start + length, signal.duration_s);

  const preprocessing = results.ECG_PREPROCESSING;
  const hasFiltered =
    props.analysisId && preprocessing && preprocessing.status === "DONE" &&
    preprocessing.results && preprocessing.results.signal_ref;

  const rPeaksStep = results.R_PEAKS;
  const rPeaks =
    rPeaksStep && rPeaksStep.status === "DONE" && rPeaksStep.results ? rPeaksStep.results.r_peaks || EMPTY_LIST : EMPTY_LIST;

  useEffect(() => {
    setStart(0);
    setSelection(null);
  }, [signal.id, channel]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getSignalData(signal.id, channel, start, end, MAX_POINTS)
      .then(function (data) {
        if (!cancelled) setRaw(data);
      })
      .catch(function (e) {
        if (!cancelled) setError(e);
      })
      .finally(function () {
        if (!cancelled) setLoading(false);
      });
    return function () {
      cancelled = true;
    };
  }, [signal.id, channel, start, end]);

  useEffect(() => {
    if (!hasFiltered) {
      setFiltered(null);
      return;
    }
    let cancelled = false;
    getStepSignal(props.analysisId, "ECG_PREPROCESSING", start, end, MAX_POINTS)
      .then(function (data) {
        if (!cancelled) setFiltered(data);
      })
      .catch(function () {
        if (!cancelled) setFiltered(null);
      });
    return function () {
      cancelled = true;
    };
  }, [props.analysisId, hasFiltered, start, end]);

  useEffect(() => {
    if (!showAnnotations || !signal.has_annotations) {
      setAnnotations(null);
      return;
    }
    let cancelled = false;
    getAnnotations(signal.id, start, end)
      .then(function (data) {
        if (!cancelled) setAnnotations(data);
      })
      .catch(function () {
        if (!cancelled) setAnnotations(null);
      });
    return function () {
      cancelled = true;
    };
  }, [signal.id, showAnnotations, signal.has_annotations, start, end]);

  let base = raw;
  if (filtered && showFiltered && !showRaw) base = filtered;

  const traces = useMemo(() => {
    const list = [];
    if (raw && showRaw) {
      list.push({
        x: raw.t, y: raw.values, type: "scattergl", mode: "lines", name: "Surowy",
        line: { color: "#0b2e43", width: 1 },
      });
    }
    if (filtered && showFiltered) {
      list.push({
        x: filtered.t, y: filtered.values, type: "scattergl", mode: "lines", name: "Po filtracji",
        line: { color: "#63bce9", width: 1 },
      });
    }
    if (base && showPeaks && rPeaks.length > 0) {
      const x = [];
      const y = [];
      for (let i = 0; i < rPeaks.length; i++) {
        const t = rPeaks[i] / fs;
        if (t >= start && t <= end) {
          x.push(t);
          y.push(valueAtTime(base.t, base.values, t));
        }
      }
      list.push({
        x: x, y: y, type: "scatter", mode: "markers", name: "Załamki R",
        marker: { color: "#ff4f31", size: 9, symbol: "triangle-down" },
      });
    }
    const waves = results.WAVES;
    if (base && showWaves && waves && waves.status === "DONE" && waves.results) {
      let colorIndex = 0;
      for (const key in waves.results) {
        const positions = waves.results[key];
        if (!Array.isArray(positions) || typeof positions[0] !== "number") continue;
        const x = [];
        const y = [];
        for (let i = 0; i < positions.length; i++) {
          if (positions[i] === null) continue; // brak punktu
          const t = positions[i] / fs;
          if (t >= start && t <= end) {
            x.push(t);
            y.push(valueAtTime(base.t, base.values, t));
          }
        }
        list.push({
          x: x, y: y, type: "scatter", mode: "markers", name: key,
          marker: { color: WAVE_COLORS[colorIndex % WAVE_COLORS.length], size: 7 },
        });
        colorIndex++;
      }
    }
    if (annotations && showAnnotations && base) {
      const top = stats(base.values);
      const y = [];
      for (let i = 0; i < annotations.time_s.length; i++) y.push(top ? top.max : 0);
      list.push({
        x: annotations.time_s, y: y, text: annotations.symbol, type: "scatter",
        mode: "text+markers", name: "Anotacje (referencja)", textposition: "top center",
        marker: { color: "#64748b", size: 5, symbol: "line-ns-open" },
        textfont: { color: "#475569", size: 11 },
      });
    }
    return list;
  }, [raw, filtered, annotations, showRaw, showFiltered, showPeaks, showWaves, showAnnotations, rPeaks, results, base, fs, start, end]);

  const layout = useMemo(() => {
    const unit = signal.units && signal.units[channel] ? signal.units[channel] : "";
    return {
      dragmode: dragMode,
      showlegend: true,
      legend: { orientation: "h", y: 1.12 },
      xaxis: { title: { text: "Czas [s]" }, range: [start, end], gridcolor: "#eef2f7" },
      yaxis: { title: { text: "Amplituda " + (unit ? "[" + unit + "]" : "") }, gridcolor: "#eef2f7" },
      hovermode: "closest",
    };
  }, [dragMode, start, end, signal, channel]);

  function handleRelayout(event) {
    let a = event["xaxis.range[0]"];
    let b = event["xaxis.range[1]"];
    if (event["xaxis.range"]) {
      a = event["xaxis.range"][0];
      b = event["xaxis.range"][1];
    }
    if (a === undefined || b === undefined) return;
    a = Math.max(0, a);
    b = Math.min(signal.duration_s, b);
    if (b - a < 0.05) return;
    setStart(a);
    setLength(b - a);
  }

  function handleSelected(event) {
    if (!event || !raw) {
      setSelection(null);
      return;
    }
    let a;
    let b;
    if (event.range && event.range.x) {
      a = event.range.x[0];
      b = event.range.x[1];
    } else if (event.points && event.points.length > 0) {
      a = event.points[0].x;
      b = event.points[event.points.length - 1].x;
    } else {
      setSelection(null);
      return;
    }
    const values = [];
    for (let i = 0; i < raw.t.length; i++) {
      if (raw.t[i] >= a && raw.t[i] <= b) values.push(raw.values[i]);
    }
    let peaksInside = 0;
    for (let i = 0; i < rPeaks.length; i++) {
      const t = rPeaks[i] / fs;
      if (t >= a && t <= b) peaksInside++;
    }
    setSelection({ from: a, to: b, stats: stats(values), peaks: peaksInside });
  }

  function move(direction) {
    let next = start + direction * length;
    next = Math.max(0, Math.min(next, Math.max(0, signal.duration_s - length)));
    setStart(next);
  }

  function showWhole() {
    setStart(0);
    setLength(signal.duration_s);
  }

  return (
    <div>
      <div className="toolbar">
        <div className="toolbar-group">
          <button className="btn btn-small" onClick={() => move(-1)} disabled={start <= 0}>Wcześniej</button>
          <button className="btn btn-small" onClick={() => move(1)} disabled={end >= signal.duration_s}>Później</button>
          <label className="inline">
            Początek [s]
            <input type="number" min="0" step="1" value={Math.round(start * 100) / 100}
              onChange={(e) => setStart(Math.max(0, Number(e.target.value)))} />
          </label>
          <label className="inline">
            Długość okna
            <select value={length} onChange={(e) => setLength(Number(e.target.value))}>
              <option value={length}>{formatNumber(length, 1)} s</option>
              <option value={5}>5 s</option>
              <option value={10}>10 s</option>
              <option value={30}>30 s</option>
              <option value={60}>60 s</option>
              <option value={300}>5 min</option>
            </select>
          </label>
          <button className="btn btn-small" onClick={showWhole}>Cały sygnał</button>
        </div>
        <div className="toolbar-group">
          <span className="muted small">Tryb myszy:</span>
          <button className={"btn btn-small" + (dragMode === "zoom" ? " active" : "")} onClick={() => setDragMode("zoom")}>Powiększanie</button>
          <button className={"btn btn-small" + (dragMode === "pan" ? " active" : "")} onClick={() => setDragMode("pan")}>Przesuwanie</button>
          <button className={"btn btn-small" + (dragMode === "select" ? " active" : "")} onClick={() => setDragMode("select")}>Zaznaczanie</button>
        </div>
      </div>

      <div className="toolbar">
        <div className="toolbar-group">
          <label className="check"><input type="checkbox" checked={showRaw} onChange={(e) => setShowRaw(e.target.checked)} /> Sygnał surowy</label>
          {hasFiltered && (
            <label className="check"><input type="checkbox" checked={showFiltered} onChange={(e) => setShowFiltered(e.target.checked)} /> Po filtracji</label>
          )}
          {rPeaks.length > 0 && (
            <label className="check"><input type="checkbox" checked={showPeaks} onChange={(e) => setShowPeaks(e.target.checked)} /> Załamki R</label>
          )}
          {results.WAVES && results.WAVES.status === "DONE" && (
            <label className="check"><input type="checkbox" checked={showWaves} onChange={(e) => setShowWaves(e.target.checked)} /> Fale (WAVES)</label>
          )}
          {signal.has_annotations && (
            <label className="check"><input type="checkbox" checked={showAnnotations} onChange={(e) => setShowAnnotations(e.target.checked)} /> Anotacje referencyjne</label>
          )}
        </div>
        <div className="toolbar-group muted small">
          {loading ? "Wczytywanie…" : raw && raw.downsampled ? "Widok przerzedzony (" + raw.n_points + " pkt) – przybliż, aby zobaczyć szczegóły" : ""}
        </div>
      </div>

      <ErrorBox error={error} />
      <Plot data={traces} layout={layout} height={400} onRelayout={handleRelayout} onSelected={handleSelected} />

      {selection && (
        <div className="selection-box">
          <strong>Zaznaczony fragment:</strong> {formatNumber(selection.from, 2)} – {formatNumber(selection.to, 2)} s
          {" "}({formatNumber(selection.to - selection.from, 2)} s)
          {selection.stats && (
            <span>
              {" · "}min {formatNumber(selection.stats.min, 3)} · max {formatNumber(selection.stats.max, 3)}
              {" · "}średnia {formatNumber(selection.stats.mean, 3)}
            </span>
          )}
          {rPeaks.length > 0 && <span>{" · "}załamków R: {selection.peaks}</span>}
          <button className="btn btn-small btn-link" onClick={() => setSelection(null)}>Wyczyść</button>
        </div>
      )}
    </div>
  );
}
