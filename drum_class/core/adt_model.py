"""Transcripción con el modelo pre-entrenado ADTOF (Frame RNN, PyTorch).

5 clases: bombo, caja, tom, hi-hat, platos (crash/ride).
Se le pasa el array en memoria replicando el preprocesado de adtof_pytorch.
"""
from __future__ import annotations

import numpy as np

from .models import Hit

LABEL_TO_PIECE = {35: "kick", 38: "snare", 47: "tom", 42: "hihat", 49: "cymbal"}
FPS = 100
_cache: dict = {}


def available() -> bool:
    try:
        import adtof_pytorch  # noqa: F401
    except ImportError:
        return False
    return True


def _model():
    if "model" in _cache:
        return _cache["model"], _cache["proc"], _cache["dev"]
    import torch
    from adtof_pytorch import (calculate_n_bins, create_frame_rnn_model,
                               get_default_weights_path, load_pytorch_weights)
    from adtof_pytorch.audio import create_adtof_processor

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = create_frame_rnn_model(calculate_n_bins())
    model = load_pytorch_weights(model, get_default_weights_path(), strict=False)
    model.eval().to(dev)
    _cache.update(model=model, proc=create_adtof_processor(fps=FPS), dev=dev)
    return model, _cache["proc"], dev


def activations(audio: np.ndarray, sr: int = 44100) -> np.ndarray:
    """audio (2, n) o (n,) a 44.1 kHz -> activaciones (frames, 5) en [0, 1]."""
    import torch

    if sr != 44100:
        raise ValueError("ADTOF requiere 44.1 kHz")
    model, proc, dev = _model()
    y = audio.mean(axis=0) if audio.ndim == 2 else audio
    spec = proc.apply_filterbank(proc.compute_stft(np.ascontiguousarray(y, dtype=np.float32)))
    x = torch.from_numpy(spec.T[None, :, :, None].copy()).float().to(dev)
    with torch.no_grad():
        pred = model(x).cpu().numpy()[0]
    if dev == "cuda":
        torch.cuda.empty_cache()
    return pred


def transcribe_adtof(audio: np.ndarray, sr: int = 44100,
                     thresholds: list[float] | None = None) -> list[Hit]:
    from adtof_pytorch import FRAME_RNN_THRESHOLDS, LABELS_5, PeakPicker

    act = activations(audio, sr)
    picker = PeakPicker(thresholds=thresholds or FRAME_RNN_THRESHOLDS, fps=FPS)
    peaks = picker.pick(act[None], labels=LABELS_5, label_offset=0)[0]
    hits = []
    for k, label in enumerate(LABELS_5):
        for t in peaks.get(label, []):
            f = int(round(t * FPS))
            v = float(act[max(0, f - 1):f + 2, k].max()) if act.shape[0] else 1.0
            hits.append(Hit(time=round(float(t), 4), piece=LABEL_TO_PIECE[label],
                            velocity=min(1.0, v)))
    hits.sort(key=lambda h: h.time)
    return hits
