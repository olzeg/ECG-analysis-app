const API_URL = "/api/v1";

async function request(path, options) {
  let response;
  try {
    response = await fetch(API_URL + path, options);
  } catch (e) {
    throw new Error("Brak połączenia z backendem. Sprawdź, czy serwer działa.");
  }

  let data = null;
  try {
    data = await response.json();
  } catch (e) {
    data = null;
  }

  if (!response.ok) {
    let message = "Błąd serwera (" + response.status + ")";
    if (data && data.error && data.error.message) {
      message = data.error.message;
    } else if (data && data.detail) {
      message = typeof data.detail === "string" ? data.detail : "Niepoprawne dane wejściowe";
    }
    const error = new Error(message);
    error.status = response.status;
    error.code = data && data.error ? data.error.code : null;
    error.requestId = data && data.error ? data.error.request_id : null;
    throw error;
  }
  return data;
}

function query(params) {
  const parts = [];
  for (const key in params) {
    const value = params[key];
    if (value !== null && value !== undefined && value !== "") {
      parts.push(encodeURIComponent(key) + "=" + encodeURIComponent(value));
    }
  }
  return parts.length > 0 ? "?" + parts.join("&") : "";
}

export function uploadSignal(files, samplingFrequency, source, name) {
  const form = new FormData();
  for (let i = 0; i < files.length; i++) {
    form.append("files", files[i]);
  }
  if (samplingFrequency) form.append("sampling_frequency", samplingFrequency);
  if (source) form.append("source", source);
  if (name) form.append("name", name);
  return request("/signals", { method: "POST", body: form });
}

export function getSignals() {
  return request("/signals" + query({ limit: 200 }));
}

export function getSignal(signalId) {
  return request("/signals/" + signalId);
}

export function getSignalData(signalId, channel, startS, endS, maxPoints) {
  return request(
    "/signals/" + signalId + "/data" +
      query({ channel: channel, start_s: startS, end_s: endS, max_points: maxPoints })
  );
}

export function getAnnotations(signalId, startS, endS) {
  return request("/signals/" + signalId + "/annotations" + query({ start_s: startS, end_s: endS }));
}

export function getModules() {
  return request("/modules");
}

export function startAnalysis(body, idempotencyKey) {
  return request("/analyses", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": idempotencyKey,
    },
    body: JSON.stringify(body),
  });
}

export function getAnalyses(signalId, status) {
  return request("/analyses" + query({ signal_id: signalId, status: status, limit: 200 }));
}

export function getAnalysis(analysisId) {
  return request("/analyses/" + analysisId);
}

export function getAnalysisResults(analysisId) {
  return request("/analyses/" + analysisId + "/results");
}

export function getStepSignal(analysisId, moduleName, startS, endS, maxPoints) {
  return request(
    "/analyses/" + analysisId + "/steps/" + moduleName + "/signal" +
      query({ start_s: startS, end_s: endS, max_points: maxPoints })
  );
}

export const FINAL_STATUSES = ["DONE", "PARTIAL", "FAILED"];

export function newIdempotencyKey() {
  if (window.crypto && window.crypto.randomUUID) {
    return window.crypto.randomUUID();
  }
  return "key-" + Date.now() + "-" + Math.random().toString(16).slice(2);
}
