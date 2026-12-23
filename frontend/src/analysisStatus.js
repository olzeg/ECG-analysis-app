export const ANALYSIS_STATUS_LABELS = Object.freeze({
  PENDING: "Oczekuje",
  RUNNING: "Trwa",
  DONE: "Zakończona",
  PARTIAL: "Częściowo",
  FAILED: "Błąd",
});

const FINAL_STATUSES = new Set(["DONE", "PARTIAL", "FAILED"]);

export function isFinalAnalysisStatus(status) {
  return FINAL_STATUSES.has(status);
}
