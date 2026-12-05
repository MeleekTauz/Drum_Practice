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
        # m4a / webm / opus (YouTube): PyAV trae ffmpeg incluido
        data, file_sr = _load_with_av(path)
    if data.shape[0] == 1:
        data = np.vstack([data, data])
    elif data.shape[0] > 2:
        data = data[:2]
    if file_sr != sr:
        import librosa

        data = librosa.resample(data, orig_sr=file_sr, target_sr=sr, res_type="soxr_hq")
    return np.ascontiguousarray(data, dtype=np.float32)


def _load_with_av(path: str) -> tuple[np.ndarray, int]:
    import av

    with av.open(path) as container:
        stream = container.streams.audio[0]
        sr = stream.codec_context.sample_rate or SR
        resampler = av.AudioResampler(format="fltp", layout="stereo", rate=sr)
        chunks = []
        for frame in container.decode(stream):
            for f in resampler.resample(frame):
                chunks.append(f.to_ndarray())
        for f in resampler.resample(None):  # vaciar buffer
            chunks.append(f.to_ndarray())
    if not chunks:
        raise RuntimeError(f"No se pudo decodificar el audio: {path}")
    return np.concatenate(chunks, axis=1).astype(np.float32), sr


def to_mono(audio: np.ndarray) -> np.ndarray:
    return audio.mean(axis=0) if audio.ndim == 2 else audio
