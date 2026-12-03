from __future__ import annotations

import numpy as np
import pytest

from conftest import FS, ecg_csv, synthetic_ecg
from ecg_backend.core.errors import ValidationFailed
from ecg_backend.services.signal_reader import parse_upload


def codes(fn):
    with pytest.raises(ValidationFailed) as exc:
        fn()
    return exc.value.code


def test_csv_with_header_drops_time_column(settings):
    sig = parse_upload({"a.csv": ecg_csv(channels=2)}, settings, FS)
    assert sig.n_channels == 2
    assert sig.channel_names == ["lead0", "lead1"]
    assert sig.sampling_frequency == FS
    assert sig.duration_s == pytest.approx(20.0)
    assert sig.data.dtype == np.float32


def test_csv_fs_from_comment_and_no_header(settings):
    sig = parse_upload({"a.csv": ecg_csv(channels=1, header=False, fs_comment=True)}, settings)
    assert sig.sampling_frequency == FS
    # bez nagłówka kolumna czasu jest liczbowa, więc zostaje jako kanał
    assert sig.n_channels == 2


def test_csv_physionet_export_with_units_row(settings):
    x = synthetic_ecg(12)
    lines = ["'Elapsed time','MLII'", "'hh:mm:ss.mmm','mV'"]
    lines += [f"'0:{i / FS:06.3f}',{v:.4f}" for i, v in enumerate(x)]
    sig = parse_upload({"100.csv": "\n".join(lines).encode()}, settings, FS)
    assert sig.n_channels == 1
    assert sig.channel_names == ["MLII"]
    assert sig.units == ["mV"]


def test_csv_semicolon_delimiter(settings):
    x = synthetic_ecg(12)
    content = "ecg;ecg2\n" + "\n".join(f"{v:.4f};{-v:.4f}" for v in x)
    sig = parse_upload({"a.csv": content.encode()}, settings, FS)
    assert sig.n_samples == x.size
    assert sig.n_channels == 2


def test_csv_requires_sampling_frequency(settings):
    assert codes(lambda: parse_upload({"a.csv": ecg_csv()}, settings)) == "MISSING_SAMPLING_FREQUENCY"


def test_signal_too_short(settings):
    assert codes(lambda: parse_upload({"a.csv": ecg_csv(seconds=4)}, settings, FS)) == "SIGNAL_TOO_SHORT"


def test_invalid_sampling_frequency(settings):
    assert codes(lambda: parse_upload({"a.csv": ecg_csv()}, settings, 5)) == "INVALID_SAMPLING_FREQUENCY"


def test_unsupported_format(settings):
    with pytest.raises(ValidationFailed) as exc:
        parse_upload({"a.xlsx": b"123"}, settings, FS)
    assert exc.value.code == "UNSUPPORTED_FORMAT"
    assert exc.value.status_code == 415


def test_garbage_csv(settings):
    assert codes(lambda: parse_upload({"a.csv": b"a,b\nx,y\n"}, settings, FS)) == "CSV_PARSE_ERROR"


def test_flat_signal(settings):
    content = "ecg\n" + "1.0\n" * int(FS * 12)
    assert codes(lambda: parse_upload({"a.csv": content.encode()}, settings, FS)) == "SIGNAL_FLAT"


def test_few_nans_are_interpolated(settings):
    x = synthetic_ecg(12)
    rows = [f"{v:.4f}" for v in x]
    rows[100] = "nan"
    sig = parse_upload({"a.csv": ("ecg\n" + "\n".join(rows)).encode()}, settings, FS)
    assert not np.isnan(sig.data).any()
    assert sig.extra["nan_interpolated_fraction"] > 0


def test_many_nans_rejected(settings):
    x = synthetic_ecg(12)
    rows = ["nan" if i % 10 == 0 else f"{v:.4f}" for i, v in enumerate(x)]
    assert codes(lambda: parse_upload({"a.csv": ("ecg\n" + "\n".join(rows)).encode()}, settings, FS)) == "SIGNAL_CONTAINS_NAN"


def test_file_too_large(settings):
    small = settings.model_copy(update={"max_upload_mb": 0})
    with pytest.raises(ValidationFailed) as exc:
        parse_upload({"a.csv": ecg_csv()}, small, FS)
    assert exc.value.status_code == 413


def write_wfdb(tmp_path, with_annotations=True) -> dict[str, bytes]:
    import wfdb

    x = np.column_stack([synthetic_ecg(15, 360), synthetic_ecg(15, 360, seed=1)])
    wfdb.wrsamp("rec", fs=360, units=["mV", "mV"], sig_name=["MLII", "V5"], p_signal=x, fmt=["16", "16"], write_dir=str(tmp_path))
    if with_annotations:
        wfdb.wrann("rec", "atr", np.array([100, 460, 820]), np.array(["N", "N", "V"]), write_dir=str(tmp_path))
    return {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.stem == "rec"}


def test_wfdb_record_with_annotations(settings, tmp_path):
    files = write_wfdb(tmp_path)
    sig = parse_upload(files, settings)
    assert sig.file_format == "wfdb"
    assert sig.sampling_frequency == 360
    assert sig.channel_names == ["MLII", "V5"]
    assert sig.annotations == {"sample": [100, 460, 820], "symbol": ["N", "N", "V"]}


def test_wfdb_missing_dat(settings, tmp_path):
    files = write_wfdb(tmp_path, with_annotations=False)
    files = {k: v for k, v in files.items() if k.endswith(".hea")}
    assert codes(lambda: parse_upload(files, settings)) == "WFDB_PARSE_ERROR"
