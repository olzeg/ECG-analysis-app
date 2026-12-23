"""Testy API: kody odpowiedzi, format błędów, idempotencja, pełny przepływ."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import FS, ecg_csv
from ecg_backend.main import create_app
from test_signal_reader import write_wfdb

API = "/api/v1"
FULL = {"modules": [{"name": "HRV1"}]}


def assert_error(resp, status, code):
    assert resp.status_code == status, resp.text
    body = resp.json()["error"]
    assert body["code"] == code
    assert body["message"]
    assert body["request_id"]
    return body


# ------------------------------------------------------------------ health


def test_health_ready_version(client):
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/ready")
    assert ready.status_code == 200, ready.text
    assert ready.json()["checks"]["database"] == "ok"
    v = client.get("/version").json()
    assert v["api_version"] == "v1"
    assert v["modules"] == ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]


def test_request_id_is_echoed(client):
    r = client.get("/health", headers={"X-Request-ID": "abc123"})
    assert r.headers["X-Request-ID"] == "abc123"
    assert client.get("/health").headers["X-Request-ID"]


def test_internal_error_keeps_request_id(container):
    app = create_app(container=container)

    @app.get("/test-error")
    def fail():
        raise RuntimeError("Awaria w teście")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/test-error", headers={"X-Request-ID": "internal-error-test"})

    body = assert_error(response, 500, "INTERNAL_ERROR")
    assert body["request_id"] == response.headers["X-Request-ID"] == "internal-error-test"
    assert body["message"] == "Wewnętrzny błąd serwera"


def test_method_not_allowed_keeps_allow_header(client):
    response = client.post("/health")
    assert_error(response, 405, "METHOD_NOT_ALLOWED")
    assert "GET" in response.headers["Allow"]


def test_openapi_documents_v1(client):
    paths = client.get("/openapi.json").json()["paths"]
    for p in ("/api/v1/signals", "/api/v1/analyses", "/api/v1/analyses/{analysis_id}/results", "/api/v1/modules"):
        assert p in paths


def test_modules_list(client):
    mods = {m["name"]: m for m in client.get(f"{API}/modules").json()}
    assert set(mods) == {"ECG_PREPROCESSING", "R_PEAKS", "HRV1"}
    assert "pan_tompkins" in [m["name"] for m in mods["R_PEAKS"]["methods"]]
    assert mods["HRV1"]["depends_on"] == ["R_PEAKS"]


# ----------------------------------------------------------------- signals


def test_upload_and_read_signal(client, uploaded_signal):
    sid = uploaded_signal["id"]
    assert uploaded_signal["n_channels"] == 2
    assert uploaded_signal["duration_s"] == pytest.approx(20)
    assert uploaded_signal["has_annotations"] is False
    assert client.get(f"{API}/signals/{sid}").json()["id"] == sid
    listing = client.get(f"{API}/signals").json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == sid


def test_signal_data_window_and_downsampling(client, uploaded_signal):
    sid = uploaded_signal["id"]
    full = client.get(f"{API}/signals/{sid}/data", params={"max_points": 500}).json()
    assert full["downsampled"] is True and full["n_points"] <= 500
    assert max(full["values"]) > 1.0  # szczyty R zachowane
    win = client.get(f"{API}/signals/{sid}/data", params={"start_s": 2, "end_s": 4, "channel": 1}).json()
    assert win["downsampled"] is False
    assert win["n_points"] == int(2 * FS)
    assert win["t"][0] == pytest.approx(2.0)


def test_signal_data_invalid_channel(client, uploaded_signal):
    r = client.get(f"{API}/signals/{uploaded_signal['id']}/data", params={"channel": 5})
    assert_error(r, 422, "INVALID_CHANNEL")


def test_signal_not_found(client):
    assert_error(client.get(f"{API}/signals/nope"), 404, "SIGNAL_NOT_FOUND")


def test_upload_validation_errors(client):
    r = client.post(f"{API}/signals", files=[("files", ("a.csv", ecg_csv(seconds=3), "text/csv"))], data={"sampling_frequency": "250"})
    body = assert_error(r, 422, "SIGNAL_TOO_SHORT")
    assert body["details"]["duration_s"] == pytest.approx(3)
    r = client.post(f"{API}/signals", files=[("files", ("a.pdf", b"%PDF", "application/pdf"))])
    assert_error(r, 415, "UNSUPPORTED_FORMAT")
    r = client.post(f"{API}/signals", files=[("files", ("a.csv", ecg_csv(), "text/csv"))])
    assert_error(r, 422, "MISSING_SAMPLING_FREQUENCY")
    r = client.post(f"{API}/signals")
    assert_error(r, 422, "VALIDATION_ERROR")


def test_upload_wfdb_with_annotations(client, tmp_path):
    files = write_wfdb(tmp_path)
    r = client.post(
        f"{API}/signals",
        files=[("files", (name, content, "application/octet-stream")) for name, content in files.items()],
        data={"source": "MIT-BIH"},
    )
    assert r.status_code == 201, r.text
    sig = r.json()
    assert sig["file_format"] == "wfdb" and sig["has_annotations"] and sig["n_annotations"] == 3
    ann = client.get(f"{API}/signals/{sig['id']}/annotations").json()
    assert ann["symbol"] == ["N", "N", "V"]
    assert ann["time_s"][0] == pytest.approx(100 / 360)
    part = client.get(f"{API}/signals/{sig['id']}/annotations", params={"start_s": 1.0}).json()
    assert part["count"] == 2


def test_annotations_missing(client, uploaded_signal):
    assert_error(client.get(f"{API}/signals/{uploaded_signal['id']}/annotations"), 404, "ANNOTATIONS_NOT_FOUND")


# ---------------------------------------------------------------- analyses


def test_full_flow_upload_analyse_results(client, uploaded_signal):
    sid = uploaded_signal["id"]
    r = client.post(f"{API}/analyses", json={"signal_id": sid, "channel": 1, **FULL})
    assert r.status_code == 202, r.text
    analysis = r.json()
    assert r.headers["Location"] == f"/api/v1/analyses/{analysis['id']}"
    assert [s["module"] for s in analysis["steps"]] == ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]
    assert [s["requested"] for s in analysis["steps"]] == [False, False, True]

    status = client.get(f"{API}/analyses/{analysis['id']}").json()
    assert status["status"] == "DONE"
    results = client.get(f"{API}/analyses/{analysis['id']}/results").json()
    assert results["channel"] == 1
    assert results["results"]["R_PEAKS"]["results"]["count"] > 10
    assert results["results"]["HRV1"]["results"]["time_domain"]["sdnn_ms"] > 0
    assert results["results"]["ECG_PREPROCESSING"]["params"]["low_hz"] == 0.5

    filt = client.get(f"{API}/analyses/{analysis['id']}/steps/ECG_PREPROCESSING/signal", params={"max_points": 300}).json()
    assert filt["n_points"] <= 300
    assert_error(client.get(f"{API}/analyses/{analysis['id']}/steps/HRV1/signal"), 422, "NO_SIGNAL_OUTPUT")

    history = client.get(f"{API}/analyses", params={"signal_id": sid, "status": "DONE"}).json()
    assert history["total"] == 1 and history["items"][0]["modules"] == ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]


def test_idempotency_key(client, uploaded_signal):
    body = {"signal_id": uploaded_signal["id"], **FULL}
    r1 = client.post(f"{API}/analyses", json=body, headers={"Idempotency-Key": "k-1"})
    r2 = client.post(f"{API}/analyses", json=body, headers={"Idempotency-Key": "k-1"})
    assert r1.status_code == r2.status_code == 202
    assert r1.json()["id"] == r2.json()["id"]
    assert r2.headers["Idempotent-Replayed"] == "true"
    assert client.get(f"{API}/analyses").json()["total"] == 1
    r3 = client.post(
        f"{API}/analyses", json={**body, "modules": [{"name": "R_PEAKS"}]}, headers={"Idempotency-Key": "k-1"}
    )
    assert_error(r3, 409, "IDEMPOTENCY_KEY_REUSED")


def test_analysis_request_errors(client, uploaded_signal):
    sid = uploaded_signal["id"]
    assert_error(client.post(f"{API}/analyses", json={"signal_id": "x", **FULL}), 404, "SIGNAL_NOT_FOUND")
    assert_error(
        client.post(f"{API}/analyses", json={"signal_id": sid, "modules": [{"name": "HRV2"}]}), 422, "UNKNOWN_MODULE"
    )
    assert_error(
        client.post(f"{API}/analyses", json={"signal_id": sid, "modules": [{"name": "R_PEAKS", "method": "x"}]}),
        422,
        "UNKNOWN_METHOD",
    )
    assert_error(client.post(f"{API}/analyses", json={"signal_id": sid, "channel": 9, **FULL}), 422, "INVALID_CHANNEL")
    assert_error(client.post(f"{API}/analyses", json={"signal_id": sid, "modules": []}), 422, "VALIDATION_ERROR")
    assert_error(client.get(f"{API}/analyses/nope"), 404, "ANALYSIS_NOT_FOUND")


class RecordingQueue:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.enqueued: list[str] = []

    def enqueue(self, analysis_id, request_id):
        if self.fail:
            raise ConnectionError("redis down")
        self.enqueued.append(analysis_id)


def test_pending_analysis_results_conflict(container, uploaded_signal):
    queue = RecordingQueue()
    container.task_queue = queue
    with TestClient(create_app(container=container)) as client:
        a = client.post(f"{API}/analyses", json={"signal_id": uploaded_signal["id"], **FULL}).json()
        assert a["status"] == "PENDING" and queue.enqueued == [a["id"]]
        assert_error(client.get(f"{API}/analyses/{a['id']}/results"), 409, "ANALYSIS_NOT_FINISHED")


def test_queue_unavailable(container, uploaded_signal):
    container.task_queue = RecordingQueue(fail=True)
    with TestClient(create_app(container=container)) as client:
        body = assert_error(
            client.post(f"{API}/analyses", json={"signal_id": uploaded_signal["id"], **FULL}), 503, "QUEUE_UNAVAILABLE"
        )
        status = client.get(f"{API}/analyses/{body['details']['analysis_id']}").json()
        assert status["status"] == "FAILED"


def test_partial_results_visible(client, fake_dispatcher, uploaded_signal):
    fake_dispatcher.overrides["HRV1"] = lambda req: {
        "status": "error", "module": "HRV1", "version": "1", "errors": [{"code": "BAD", "message": "zło"}]
    }
    a = client.post(f"{API}/analyses", json={"signal_id": uploaded_signal["id"], **FULL}).json()
    res = client.get(f"{API}/analyses/{a['id']}/results").json()
    assert res["status"] == "PARTIAL"
    assert res["results"]["R_PEAKS"]["status"] == "DONE"
    assert res["results"]["HRV1"]["error"]["code"] == "BAD"
