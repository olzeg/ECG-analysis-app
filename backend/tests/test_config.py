from ecg_backend.core.config import Settings


def test_legacy_config_without_backend_section_uses_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MAX_UPLOAD_MB", raising=False)
    (tmp_path / "config.local.toml").write_text('[app]\nenvironment = "local"\n', encoding="utf-8")

    assert Settings().max_upload_mb == 100


def test_settings_priority(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MAX_UPLOAD_MB", raising=False)
    (tmp_path / "config.local.toml").write_text("[backend]\nmax_upload_mb = 10\n", encoding="utf-8")

    assert Settings().max_upload_mb == 10
    monkeypatch.setenv("MAX_UPLOAD_MB", "20")
    assert Settings().max_upload_mb == 20
    assert Settings(max_upload_mb=30).max_upload_mb == 30
