"""Orquesta: cargar -> separar -> beats -> transcribir -> partitura."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .audio_io import SR, load_audio, to_mono
from .cache import SongCache
from .models import Analysis
from .notation import RenderedScore, render_score, score_to_musicxml
from .quantize import BeatGrid, Score, quantize

Progress = Callable[[str, float], None]


@dataclass
class SongData:
    path: Path
    cache: SongCache
    sr: int
    drums: np.ndarray    # (2, n)
    backing: np.ndarray  # (2, n)
    analysis: Analysis


@dataclass
class ScoreData:
    grid: BeatGrid
    score: Score
    rendered: RenderedScore


def process_song(path: str | Path, progress: Progress = lambda m, p: None,
                 force: bool = False) -> SongData:
    path = Path(path)
    progress("Cargando audio…", 0.02)
    cache = SongCache.for_file(path)

    if cache.has_stems() and not force:
        progress("Stems en cache", 0.5)
        drums, backing = cache.load_stems()
        audio = None
    else:
        audio = load_audio(str(path), SR)
        progress("Aislando batería (IA)…", 0.08)
        from .separation import separate_drums

        drums, backing = separate_drums(audio, SR)
        cache.save_stems(drums, backing, SR)

    analysis = None if force else cache.load_analysis()
    if analysis is None:
        if audio is None:
            audio = drums + backing
        duration = audio.shape[1] / SR
        progress("Detectando tempo y compases…", 0.6)
        from .beats import detect_beats, estimate_beats_per_bar, estimate_bpm

        beats, downbeats = detect_beats(to_mono(audio), SR)
        progress("Transcribiendo golpes…", 0.8)
        from . import adt_model

        if adt_model.available():
            # ADTOF se entrenó con mezclas completas: rinde mejor sobre la canción original
            hits = adt_model.transcribe_adtof(audio, SR)
        else:
            from .transcription import transcribe

            hits = transcribe(drums, SR)
        analysis = Analysis(duration=duration, bpm=estimate_bpm(beats), beats=beats,
                            downbeats=downbeats,
                            beats_per_bar=estimate_beats_per_bar(beats, downbeats), hits=hits)
        cache.save_analysis(analysis)
    progress("Listo", 1.0)
    return SongData(path=path, cache=cache, sr=SR, drums=drums, backing=backing,
                    analysis=analysis)


def build_score(analysis: Analysis, title: str, beats_per_bar: int | None = None,
                bar_offset: int = 0) -> ScoreData:
    bpb = beats_per_bar or analysis.beats_per_bar
    grid = BeatGrid(analysis.beats, analysis.downbeats, bpb, analysis.duration, bar_offset)
    score = quantize(analysis.hits, grid)
    xml = score_to_musicxml(score, title=title, bpm=analysis.bpm)
    return ScoreData(grid=grid, score=score, rendered=render_score(xml))
