"""Transcripción de golpes (bombo / caja / hi-hat) sobre el stem de batería.

Heurística por bandas de frecuencia:
  1. onsets = picos del flujo espectral (global + banda grave para bombos tapados)
  2. por cada onset, flujo en 4 bandas normalizado por percentil sobre todos los onsets
  3. reglas multi-etiqueta (permite golpes simultáneos)
Encapsulado tras `transcribe()` para poder sustituirlo por un modelo ADT.
"""
from __future__ import annotations

import numpy as np

from .models import Hit

BANDS = {
    "low": (30, 130),       # bombo
    "lowmid": (150, 400),   # cuerpo caja
    "mid": (1000, 4000),    # bordón / ataque caja
    "high": (10000, 18000),  # hi-hat
}

DEBUG = False
# umbrales relativos al nivel típico (p95) de cada banda en la canción
TH_KICK = 0.15
TH_SNARE = 0.15
TH_HAT = 0.20
# ratios de forma espectral
KICK_LOW_OVER_LOWMID = 0.6     # bombo: grave dominante sobre 150-400 Hz
SNARE_LOWMID_OVER_HIGH = 0.5   # caja: cuerpo presente (hi-hat casi no tiene)
SNARE_LOWMID_OVER_LOW = 0.5    # caja: cuerpo 150-400 Hz domina al grave (bombo ~0.2, caja ~10)
HAT_OVER_SNARE = 0.38          # hi-hat junto a caja si high/mid supera esto


def _band_flux(L: np.ndarray, freqs: np.ndarray, lo: float, hi: float) -> np.ndarray:
    sel = (freqs >= lo) & (freqs < hi)
    d = np.diff(L[sel], axis=1, prepend=L[sel][:, :1])
    return np.maximum(d, 0).sum(axis=0)


def _norm(x: np.ndarray) -> np.ndarray:
    p = np.percentile(x, 99.5) if x.size else 1.0
    return x / (p + 1e-9)


def _peaks(x: np.ndarray, delta: float) -> np.ndarray:
    import librosa

    return librosa.util.peak_pick(x, pre_max=3, post_max=3, pre_avg=10, post_avg=10,
                                  delta=delta, wait=4)


def transcribe(drums: np.ndarray, sr: int) -> list[Hit]:
    import librosa

    y = drums.mean(axis=0) if drums.ndim == 2 else drums
    y = y.astype(np.float32)
    if np.max(np.abs(y)) < 1e-4:
        return []
    y = y / (np.max(np.abs(y)) + 1e-9)
    hop = int(round(sr * 0.01))  # 10 ms
    n_fft = 2048
    S = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop))
    L = np.log1p(100.0 * S)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)

    flux = {b: _norm(_band_flux(L, freqs, lo, hi)) for b, (lo, hi) in BANDS.items()}
    total = _norm(sum(flux.values()))

    onsets = list(_peaks(total, 0.05))
    # bombos que el flujo global no detecta
    for f in _peaks(flux["low"], 0.08):
        if not any(abs(f - o) <= 3 for o in onsets):
            onsets.append(f)
    onsets = np.array(sorted(onsets), dtype=int)
    if onsets.size == 0:
        return []

    n = L.shape[1]
    P = S ** 2
    feats = {}
    for b, (lo_f, hi_f) in BANDS.items():
        sel = (freqs >= lo_f) & (freqs < hi_f)
        e = P[sel].sum(axis=0)
        vals = []
        for o in onsets:
            after = e[o + 1:min(n, o + 6)].mean() if o + 1 < n else 0.0
            before = e[max(0, o - 4):max(1, o - 1)].mean()
            vals.append(max(0.0, after - before))
        feats[b] = np.sqrt(np.array(vals))  # amplitud
    # referencia por banda (nivel típico de un golpe fuerte) para umbrales y velocidad
    ref = {b: np.percentile(v, 95) + 1e-9 for b, v in feats.items()}

    if DEBUG:
        for i, o in enumerate(onsets[:16]):
            print(f"{o * hop / sr:.2f} " + " ".join(f"{b}={feats[b][i]:.2f}" for b in feats))
    hits: list[Hit] = []
    for i, o in enumerate(onsets):
        lo, lm, md, hi = (feats[b][i] for b in ("low", "lowmid", "mid", "high"))
        t = float(librosa.frames_to_time(o, sr=sr, hop_length=hop))
        found = []
        # Reglas por forma espectral (ratios entre bandas -> robustas a pieza ausente)
        if lo > TH_KICK * ref["low"] and lo > KICK_LOW_OVER_LOWMID * lm:
            found.append(("kick", lo / ref["low"]))
        snare = (md > TH_SNARE * ref["mid"] and lm > TH_SNARE * ref["lowmid"]
                 and lm > SNARE_LOWMID_OVER_HIGH * hi and lm > SNARE_LOWMID_OVER_LOW * lo)
        if snare:
            found.append(("snare", md / ref["mid"]))
        if hi > TH_HAT * ref["high"] and (hi > HAT_OVER_SNARE * md if snare else hi > 0.5 * lm):
            found.append(("hihat", hi / ref["high"]))
        for piece, v in found:
            hits.append(Hit(time=round(t, 4), piece=piece, velocity=float(min(1.0, v))))
    return hits
