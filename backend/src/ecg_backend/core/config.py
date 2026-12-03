"""Konfiguracja backendu.

Kolejność źródeł (od najważniejszego): zmienne środowiskowe -> sekcja
``[backend]`` w ``config.local.toml`` -> wartości domyślne. W Azure wszystko
przychodzi ze zmiennych środowiskowych (sekrety z Key Vault).
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)


class ExecutionMode(StrEnum):
    CELERY = "celery"  # analiza w osobnym workerze przez kolejkę (docelowo)
    INLINE = "inline"  # analiza w procesie API, w tle (lokalny development / testy)


class ModuleDispatch(StrEnum):
    CELERY = "celery"  # moduły to workery Celery na swoich kolejkach
    MOCK = "mock"  # wbudowane uproszczone moduły (bez Redis i kontenerów)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", case_sensitive=False)

    app_env: str = Field(default="local", description="local / dev / test / prod")
    git_sha: str = "unknown"
    log_level: str = "INFO"
    log_json: bool = True

    database_url: str = "sqlite:///./data/ecg_backend.db"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: Path = Path("data")

    execution_mode: ExecutionMode = ExecutionMode.CELERY
    module_dispatch: ModuleDispatch = ModuleDispatch.CELERY
    backend_queue: str = "backend_queue"

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    max_upload_mb: int = 100
    min_signal_seconds: float = 10.0
    max_channels: int = 16
    min_sampling_frequency: float = 50.0
    max_sampling_frequency: float = 10_000.0

    module_max_attempts: int = 3
    module_retry_base_s: float = 1.0
    analysis_max_runs: int = 5
    reuse_results: bool = True

    azure_blob_connection_string: str | None = None
    azure_blob_account_url: str | None = None
    azure_blob_container: str = "ecg-signals"

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        toml = TomlConfigSettingsSource(
            settings_cls, toml_file=Path("config.local.toml"), toml_table_header=("backend",)
        )
        return (init_settings, env_settings, toml, file_secret_settings)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
