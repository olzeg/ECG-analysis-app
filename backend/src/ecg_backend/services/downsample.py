"""Przerzedzanie sygnału do wykresu metodą min-max (nie gubi szczytów R)."""

from __future__ import annotations

import numpy as np


def minmax_downsample(values: np.ndarray, max_points: int) -> tuple[np.ndarray, np.ndarray]:
    """Zwraca (indeksy, wartości) o długości <= max_points.

    Sygnał dzielony jest na ``max_points // 2`` przedziałów; z każdego bierzemy
    minimum i maksimum w kolejności występowania.
    """
    n = int(values.shape[0])
    if n <= max_points:
        return np.arange(n), np.asarray(values)
    buckets = max(1, max_points // 2)
    edges = np.linspace(0, n, buckets + 1).astype(np.int64)
    idx: list[int] = []
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        if b <= a:
            continue
        seg = values[a:b]
        i_min = a + int(np.argmin(seg))
        i_max = a + int(np.argmax(seg))
        if i_min == i_max:
            idx.append(i_min)
        else:
            idx.extend(sorted((i_min, i_max)))
    indices = np.asarray(idx, dtype=np.int64)
    return indices, np.asarray(values[indices])
