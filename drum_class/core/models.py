"""Modelos de datos compartidos."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

PIECES = ("kick", "snare", "hihat", "tom", "cymbal")
PIECE_NAMES = {"kick": "Bombo", "snare": "Caja", "hihat": "Hi-hat", "tom": "Tom", "cymbal": "Platos"}

# Subir cuando cambie el algoritmo de análisis para invalidar caches viejos.
ANALYSIS_VERSION = 3


@dataclass
class Hit:
    time: float          # segundos
    piece: str           # kick | snare | hihat | tom | cymbal
    velocity: float = 1.0  # 0..1


@dataclass
class Analysis:
    duration: float
    bpm: float
    beats: list[float]
    downbeats: list[float]
    beats_per_bar: int
    hits: list[Hit] = field(default_factory=list)
    version: int = ANALYSIS_VERSION

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Analysis":
        d = dict(d)
        d["hits"] = [Hit(**h) for h in d.get("hits", [])]
        return cls(**d)
