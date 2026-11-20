"""Rejilla de beats y cuantización de golpes a compás / tiempo / subdivisión."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from .models import Hit


class BeatGrid:
    """Convierte tiempo real (s) <-> posición de partitura q (en beats, q=0 inicio del compás 1).

    Extiende los beats detectados hacia atrás/adelante con el intervalo medio
    y alinea el índice 0 con un downbeat, de modo que compás = floor(q / bpb).
    """

    def __init__(self, beats: list[float], downbeats: list[float], beats_per_bar: int,
                 duration: float, bar_offset: int = 0):
        self.bpb = max(1, int(beats_per_bar))
        b = sorted(float(x) for x in beats)
        if len(b) < 2:
            b = [0.0, 0.5]
        ibi = float(np.median(np.diff(b)))
        self.ibi = ibi
        while b[0] > 0:
            b.insert(0, b[0] - ibi)
        while b[-1] < duration + ibi:
            b.append(b[-1] + ibi)
        arr = np.asarray(b)
        if downbeats:
            db0 = int(np.argmin(np.abs(arr - downbeats[0])))
        else:
            db0 = int(np.searchsorted(arr, 0.0))
        db0 += bar_offset
        while db0 % self.bpb != 0 or db0 < 0:
            b.insert(0, b[0] - ibi)
            db0 += 1
        # quitar compases enteros completamente antes de t=0
        while db0 >= self.bpb and b[self.bpb] <= 0:
            del b[: self.bpb]
            db0 -= self.bpb
        self.times = np.asarray(b)
        self.duration = duration

    def time_to_q(self, t: float) -> float:
        ts = self.times
        i = int(np.clip(np.searchsorted(ts, t, side="right") - 1, 0, len(ts) - 2))
        return i + (t - ts[i]) / (ts[i + 1] - ts[i])

    def q_to_time(self, q: float) -> float:
        ts = self.times
        i = int(np.clip(math.floor(q), 0, len(ts) - 2))
        return float(ts[i] + (q - i) * (ts[i + 1] - ts[i]))

    @property
    def num_bars(self) -> int:
        return max(1, math.ceil(self.time_to_q(self.duration) / self.bpb - 1e-6))

    def bar_start(self, bar: int) -> float:
        return self.q_to_time(bar * self.bpb)

    def beat_times(self) -> list[tuple[float, bool]]:
        """(tiempo, es_downbeat) para cada beat dentro de la canción."""
        return [(float(t), i % self.bpb == 0) for i, t in enumerate(self.times)
                if 0 <= t <= self.duration]


@dataclass
class QHit:
    bar: int      # 0-based
    beat: int     # 0-based dentro del compás
    slot: int     # posición en la subdivisión
    div: int      # 4 = semicorcheas, 3 = tresillos de corchea
    piece: str
    time: float
    velocity: float

    @property
    def q(self) -> float:
        return self.slot / self.div


@dataclass
class Score:
    bpb: int
    num_bars: int
    divs: dict[int, int] = field(default_factory=dict)   # beat global -> div
    hits: list[QHit] = field(default_factory=list)

    def beat_div(self, global_beat: int) -> int:
        return self.divs.get(global_beat, 4)

    def hits_by_bar(self) -> dict[int, list[QHit]]:
        out: dict[int, list[QHit]] = defaultdict(list)
        for h in self.hits:
            out[h.bar].append(h)
        return out


def _grid_err(fracs: list[float], div: int) -> float:
    return sum(abs(f * div - round(f * div)) / div for f in fracs)


def choose_div(fracs: list[float]) -> int:
    """Semicorcheas por defecto; tresillo solo si encaja claramente mejor."""
    if not fracs:
        return 4
    e4, e3 = _grid_err(fracs, 4), _grid_err(fracs, 3)
    off_binary = any(min(abs(f - 0.0), abs(f - 0.5), abs(f - 1.0)) > 0.12 for f in fracs)
    return 3 if (off_binary and e3 < 0.5 * e4) else 4


def quantize(hits: list[Hit], grid: BeatGrid) -> Score:
    per_beat: dict[int, list[tuple[float, Hit]]] = defaultdict(list)
    for h in hits:
        q = grid.time_to_q(h.time)
        if q < 0:
            continue
        b = int(math.floor(q))
        per_beat[b].append((q - b, h))

    divs: dict[int, int] = {}
    best: dict[tuple[int, int, int, str], QHit] = {}
    for b, items in per_beat.items():
        div = choose_div([f for f, _ in items])
        divs[b] = div
        for f, h in items:
            slot = int(round(f * div))
            gb = b
            if slot >= div:
                gb, slot = b + 1, 0
            d = div if gb == b else divs.get(gb, 4)
            key = (gb, slot, d, h.piece)
            qh = QHit(bar=gb // grid.bpb, beat=gb % grid.bpb, slot=slot, div=d,
                      piece=h.piece, time=h.time, velocity=h.velocity)
            if key not in best or best[key].velocity < h.velocity:
                best[key] = qh
    # golpes movidos al beat siguiente con slot 0 son válidos con cualquier div;
    # unificar div por beat
    qhits = []
    for (gb, slot, d, piece), qh in best.items():
        real_div = divs.get(gb, 4)
        if real_div != d:
            slot = slot * real_div // d
            qh.slot, qh.div = slot, real_div
        qhits.append(qh)
    # quitar duplicados creados por la unificación
    uniq: dict[tuple[int, int, int, str], QHit] = {}
    for qh in qhits:
        k = (qh.bar, qh.beat, qh.slot, qh.piece)
        if k not in uniq or uniq[k].velocity < qh.velocity:
            uniq[k] = qh
    out = sorted(uniq.values(), key=lambda x: (x.bar, x.beat, x.slot / x.div, x.piece))
    num_bars = max(grid.num_bars, (out[-1].bar + 1) if out else 1)
    return Score(bpb=grid.bpb, num_bars=num_bars, divs=divs, hits=out)


COUNT_4 = ["", "e", "y", "a"]
COUNT_3 = ["", "tri", "let"]


def position_label(beat: int, slot: int, div: int) -> str:
    """'2', '2 y', '3 a', '4 tri'..."""
    names = COUNT_4 if div == 4 else COUNT_3
    suffix = names[slot] if slot < len(names) else f"+{slot}/{div}"
    return f"{beat + 1} {suffix}".strip()
