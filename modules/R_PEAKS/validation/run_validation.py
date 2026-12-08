"""Walidacja detektora na rekordach MIT-BIH: TP/FP/FN, Se, PPV, F1.

    uv run python -m modules.R_PEAKS.validation.run_validation                    # rekordy z data/mitdb
    uv run python -m modules.R_PEAKS.validation.run_validation --records 100 105 --channel 0

Wynik: tabela w konsoli + modules/R_PEAKS/validation/results/validation_<metoda>.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import wfdb

from modules.R_PEAKS.src.config import IMPLEMENTED_METHODS, METHODS
from modules.R_PEAKS.src.evaluation import beat_annotations, match
from modules.R_PEAKS.src.handler import DETECTORS


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/mitdb")
    ap.add_argument("--records", nargs="*")
    ap.add_argument("--method", default="pan_tompkins", choices=IMPLEMENTED_METHODS)
    ap.add_argument("--channel", type=int, default=0)
    ap.add_argument("--tolerance-ms", type=float, default=150.0)
    a = ap.parse_args()

    data = Path(a.dir)
    records = a.records or sorted(p.stem for p in data.glob("*.hea"))
    rows, total = [], {"tp": 0, "fp": 0, "fn": 0}
    print(f"{'rekord':>6} {'kanał':>6} {'ref':>6} {'det':>6} {'TP':>6} {'FP':>5} {'FN':>5} "
          f"{'Se%':>7} {'PPV%':>7} {'F1%':>7}")
    for r in records:
        rec = wfdb.rdrecord(str(data / r))
        ann = wfdb.rdann(str(data / r), "atr")
        ref = beat_annotations(ann.sample, ann.symbol)
        peaks, _ = DETECTORS[a.method](rec.p_signal[:, a.channel], rec.fs, **METHODS[a.method])
        m = match(peaks, ref, rec.fs, a.tolerance_ms)
        for k in total:
            total[k] += m[k]
        rows.append({"record": r, "channel": rec.sig_name[a.channel], "n_ref": int(ref.size),
                     "n_det": int(peaks.size), **m})
        print(f"{r:>6} {rec.sig_name[a.channel]:>6} {ref.size:>6} {peaks.size:>6} {m['tp']:>6} "
              f"{m['fp']:>5} {m['fn']:>5} {100*m['sensitivity']:>7.2f} {100*m['ppv']:>7.2f} "
              f"{100*(m['f1'] or 0):>7.2f}")

    tp, fp, fn = total["tp"], total["fp"], total["fn"]
    se, ppv = tp / (tp + fn), tp / (tp + fp)
    summary = {"method": a.method, "params": METHODS[a.method], "tolerance_ms": a.tolerance_ms,
               **total, "sensitivity": se, "ppv": ppv, "f1": 2 * se * ppv / (se + ppv)}
    print(f"\nRAZEM: TP={tp} FP={fp} FN={fn}  Se={100*se:.2f}%  PPV={100*ppv:.2f}%  "
          f"F1={100*summary['f1']:.2f}%")

    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    (out / f"validation_{a.method}.json").write_text(
        json.dumps({"summary": summary, "records": rows}, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
