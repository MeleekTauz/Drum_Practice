"""Cache por canción: stems separados y análisis, indexados por hash del archivo."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np
import soundfile as sf

from .models import ANALYSIS_VERSION, Analysis

CACHE_ROOT = Path(os.environ.get("DRUM_CLASS_CACHE", Path.home() / ".drum_class" / "cache"))


def file_hash(path: str | Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


class SongCache:
    def __init__(self, directory: Path):
        self.dir = directory
        self.dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def for_file(cls, path: str | Path) -> "SongCache":
        return cls(CACHE_ROOT / file_hash(path))

    @classmethod
    def for_youtube(cls, video_id: str) -> "SongCache":
        return cls(CACHE_ROOT / f"yt_{video_id}")

    # --- metadatos (título, origen) ---
    @property
    def meta_path(self) -> Path:
        return self.dir / "meta.json"

    def load_meta(self) -> dict:
        try:
            return json.loads(self.meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def save_meta(self, **meta) -> None:
        data = self.load_meta()
        data.update(meta)
        self.meta_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    @property
    def drums_path(self) -> Path:
        return self.dir / "drums.wav"

    @property
    def backing_path(self) -> Path:
        return self.dir / "no_drums.wav"

    @property
    def analysis_path(self) -> Path:
        return self.dir / "analysis.json"

    @property
    def score_html_path(self) -> Path:
        return self.dir / "score.html"

    # --- stems ---
    def has_stems(self) -> bool:
        return self.drums_path.exists() and self.backing_path.exists()

    def save_stems(self, drums: np.ndarray, backing: np.ndarray, sr: int) -> None:
        """drums/backing con forma (canales, muestras)."""
        sf.write(self.drums_path, drums.T, sr, subtype="FLOAT")
        sf.write(self.backing_path, backing.T, sr, subtype="FLOAT")

    def load_stems(self) -> tuple[np.ndarray, np.ndarray]:
        d, _ = sf.read(self.drums_path, dtype="float32", always_2d=True)
        b, _ = sf.read(self.backing_path, dtype="float32", always_2d=True)
        return d.T, b.T

    # --- análisis ---
    def load_analysis(self) -> Analysis | None:
        if not self.analysis_path.exists():
            return None
        try:
            data = json.loads(self.analysis_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if data.get("version") != ANALYSIS_VERSION:
            return None
        return Analysis.from_dict(data)

    def save_analysis(self, analysis: Analysis) -> None:
        self.analysis_path.write_text(json.dumps(analysis.to_dict()), encoding="utf-8")
