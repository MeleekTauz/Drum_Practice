"""Click de metrónomo sincronizado con los beats detectados."""
from __future__ import annotations

from functools import lru_cache

import numpy as np


@lru_cache(maxsize=8)
def click_sound(sr: int, accent: bool = False) -> np.ndarray:
    dur = 0.035
    t = np.arange(int(sr * dur)) / sr
    freq = 2500.0 if accent else 1600.0
    env = np.exp(-t / 0.008)
    return (np.sin(2 * np.pi * freq * t) * env * (1.0 if accent else 0.7)).astype(np.float32)


def render_click_track(beats: list[tuple[float, bool]], speed: float, n: int,
                       sr: int) -> np.ndarray:
    """beats: (tiempo original s, es_downbeat). Devuelve pista (n,) a la velocidad dada."""
    out = np.zeros(n, dtype=np.float32)
    for t, down in beats:
        i = int(t / speed * sr)
        if i < 0 or i >= n:
            continue
        c = click_sound(sr, down)
        seg = out[i:i + len(c)]
        seg += c[: len(seg)]
    return out
