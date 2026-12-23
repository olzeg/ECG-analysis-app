import { ANALYSIS_STATUS_LABELS } from "../analysisStatus.js";

const LABELS = {
  ...ANALYSIS_STATUS_LABELS,
  SKIPPED: "Pominięty",
};

export default function StatusBadge(props) {
  const status = props.status || "PENDING";
  return (
    <span className={"badge badge-" + status.toLowerCase()}>
      {LABELS[status] || status}
    </span>
  );
}
