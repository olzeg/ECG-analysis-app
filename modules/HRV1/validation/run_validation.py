"""Walidacja modułu HRV1 na wielu rekordach (zadania HR-6-1 i HR-6-2, ocena 5.0).

Uruchomienie (z głównego folderu repo):

    uv run python -m modules.HRV1.validation.run_validation \
        --mitdb-dir data/mitdb --nsrdb-dir data/nsrdb --out modules/HRV1/validation/results

Bez ``--mitdb-dir``/``--nsrdb-dir`` rekordy są pobierane z PhysioNet przez wfdb
(potrzebny internet). Pobranie lokalne (PowerShell, ~100 MB):

    uv run python -m modules.HRV1.validation.run_validation --download data

Eksperymenty:

E1  Sygnały syntetyczne o znanym widmie - błąd LF, HF, LF/HF trzech metod.
E2  MIT-BIH Arrhythmia (48 rekordów, 30 min) - HRV z anotacji referencyjnych
    (NN = pary uderzeń prawidłowych). Tabela wyników + zgodność metod.
E3  Detektor R -> HRV1 vs anotacje: ilościowa ocena całego łańcucha na EKG
    MIT-BIH. Domyślnie prosty detektor zastępczy (nie jest to moduł R_PEAKS);
    wyniki R_PEAKS można podać przez ``--peaks-dir`` (pliki <rekord>.json z
    listą "r_peaks").
E4  Wpływ artefaktów (HR-6-1): kontrolowane zaburzenia referencyjnych NN
    (jitter, pominięte i fałszywe załamki, pobudzenia przedwczesne) i trzy
    tryby korekcji.
E5  Stabilność (HR-6-2): długość zapisu 1-30 min (NSR DB), zmienność między
    oknami, zgodność metod (Bland-Altman) i czas obliczeń do 24 h zapisu.

Wynik: ``validation_report.json`` i ``validation_report.md``.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import wfdb
from scipy import signal as sps

from modules.HRV1.src.analysis import analyze_peaks
from modules.HRV1.src.rr import HRVInputError, peaks_to_rr, prepare_rr

BEAT_SYMBOLS = set("NLRBAaJSVrFejnE/fQ?")
MITDB = [100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 111, 112, 113, 114, 115, 116, 117, 118, 119,
         121, 122, 123, 124, 200, 201, 202, 203, 205, 207, 208, 209, 210, 212, 213, 214, 215, 217, 219,
         220, 221, 222, 223, 228, 230, 231, 232, 233, 234]
NSRDB = [16265, 16272, 16273, 16420, 16483, 16539, 16773, 16786, 16795, 17052, 17453, 18177, 18184,
         19088, 19090, 19093, 19140, 19830]
METHODS = ("dft", "lomb_scargle", "welch")
TD_KEYS = ("mean_rr_ms", "sdnn_ms", "rmssd_ms", "pnn50")
FD_KEYS = ("lf", "hf", "lf_hf")
S3 = "https://physionet-open.s3.amazonaws.com"   # publiczna kopia PhysioNet (AWS Open Data)


def download(dest: Path) -> None:
    for db, recs, exts in (("mitdb", MITDB, ("hea", "atr", "dat")), ("nsrdb", NSRDB, ("hea", "atr"))):
        (dest / db).mkdir(parents=True, exist_ok=True)
        for r in recs:
            for e in exts:
                target = dest / db / f"{r}.{e}"
                if not target.exists():
                    urllib.request.urlretrieve(f"{S3}/{db}/1.0.0/{r}.{e}", target)
        print(f"{db}: gotowe")


def read_beats(rec: int, db: str, local: Path | None):
    kw = {"pn_dir": db} if local is None else {}
    path = str(rec) if local is None else str(local / str(rec))
    ann = wfdb.rdann(path, "atr", **kw)
    fs = float(ann.fs) if ann.fs else float(wfdb.rdheader(path, **kw).fs)
    sym = np.asarray(ann.symbol)
    keep = np.isin(sym, list(BEAT_SYMBOLS))
    return np.asarray(ann.sample)[keep], sym[keep], fs


def read_ecg(rec: int, local: Path | None):
    kw = {"pn_dir": "mitdb"} if local is None else {}
    path = str(rec) if local is None else str(local / str(rec))
    r = wfdb.rdrecord(path, channels=[0], **kw)
    return r.p_signal[:, 0], float(r.fs)


def simple_r_detector(x: np.ndarray, fs: float) -> np.ndarray:
    """Zastępczy detektor (pasmo 5-15 Hz, energia, próg adaptacyjny).

    Służy wyłącznie do sprawdzenia łańcucha detekcja -> HRV1, dopóki moduł
    R_PEAKS nie dostarczy wyników. Nie jest częścią modułu HRV1.
    """
    b, a = sps.butter(2, [5 / (fs / 2), 15 / (fs / 2)], btype="band")
    y = sps.filtfilt(b, a, x)
    e = np.convolve(np.gradient(y) ** 2, np.ones(int(0.12 * fs)) / int(0.12 * fs), mode="same")
    win = int(10 * fs)
    thr = np.array([np.percentile(e[i:i + win], 98) for i in range(0, e.size, win)])
    thr = np.repeat(thr, win)[: e.size] * 0.25
    cand, _ = sps.find_peaks(e, distance=int(0.25 * fs))
    cand = cand[e[cand] > thr[cand]]
    h = int(0.08 * fs)
    peaks = [max(0, c - h) + int(np.argmax(np.abs(y[max(0, c - h): c + h]))) for c in cand]
    return np.unique(peaks)


def match_beats(ref: np.ndarray, det: np.ndarray, tol: int):
    j, tp = 0, 0
    used = np.zeros(det.size, bool)
    for r in ref:
        while j < det.size and det[j] < r - tol:
            j += 1
        if j < det.size and abs(det[j] - r) <= tol and not used[j]:
            used[j] = True
            tp += 1
            j += 1
    return tp, ref.size - tp, det.size - tp


def summarize(res: dict) -> dict:
    td, fd = res["time_domain"], res["frequency_domain"]
    return {**{k: td[k] for k in TD_KEYS}, **{k: fd[k] for k in FD_KEYS}}


def rel_err(a, b):
    if a is None or b is None or b == 0:
        return None
    return abs(a - b) / abs(b) * 100.0


def med(xs):
    xs = [x for x in xs if x is not None and np.isfinite(x)]
    return None if not xs else float(np.median(xs))


def p90(xs):
    xs = [x for x in xs if x is not None and np.isfinite(x)]
    return None if not xs else float(np.percentile(xs, 90))


def r(x, nd=2):
    return None if x is None else round(float(x), nd)


def e1_synthetic() -> dict:
    rows = []
    for dur in (150, 300, 600):
        for a_lf, a_hf in ((50, 30), (20, 40), (40, 10)):
            for f_lf, f_hf in ((0.1, 0.25), (0.07, 0.3)):
                t, peaks, fs = 0.0, [], 1000.0
                while t < dur:
                    t += 0.85 + a_lf / 1000 * np.sin(2 * np.pi * f_lf * t) + a_hf / 1000 * np.sin(2 * np.pi * f_hf * t)
                    peaks.append(int(round(t * fs)))
                exp_lf, exp_hf = a_lf**2 / 2, a_hf**2 / 2
                for m in METHODS:
                    fd = analyze_peaks(peaks, fs, method=m, params={"compare_methods": False})["frequency_domain"]
                    rows.append({"duration_s": dur, "method": m, "lf_err_pct": rel_err(fd["lf"], exp_lf),
                                 "hf_err_pct": rel_err(fd["hf"], exp_hf),
                                 "lf_hf_err_pct": rel_err(fd["lf_hf"], exp_lf / exp_hf)})
    summary = {}
    for m in METHODS:
        for dur in (150, 300, 600):
            sel = [x for x in rows if x["method"] == m and x["duration_s"] == dur]
            summary[f"{m}@{dur}s"] = {k: r(med([x[k] for x in sel])) for k in ("lf_err_pct", "hf_err_pct", "lf_hf_err_pct")}
            summary[f"{m}@{dur}s"]["max_lf_hf_err_pct"] = r(max((x["lf_hf_err_pct"] for x in sel if x["lf_hf_err_pct"] is not None), default=None))
    return {"summary_median_abs_error_pct": summary, "n_cases": len(rows)}


def e2_e3_mitdb(local: Path | None, peaks_dir: Path | None, run_detector: bool) -> tuple[dict, dict]:
    per_record, chain, agree, excluded = [], [], {m: [] for m in METHODS}, []
    for rec in MITDB:
        beats, sym, fs = read_beats(rec, "mitdb", local)
        try:
            ref = analyze_peaks(beats, fs, beat_labels=sym)
        except HRVInputError as exc:   # np. rekordy z rozrusznikiem: brak uderzeń N
            excluded.append({"record": rec, "code": exc.code, "reason": exc.message})
            continue
        row = {"record": rec, "n_beats": int(beats.size), **{k: r(v, 3) for k, v in summarize(ref).items()},
               "artifact_pct": ref["quality"]["artifact_percent"],
               "warnings": [w["code"] for w in ref["warnings"]]}
        per_record.append(row)
        if ref["comparison"] and ref["quality"]["artifact_percent"] <= 5.0:
            for m in METHODS:
                agree[m].append(ref["comparison"][m])

        det = None
        if peaks_dir is not None and (peaks_dir / f"{rec}.json").exists():
            det = np.asarray(json.loads((peaks_dir / f"{rec}.json").read_text())["r_peaks"])
        elif run_detector:
            x, fs_ecg = read_ecg(rec, local)
            det = simple_r_detector(x, fs_ecg)
        if det is None:
            continue
        tp, fn, fp = match_beats(beats, det, int(0.15 * fs))
        c = {"record": rec, "se_pct": r(100 * tp / (tp + fn)), "ppv_pct": r(100 * tp / (tp + fp))}
        for corr in ("none", "remove", "interpolate"):
            got = summarize(analyze_peaks(det, fs, params={"correction": corr}))
            ref_s = summarize(ref)
            c[corr] = {k: rel_err(got[k], ref_s[k]) for k in ref_s}
        chain.append(c)

    # zgodność metod: mediana |różnicy względnej| względem lomb_scargle
    agreement = {}
    for m in ("dft", "welch"):
        agreement[f"{m}_vs_lomb_scargle"] = {
            k: r(med([rel_err(a[k], b[k]) for a, b in zip(agree[m], agree["lomb_scargle"])]))
            for k in ("lf", "hf", "lf_hf")}
    e2 = {"records": per_record, "method_agreement_median_rel_diff_pct": agreement,
          "n_records": len(per_record), "excluded": excluded,
          "n_records_method_agreement": len(agree["lomb_scargle"])}

    e3 = None
    if chain:
        e3 = {"detector": "R_PEAKS (--peaks-dir)" if peaks_dir else "zastępczy detektor energii 5-15 Hz",
              "median_se_pct": r(med([c["se_pct"] for c in chain])),
              "median_ppv_pct": r(med([c["ppv_pct"] for c in chain])), "n_records": len(chain)}
        for corr in ("none", "remove", "interpolate"):
            e3[corr] = {k: {"median_err_pct": r(med([c[corr][k] for c in chain])),
                            "p90_err_pct": r(p90([c[corr][k] for c in chain]))}
                        for k in TD_KEYS + FD_KEYS}
        good = [c for c in chain if c["se_pct"] >= 99 and c["ppv_pct"] >= 99]
        e3["good_detection_records"] = len(good)
        e3["good_detection_remove"] = {k: r(med([c["remove"][k] for c in good])) for k in TD_KEYS + FD_KEYS}
        e3["per_record"] = [{"record": c["record"], "se_pct": c["se_pct"], "ppv_pct": c["ppv_pct"],
                             "sdnn_err_pct_remove": r(c["remove"]["sdnn_ms"]),
                             "rmssd_err_pct_remove": r(c["remove"]["rmssd_ms"]),
                             "lf_hf_err_pct_remove": r(c["remove"]["lf_hf"])} for c in chain]
    return e2, e3


def perturb(peaks: np.ndarray, fs: float, kind: str, level: float, rng) -> np.ndarray:
    p = peaks.astype(float)
    if kind == "clean":
        return p
    if kind == "jitter_ms":
        return np.sort(p + rng.normal(0, level / 1000 * fs, p.size))
    n = max(1, int(round(level / 100 * p.size)))
    idx = rng.choice(np.arange(2, p.size - 2), n, replace=False)
    if kind == "missed_pct":
        return np.delete(p, idx)
    if kind == "extra_pct":
        extra = p[idx] + rng.uniform(0.25, 0.6) * (p[idx + 1] - p[idx])
        return np.sort(np.r_[p, extra])
    if kind == "ectopic_pct":   # przedwczesne pobudzenie: R przesunięty o 30% RR wcześniej
        q = p.copy()
        q[idx] = p[idx] - 0.3 * (p[idx] - p[idx - 1])
        return q
    raise ValueError(kind)


def e4_artifacts(local: Path | None) -> dict:
    rng = np.random.default_rng(2026)
    scenarios = [("clean", 0), ("jitter_ms", 2), ("jitter_ms", 5), ("jitter_ms", 10), ("missed_pct", 1), ("missed_pct", 5),
                 ("extra_pct", 1), ("extra_pct", 5), ("ectopic_pct", 1), ("ectopic_pct", 5)]
    clean = []
    for rec in NSRDB:   # zdrowi, rytm zatokowy: pierwsze 10-min okno bez żadnego odrzuconego RR
        beats, sym, fs = read_beats(rec, "nsrdb", local)
        for start in np.arange(beats[0], beats[-1] - 600 * fs, 300 * fs):
            m = (beats >= start) & (beats < start + 600 * fs)
            b, s = beats[m], sym[m]
            if b.size < 300 or np.any(s != "N"):
                continue
            rr, t, _ = peaks_to_rr(b, fs)
            if prepare_rr(rr, t).n_rejected == 0:
                clean.append((rec, b, fs))
                break
    out = {"records": [c[0] for c in clean], "scenarios": {}}
    for kind, level in scenarios:
        key = f"{kind}={level}"
        out["scenarios"][key] = {}
        errs = {c: {k: [] for k in TD_KEYS + FD_KEYS} for c in ("none", "remove", "interpolate")}
        for rec, b, fs in clean:
            ref = summarize(analyze_peaks(b, fs, params={"correction": "none"}))
            pb = perturb(b, fs, kind, level, rng)
            for corr in errs:
                got = summarize(analyze_peaks(pb, fs, params={"correction": corr, "compare_methods": False}))
                for k in errs[corr]:
                    errs[corr][k].append(rel_err(got[k], ref[k]))
        for corr in errs:
            out["scenarios"][key][corr] = {k: r(med(v)) for k, v in errs[corr].items()}
    return out


def e5_stability(local: Path | None) -> dict:
    lengths = (60, 120, 300, 600, 1800)
    cv = {L: {k: [] for k in TD_KEYS + FD_KEYS} for L in lengths}
    nulls = {L: 0 for L in lengths}
    totals = {L: 0 for L in lengths}
    ba = {m: [] for m in ("dft", "welch")}
    long_series = None
    for rec in NSRDB:
        beats, sym, fs = read_beats(rec, "nsrdb", local)
        t0 = beats[0]
        if long_series is None:
            long_series = (beats, sym, fs)
        for L in lengths:
            vals = {k: [] for k in TD_KEYS + FD_KEYS}
            for w in range(int(3600 // L)):
                m = (beats >= t0 + w * L * fs) & (beats < t0 + (w + 1) * L * fs)
                if m.sum() < 10:
                    continue
                res = analyze_peaks(beats[m], fs, beat_labels=sym[m], params={"compare_methods": L == 300})
                s = summarize(res)
                totals[L] += 1
                nulls[L] += s["lf"] is None
                for k in vals:
                    if s[k] is not None:
                        vals[k].append(s[k])
                if L == 300 and res["comparison"]:
                    c = res["comparison"]
                    for mth in ba:
                        if c[mth]["lf_hf"] and c["lomb_scargle"]["lf_hf"]:
                            ba[mth].append(np.log(c[mth]["lf_hf"]) - np.log(c["lomb_scargle"]["lf_hf"]))
            for k, v in vals.items():
                if len(v) >= 2 and np.mean(v) != 0:
                    cv[L][k].append(100 * np.std(v, ddof=1) / abs(np.mean(v)))
    stab = {f"{L}s": {k: r(med(v)) for k, v in cv[L].items()} | {"lf_null_pct": r(100 * nulls[L] / max(1, totals[L]))}
            for L in lengths}
    bland = {f"{m}_vs_lomb_scargle_lf_hf": {"mean_ratio": r(np.exp(np.mean(v)), 3),
                                            "loa_ratio": [r(np.exp(np.mean(v) - 1.96 * np.std(v)), 3),
                                                          r(np.exp(np.mean(v) + 1.96 * np.std(v)), 3)],
                                            "n_windows": len(v)} for m, v in ba.items()}
    beats, sym, fs = long_series
    timing = []
    for hours in (5 / 60, 0.5, 2, 24):
        m = beats < beats[0] + hours * 3600 * fs
        for meth in METHODS:
            t = time.perf_counter()
            analyze_peaks(beats[m], fs, method=meth, params={"compare_methods": False})
            timing.append({"hours": r(hours, 3), "n_beats": int(m.sum()), "method": meth,
                           "seconds": r(time.perf_counter() - t, 3)})
    return {"within_record_cv_pct": stab, "bland_altman_5min": bland, "timing": timing}


def to_markdown(rep: dict) -> str:
    L = ["# Walidacja modułu HRV1", "", f"Data: {rep['date']} · wersja modułu {rep['module_version']}", ""]
    L += ["## E1. Sygnały syntetyczne (znane LF i HF)", "",
          "Mediana |błędu względnego| [%] (18 przypadków na metodę; amplitudy 10-50 ms, f_LF 0.07-0.1 Hz, f_HF 0.25-0.3 Hz).", "",
          "| Metoda @ długość | LF | HF | LF/HF | maks. LF/HF |", "|---|---|---|---|---|"]
    for k, v in rep["E1"]["summary_median_abs_error_pct"].items():
        L.append(f"| {k} | {v['lf_err_pct']} | {v['hf_err_pct']} | {v['lf_hf_err_pct']} | {v['max_lf_hf_err_pct']} |")
    e2 = rep["E2"]
    L += ["", f"## E2. MIT-BIH Arrhythmia - {e2['n_records']} rekordów, anotacje referencyjne", "",
          "NN = pary kolejnych uderzeń prawidłowych (N, L, R, e, j); metoda Lomb-Scargle.", "",
          "| Rekord | uderzenia | mean RR | SDNN | RMSSD | pNN50 | LF | HF | LF/HF | odrzucone % |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for x in e2["records"]:
        L.append(f"| {x['record']} | {x['n_beats']} | {r(x['mean_rr_ms'],1)} | {r(x['sdnn_ms'],1)} | {r(x['rmssd_ms'],1)} | "
                 f"{r(x['pnn50'],1)} | {r(x['lf'],0)} | {r(x['hf'],0)} | {r(x['lf_hf'],2)} | {r(x['artifact_pct'],1)} |")
    for x in e2["excluded"]:
        L.append(f"| {x['record']} | wykluczony: {x['code']} |  |  |  |  |  |  |  |  |")
    L += ["", f"Zgodność metod - rekordy z ≤ 5% odrzuconych RR (n={e2['n_records_method_agreement']}); "
          "mediana |różnicy względnej| [%] względem Lomb-Scargle:", ""]
    for k, v in e2["method_agreement_median_rel_diff_pct"].items():
        L.append(f"- {k}: LF {v['lf']}%, HF {v['hf']}%, LF/HF {v['lf_hf']}%")
    e3 = rep.get("E3")
    if e3:
        L += ["", "## E3. Łańcuch detektor R → HRV1 vs anotacje referencyjne", "",
              f"Detektor: {e3['detector']}. Rekordów: {e3['n_records']}. Mediana Se {e3['median_se_pct']}%, "
              f"PPV {e3['median_ppv_pct']}%.", "",
              "Mediana (P90) |błędu względnego| [%] parametrów HRV względem HRV z anotacji:", "",
              "| Korekcja | " + " | ".join(TD_KEYS + FD_KEYS) + " |", "|---" * (1 + len(TD_KEYS + FD_KEYS)) + "|"]
        for corr in ("none", "remove", "interpolate"):
            L.append(f"| {corr} | " + " | ".join(f"{e3[corr][k]['median_err_pct']} ({e3[corr][k]['p90_err_pct']})"
                                                for k in TD_KEYS + FD_KEYS) + " |")
        L += ["", f"Rekordy z detekcją Se i PPV ≥ 99% ({e3['good_detection_records']}), korekcja remove: " +
              ", ".join(f"{k} {v}%" for k, v in e3["good_detection_remove"].items())]
    e4 = rep["E4"]
    L += ["", "## E4. Wpływ artefaktów (HR-6-1)", "",
          f"NSR DB, {len(e4['records'])} rekordów × 10 min (okno bez żadnego odrzuconego RR). Mediana |błędu względnego| [%] "
          "względem czystych danych.", "",
          "| Zaburzenie | Korekcja | " + " | ".join(TD_KEYS + FD_KEYS) + " |", "|---|---" + "|---" * len(TD_KEYS + FD_KEYS) + "|"]
    for sc, d in e4["scenarios"].items():
        for corr, v in d.items():
            L.append(f"| {sc} | {corr} | " + " | ".join(str(v[k]) for k in TD_KEYS + FD_KEYS) + " |")
    e5 = rep["E5"]
    L += ["", "## E5. Stabilność (HR-6-2)", "",
          "Mediana współczynnika zmienności [%] między kolejnymi oknami w pierwszej godzinie (NSR DB, 18 rekordów):", "",
          "| Okno | " + " | ".join(TD_KEYS + FD_KEYS) + " | LF = null [%] |", "|---" * (2 + len(TD_KEYS + FD_KEYS)) + "|"]
    for k, v in e5["within_record_cv_pct"].items():
        L.append(f"| {k} | " + " | ".join(str(v[x]) for x in TD_KEYS + FD_KEYS) + f" | {v['lf_null_pct']} |")
    L += ["", "Bland-Altman LF/HF (okna 5 min, skala logarytmiczna, wynik jako iloraz):", ""]
    for k, v in e5["bland_altman_5min"].items():
        L.append(f"- {k}: średni iloraz {v['mean_ratio']}, 95% LoA {v['loa_ratio']} (n={v['n_windows']})")
    L += ["", "Czas obliczeń (jeden rdzeń):", "", "| Zapis [h] | uderzeń | metoda | czas [s] |", "|---|---|---|---|"]
    for x in e5["timing"]:
        L.append(f"| {x['hours']} | {x['n_beats']} | {x['method']} | {x['seconds']} |")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mitdb-dir", type=Path)
    ap.add_argument("--nsrdb-dir", type=Path)
    ap.add_argument("--peaks-dir", type=Path, help="Wyniki R_PEAKS: <rekord>.json z kluczem r_peaks")
    ap.add_argument("--no-detector", action="store_true", help="Pomiń E3 (EKG .dat nie jest potrzebne)")
    ap.add_argument("--download", type=Path, help="Pobierz MIT-BIH i NSR DB do tego folderu i zakończ")
    ap.add_argument("--out", type=Path, default=Path("modules/HRV1/validation/results"))
    a = ap.parse_args()
    if a.download:
        download(a.download)
        return
    from modules.HRV1.src.config import MODULE_VERSION

    t = time.time()
    rep = {"date": time.strftime("%Y-%m-%d"), "module_version": MODULE_VERSION}
    print("E1 ...", flush=True)
    rep["E1"] = e1_synthetic()
    print("E2/E3 ...", flush=True)
    rep["E2"], rep["E3"] = e2_e3_mitdb(a.mitdb_dir, a.peaks_dir, not a.no_detector)
    print("E4 ...", flush=True)
    rep["E4"] = e4_artifacts(a.nsrdb_dir)
    print("E5 ...", flush=True)
    rep["E5"] = e5_stability(a.nsrdb_dir)
    rep["runtime_s"] = round(time.time() - t, 1)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "validation_report.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    (a.out / "validation_report.md").write_text(to_markdown(rep), encoding="utf-8")
    print(f"Zapisano raport w {a.out} ({rep['runtime_s']} s)")


if __name__ == "__main__":
    main()
