export default function ErrorBox(props) {
  if (!props.error) return null;
  const message = typeof props.error === "string" ? props.error : props.error.message;
  const requestId = typeof props.error === "string" ? null : props.error.requestId;
  return (
    <div className="alert alert-error">
      <strong>Błąd:</strong> {message}
      {requestId && <div className="muted small">request_id: {requestId}</div>}
    </div>
  );
}
