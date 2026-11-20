"""Batería sintética para pruebas."""
from __future__ import annotations

import numpy as np

SR = 44100


def _env(n, tau):
    e = np.exp(-np.arange(n) / (SR * tau))
    f = min(n, int(0.01 * SR))
    e[-f:] *= np.linspace(1, 0, f)  # fade-out: sin clicks al truncar
    return e


def kick():
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    f = 50 + 90 * np.exp(-t / 0.04)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * _env(n, 0.12)


def snare(rng):
    from scipy.signal import butter, sosfilt

    n = int(0.2 * SR)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * 200 * t) * _env(n, 0.04)
    noise = sosfilt(butter(4, [1000, 9000], "bandpass", fs=SR, output="sos"),
                    rng.standard_normal(n)) * _env(n, 0.06)
    return 0.6 * body + 1.2 * noise


def hihat(rng):
    from scipy.signal import butter, sosfilt

    n = int(0.06 * SR)
    noise = sosfilt(butter(4, 7500, "highpass", fs=SR, output="sos"), rng.standard_normal(n))
    return 0.5 * noise * _env(n, 0.015)


def rock_pattern(bars=8, bpm=120.0, seed=0):
    """Bombo 1 y 3, caja 2 y 4, hi-hat en corcheas. Devuelve (audio mono, golpes esperados)."""
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    start = 0.5
    dur = start + bars * 4 * beat + 1.0
    y = np.zeros(int(dur * SR))
    expected = []

    def add(sig, t, piece):
        i = int(t * SR)
        seg = y[i:i + len(sig)]
        seg += sig[: len(seg)]
        expected.append((round(t, 4), piece))

    for bar in range(bars):
        for b in range(4):
            t = start + (bar * 4 + b) * beat
            if b in (0, 2):
                add(kick(), t, "kick")
            if b in (1, 3):
                add(snare(rng), t, "snare")
            add(hihat(rng), t, "hihat")
            add(hihat(rng), t + beat / 2, "hihat")
    beats = [start + i * beat for i in range(bars * 4)]
    downbeats = beats[::4]
    return y.astype(np.float32) * 0.5, expected, beats, downbeats, dur
