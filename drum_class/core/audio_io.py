"""Carga de audio sin depender de ffmpeg."""
from __future__ import annotations

import numpy as np
import soundfile as sf

SR = 44100


def load_audio(path: str, sr: int = SR) -> np.ndarray:
    """Devuelve float32 (2, muestras) a `sr` Hz."""
    try:
        data, file_sr = sf.read(path, dtype="float32", always_2d=True)
        data = data.T
    except Exception:
        # Fallback (formatos no soportados por libsndfile, p.ej. m4a con ffmpeg instalado)
        import librosa

        data, file_sr = librosa.load(path, sr=None, mono=False)
        data = np.atleast_2d(data).astype(np.float32)
    if data.shape[0] == 1:
        data = np.vstack([data, data])
    elif data.shape[0] > 2:
        data = data[:2]
    if file_sr != sr:
        import librosa

        data = librosa.resample(data, orig_sr=file_sr, target_sr=sr, res_type="soxr_hq")
    return np.ascontiguousarray(data, dtype=np.float32)


def to_mono(audio: np.ndarray) -> np.ndarray:
    return audio.mean(axis=0) if audio.ndim == 2 else audio
