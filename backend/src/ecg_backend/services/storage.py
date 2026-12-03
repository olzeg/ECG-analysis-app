"""Przechowywanie plików.

* ``LocalStorage`` - współdzielony wolumen (lokalnie ``./data``, w Docker
  ``shared_data``, w Azure Container Apps zamontowany Azure Files). Na nim leżą
  tablice ``.npy`` czytane przez moduły (referencje ``signal_ref``).
* ``BlobArchive`` - opcjonalna kopia oryginalnych plików EKG w Azure Blob
  Storage (włączana, gdy skonfigurowano connection string albo account URL).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import numpy as np

from ecg_backend.core.config import Settings
from shared.data_io.signal_store import load_signal, resolve_ref, save_signal

logger = logging.getLogger(__name__)


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, ref: str) -> Path:
        return resolve_ref(ref, self.root)

    def save_bytes(self, ref: str, data: bytes) -> str:
        path = self.path(ref)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return ref

    def read_bytes(self, ref: str) -> bytes:
        return self.path(ref).read_bytes()

    def save_array(self, ref: str, array: np.ndarray) -> str:
        return save_signal(array, ref, self.root)

    def load_array(self, ref: str, mmap: bool = True) -> np.ndarray:
        return load_signal(ref, self.root, mmap=mmap)

    def exists(self, ref: str) -> bool:
        return self.path(ref).exists()

    def check(self) -> None:
        probe = self.root / ".ready_probe"
        probe.write_text("ok")
        probe.unlink()


class BlobArchive:
    """Kopia oryginałów w Azure Blob Storage."""

    def __init__(self, settings: Settings) -> None:
        from azure.storage.blob import BlobServiceClient

        if settings.azure_blob_connection_string:
            service = BlobServiceClient.from_connection_string(settings.azure_blob_connection_string)
        else:
            try:
                from azure.identity import DefaultAzureCredential
            except ImportError as exc:  # pragma: no cover - zależne od środowiska
                raise RuntimeError(
                    "Do logowania managed identity zainstaluj azure-identity"
                ) from exc
            service = BlobServiceClient(settings.azure_blob_account_url, credential=DefaultAzureCredential())
        self.container = service.get_container_client(settings.azure_blob_container)

    def upload(self, ref: str, data: bytes) -> str:
        self.container.upload_blob(ref, data, overwrite=True)
        return ref

    def check(self) -> None:
        self.container.get_container_properties()


def make_blob_archive(settings: Settings) -> BlobArchive | None:
    if not (settings.azure_blob_connection_string or settings.azure_blob_account_url):
        return None
    return BlobArchive(settings)
