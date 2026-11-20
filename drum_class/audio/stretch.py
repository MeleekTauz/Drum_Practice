"""Cambio de velocidad sin alterar el tono (Rubber Band vía pedalboard), con cache."""
from __future__ import annotations

import numpy as np


class Stretcher:
    def __init__(self, drums: np.ndarray, backing: np.ndarray, sr: int):
        """drums/backing (2, n)."""
        self.sr = sr
        self._src = (drums, backing)
        self._cache: dict[float, tuple[np.ndarray, np.ndarray]] = {}

    def get(self, speed: float) -> tuple[np.ndarray, np.ndarray]:
        """Devuelve (drums, backing) con forma (n', 2) listos para el Player."""
        speed = round(speed, 3)
        if speed not in self._cache:
            if abs(speed - 1.0) < 1e-3:
                out = tuple(np.ascontiguousarray(x.T, dtype=np.float32) for x in self._src)
            else:
                from concurrent.futures import ThreadPoolExecutor

                from pedalboard import time_stretch

                def run(x):
                    # high_quality=False: ~9x más rápido, calidad suficiente para practicar
                    y = time_stretch(np.ascontiguousarray(x, dtype=np.float32), self.sr,
                                     stretch_factor=speed, high_quality=False)
                    return np.ascontiguousarray(y.T, dtype=np.float32)

                with ThreadPoolExecutor(2) as ex:
                    out = tuple(ex.map(run, self._src))
            # mismo largo en ambos stems
            n = min(len(out[0]), len(out[1]))
            self._cache = {k: v for k, v in list(self._cache.items())[-3:]}
            self._cache[speed] = (out[0][:n], out[1][:n])
        return self._cache[speed]
