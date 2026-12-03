"""Zapis i odczyt sygnałów jako plików ``.npy`` na współdzielonym wolumenie.

Referencja (``ref``) to ścieżka względna wobec katalogu danych (zmienna
środowiskowa ``DATA_DIR``, domyślnie ``./data``), np.
``signals/<signal_id>/signal.npy``. Dzięki temu backend i moduły w różnych
kontenerach widzą te same pliki pod tą samą referencją.
"""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

import numpy as np


def get_data_dir(data_dir: str | Path | None = None) -> Path:
    return Path(data_dir or os.environ.get("DATA_DIR", "data")).resolve()


def resolve_ref(ref: str, data_dir: str | Path | None = None) -> Path:
    """Zamienia referencję na ścieżkę, blokując wyjście poza katalog danych."""
    root = get_data_dir(data_dir)
    rel = PurePosixPath(ref.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"Niepoprawna referencja pliku: {ref!r}")
    path = (root / Path(*rel.parts)).resolve()
    if root != path and root not in path.parents:
        raise ValueError(f"Referencja poza katalogiem danych: {ref!r}")
    return path


def save_signal(array: np.ndarray, ref: str, data_dir: str | Path | None = None) -> str:
    path = resolve_ref(ref, data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.npy")
    np.save(tmp, np.asarray(array, dtype=np.float32), allow_pickle=False)
    os.replace(tmp, path)
    return ref


def load_signal(ref: str, data_dir: str | Path | None = None, mmap: bool = False) -> np.ndarray:
    return np.load(resolve_ref(ref, data_dir), mmap_mode="r" if mmap else None, allow_pickle=False)


def load_channel(ref: str, channel: int = 0, data_dir: str | Path | None = None) -> np.ndarray:
    """Zwraca jeden kanał jako tablicę 1D (dla sygnału 1D ignoruje ``channel``)."""
    arr = load_signal(ref, data_dir)
    if arr.ndim == 1:
        return np.asarray(arr)
    if channel >= arr.shape[1]:
        raise IndexError(f"Kanał {channel} poza zakresem (liczba kanałów: {arr.shape[1]})")
    return np.asarray(arr[:, channel])
