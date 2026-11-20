"""Detección de tempo, beats y downbeats (beat_this)."""
from __future__ import annotations

from collections import Counter

import numpy as np

_cache: dict = {}


def detect_beats(mono: np.ndarray, sr: int) -> tuple[list[float], list[float]]:
    import torch
    from beat_this.inference import Audio2Beats

    if "a2b" not in _cache:
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        _cache["a2b"] = Audio2Beats(checkpoint_path="final0", device=dev, dbn=False)
    beats, downbeats = _cache["a2b"](mono.astype(np.float32), sr)
    return [float(b) for b in beats], [float(d) for d in downbeats]


def estimate_bpm(beats: list[float]) -> float:
    if len(beats) < 2:
        return 120.0
    return float(60.0 / np.median(np.diff(beats)))


def estimate_beats_per_bar(beats: list[float], downbeats: list[float]) -> int:
    """Moda de beats entre downbeats consecutivos (2..7), por defecto 4."""
    if len(downbeats) < 2 or len(beats) < 2:
        return 4
    b = np.asarray(beats)
    idx = [int(np.argmin(np.abs(b - d))) for d in downbeats]
    counts = [j - i for i, j in zip(idx, idx[1:]) if 2 <= j - i <= 7]
    if not counts:
        return 4
    return Counter(counts).most_common(1)[0][0]
