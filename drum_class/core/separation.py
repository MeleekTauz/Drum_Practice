"""Aislamiento de batería con Demucs."""
from __future__ import annotations

import numpy as np

MODEL_NAME = "htdemucs_ft"
_model_cache: dict = {}


def _device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


def _drums_model():
    """Carga el modelo; si es un 'bag' (htdemucs_ft) usa solo el sub-modelo
    especializado en batería (4x más rápido)."""
    if "model" in _model_cache:
        return _model_cache["model"]
    from demucs.apply import BagOfModels
    from demucs.pretrained import get_model

    model = get_model(MODEL_NAME)
    if isinstance(model, BagOfModels):
        idx = model.sources.index("drums")
        best = max(range(len(model.models)), key=lambda i: model.weights[i][idx])
        sub = model.models[best]
        _model_cache["model"] = sub
    else:
        _model_cache["model"] = model
    _model_cache["model"].eval()
    return _model_cache["model"]


def separate_drums(audio: np.ndarray, sr: int = 44100) -> tuple[np.ndarray, np.ndarray]:
    """audio (2, n) a 44.1 kHz -> (drums, no_drums), ambos (2, n)."""
    import torch
    from demucs.apply import apply_model

    model = _drums_model()
    if sr != model.samplerate:
        raise ValueError(f"Se esperaba {model.samplerate} Hz")
    wav = torch.from_numpy(audio).float()
    ref = wav.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    wav_n = (wav - mean) / std
    with torch.no_grad():
        out = apply_model(model, wav_n[None], device=_device(), shifts=1, split=True,
                          overlap=0.25, progress=False)[0]
    out = out * std + mean
    drums = out[model.sources.index("drums")].cpu().numpy().astype(np.float32)
    backing = (audio - drums).astype(np.float32)  # residuo = todo menos batería
    if _device() == "cuda":
        torch.cuda.empty_cache()
    return drums, backing
