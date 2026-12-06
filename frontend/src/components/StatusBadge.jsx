const LABELS = {
  PENDING: "Oczekuje",
  RUNNING: "Trwa",
  DONE: "Zakończona",
  PARTIAL: "Częściowo",
  FAILED: "Błąd",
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
