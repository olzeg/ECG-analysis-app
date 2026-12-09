"""QA: pomiar opóźnień rzeczywistego przepływu EKG w Docker Compose.

Uruchamiaj WYŁĄCZNIE na lokalnym środowisku testowym (tworzy sygnały i analizy).
Nie jest testem obciążeniowym ani kliniczną oceną algorytmu.

Wymagania: backend http://localhost:8000, aktywne workery i
            data/qa_mitbih_30s.csv (MIT-BIH 100, 30 s, 360 Hz).

Przykład:
    uv run --locked python tests/performance/bench_qa_docker.py --runs 5

Wyniki są orientacyjne: zależą od sprzętu, Dockera, kolejek i dokładności
pollingu. Raporty lądują w outputs/ (folder ignorowany przez Git).
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

EXPECTED_MODULES = ["ECG_PREPROCESSING", "R_PEAKS", "HRV1"]
ANALYSIS_PARAMS = {"channel": 0, "modules": [{"name": "HRV1", "method": "lomb_scargle"}]}


def require(response: httpx.Response, expected_status: int) -> dict:
    if response.status_code != expected_status:
        raise RuntimeError(
            f"{response.request.method} {response.request.url}: "
            f"HTTP {response.status_code}, oczekiwano {expected_status}; "
            f"odpowiedź: {response.text[:600]}"
        )
    return response.json()


def poll_until_done(client: httpx.Client, analysis_id: str, poll_s: float, deadline_s: float) -> tuple[dict, int]:
    deadline = time.perf_counter() + deadline_s
    polls = 0
    while True:
        result = require(client.get(f"/api/v1/analyses/{analysis_id}"), 200)
        polls += 1
        status = result["status"]
        if status in {"DONE", "PARTIAL", "FAILED", "CANCELLED"}:
            if status != "DONE":
                raise RuntimeError(f"Analiza {analysis_id} zakończona statusem {status}: {result.get('error')}")
            return result, polls
        if time.perf_counter() > deadline:
            raise TimeoutError(f"Analiza {analysis_id} nie zakończyła się przez {deadline_s:g} s")
        time.sleep(poll_s)


def analyse(client: httpx.Client, signal_id: str, poll_s: float, timeout_s: float) -> tuple[dict, float, float, int]:
    start = time.perf_counter()
    analysis = require(client.post("/api/v1/analyses", json={"signal_id": signal_id, **ANALYSIS_PARAMS}), 202)
    submission_ms = (time.perf_counter() - start) * 1000
    detail, polls = poll_until_done(client, analysis["id"], poll_s, timeout_s)
    total_ms = (time.perf_counter() - start) * 1000
    steps = detail["steps"]
    assert [s["module"] for s in steps] == EXPECTED_MODULES, detail
    assert all(s["status"] == "DONE" for s in steps), detail
    return detail, total_ms, submission_ms, polls


def measure_round(client: httpx.Client, csv_bytes: bytes, index: int, poll_s: float, timeout_s: float) -> dict:
    file_name = f"qa_perf_{index}_{uuid4().hex}.csv"
    upload_start = time.perf_counter()
    signal = require(
        client.post(
            "/api/v1/signals",
            files={"files": (file_name, csv_bytes, "text/csv")},
            data={
                "sampling_frequency": "360",
                "source": "QA benchmark / MIT-BIH 100 (test only)",
                "name": f"QA benchmark run {index}",
            },
        ),
        201,
    )
    upload_ms = (time.perf_counter() - upload_start) * 1000
    if signal["n_samples"] != 10800 or signal["n_channels"] != 1:
        raise RuntimeError(f"Nieprawidłowy sygnał testowy: {signal}")

    fresh, fresh_ms, fresh_submit_ms, fresh_polls = analyse(client, signal["id"], poll_s, timeout_s)
    if any(s["reused"] or s["attempts"] < 1 for s in fresh["steps"]):
        raise RuntimeError(f"Pierwsza analiza użyła cache — pomiar nieważny: {fresh}")

    versions = {s["module"]: s["module_version"] for s in fresh["steps"]}
    for module in ("R_PEAKS", "HRV1"):
        if not versions.get(module) or "mock" in versions[module].lower():
            raise RuntimeError(f"Oczekiwano rzeczywistego {module}, otrzymano {versions.get(module)}")

    result_start = time.perf_counter()
    fresh_results = require(client.get(f"/api/v1/analyses/{fresh['id']}/results"), 200)
    results_ms = (time.perf_counter() - result_start) * 1000
    if set(fresh_results["results"]) != set(EXPECTED_MODULES):
        raise RuntimeError("Brak kompletu wyników modułów w pierwszej analizie")

    cached, cached_ms, cached_submit_ms, cached_polls = analyse(client, signal["id"], poll_s, timeout_s)
    if any(not s["reused"] or s["attempts"] != 0 for s in cached["steps"]):
        raise RuntimeError(f"Druga analiza nie wykorzystała cache: {cached}")

    cache_result_start = time.perf_counter()
    cached_results = require(client.get(f"/api/v1/analyses/{cached['id']}/results"), 200)
    cache_results_ms = (time.perf_counter() - cache_result_start) * 1000
    if any(
        fresh_results["results"][name]["results"] != cached_results["results"][name]["results"]
        for name in EXPECTED_MODULES
    ):
        raise RuntimeError("Wyniki świeżej i ponownej analizy są różne")

    fresh_step_ms = {s["module"]: s.get("duration_ms") for s in fresh["steps"]}
    return {
        "run": index,
        "signal_id": signal["id"],
        "fresh_analysis_id": fresh["id"],
        "cached_analysis_id": cached["id"],
        "module_versions": versions,
        "upload_ms": round(upload_ms, 2),
        "fresh_analysis_ms": round(fresh_ms, 2),
        "cached_analysis_ms": round(cached_ms, 2),
        "fresh_submit_ms": round(fresh_submit_ms, 2),
        "cached_submit_ms": round(cached_submit_ms, 2),
        "get_results_ms": round(results_ms, 2),
        "get_cached_results_ms": round(cache_results_ms, 2),
        "fresh_poll_count": fresh_polls,
        "cached_poll_count": cached_polls,
        "fresh_step_duration_ms": fresh_step_ms,
    }


def metrics(rows: list[dict], field: str) -> dict:
    values = [float(row[field]) for row in rows]
    return {
        "median_ms": round(statistics.median(values), 2),
        "min_ms": round(min(values), 2),
        "max_ms": round(max(values), 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="QA: lokalny benchmark przepływu EKG przez Docker")
    parser.add_argument("--runs", type=int, default=5, help="Liczba powtórzeń (domyślnie: 5)")
    parser.add_argument("--file", type=Path, default=Path("data/qa_mitbih_30s.csv"))
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--poll", type=float, default=0.1, help="Interwał sprawdzania statusu (s)")
    parser.add_argument("--timeout", type=float, default=90.0, help="Maks. czas pojedynczej analizy (s)")
    args = parser.parse_args()

    if not 1 <= args.runs <= 30:
        parser.error("--runs musi wynosić od 1 do 30")
    if not 0.05 <= args.poll <= 5:
        parser.error("--poll musi wynosić od 0.05 do 5 s")
    if not args.file.is_file():
        parser.error(f"Brak pliku EKG: {args.file}")

    csv_bytes = args.file.read_bytes()
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=30.0) as client:
        try:
            readiness = require(client.get("/ready"), 200)
        except httpx.RequestError as exc:
            parser.error(f"Brak połączenia z backendem: {exc}")
        if readiness.get("status") != "ok":
            parser.error(f"Backend nie jest gotowy: {readiness}")
        print(f"[QA] Backend gotowy | przebiegi={args.runs} | polling={args.poll:g} s")

        for i in range(1, args.runs + 1):
            row = measure_round(client, csv_bytes, i, args.poll, args.timeout)
            rows.append(row)
            print(
                f"[QA] {i}/{args.runs}: upload={row['upload_ms']:.0f} ms, "
                f"nowa={row['fresh_analysis_ms']:.0f} ms, "
                f"cache={row['cached_analysis_ms']:.0f} ms, "
                f"wyniki={row['get_results_ms']:.0f} ms "
                f"| wersje={row['module_versions']}"
            )

    fields = [
        ("Upload EKG", "upload_ms"),
        ("Nowa analiza: POST do DONE", "fresh_analysis_ms"),
        ("Analiza z cache: POST do DONE", "cached_analysis_ms"),
        ("Zlecenie analizy: POST", "fresh_submit_ms"),
        ("Pobranie wyników: GET", "get_results_ms"),
    ]
    summary = {field: metrics(rows, field) for _, field in fields}
    print("\n[QA] PODSUMOWANIE (ms, n=%d)" % args.runs)
    print(f"{'Metryka':36} {'Mediana':>10} {'Min':>10} {'Max':>10}")
    for label, field in fields:
        stat = summary[field]
        print(f"{label:36} {stat['median_ms']:10.2f} {stat['min_ms']:10.2f} {stat['max_ms']:10.2f}")

    report = {
        "timestamp_utc": timestamp,
        "base_url": args.base_url,
        "input": {"file": str(args.file), "samples": 10800, "fs_hz": 360, "duration_s": 30},
        "runs": args.runs,
        "poll_interval_s": args.poll,
        "environment_note": "Lokalny Docker, wyniki orientacyjne; brak SLA i benchmarku obciążeniowego.",
        "summary": summary,
        "measurements": rows,
    }
    out_dir = Path("outputs")
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    json_path = out_dir / f"qa_performance_{stamp}.json"
    md_path = out_dir / f"qa_performance_{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines = [
        "# QA — pomiary wydajności przepływu EKG (Docker)",
        "",
        f"Data UTC: {timestamp}. Liczba powtórzeń: {args.runs}. Polling co {args.poll:g} s.",
        "",
        "Środowisko: lokalny Docker Compose. Sygnał: MIT-BIH 100, 30 s, 360 Hz, 10 800 próbek.",
        "Pierwsza analiza każdego sygnału: rzeczywisty R_PEAKS i HRV1. ECG_PREPROCESSING: mock.",
        "",
        "| Metryka | Mediana (ms) | Min (ms) | Max (ms) |",
        "|---|---:|---:|---:|",
    ]
    for label, field in fields:
        stat = summary[field]
        md_lines.append(f"| {label} | {stat['median_ms']:.2f} | {stat['min_ms']:.2f} | {stat['max_ms']:.2f} |")
    md_lines.extend([
        "",
        "**Interpretacja:** czas analizy liczony jest od wysłania POST do pierwszego odczytu statusu DONE; "
        "obejmuje kolejkę, wykonywanie kroków i opóźnienie pollingu. "
        "Tryb cache nadal wykonuje orkiestrację, ale nie oblicza ponownie modułów.",
        "",
        "**Ograniczenia:** mała próba, jeden plik 30 s, brak współbieżności, brak SLA; "
        "wyniki zależą od komputera i innych procesów. To nie jest test obciążeniowy ani kliniczny.",
        "",
    ])
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"\n[QA] Raporty zapisane: {md_path} oraz {json_path}")


if __name__ == "__main__":
    main()
