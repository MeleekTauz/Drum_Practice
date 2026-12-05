"""Carga de canciones desde un link de YouTube (yt-dlp).

El audio se baja a una carpeta temporal solo para procesarlo y se borra después;
en la cache quedan únicamente los stems separados y el análisis.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path
from typing import Callable

_ID_PATTERNS = [
    r"(?:youtube\.com/watch\?(?:.*&)?v=)([\w-]{11})",
    r"(?:youtu\.be/)([\w-]{11})",
    r"(?:youtube\.com/(?:shorts|embed|live|v)/)([\w-]{11})",
    r"(?:music\.youtube\.com/watch\?(?:.*&)?v=)([\w-]{11})",
]


def video_id(url: str) -> str | None:
    """ID de 11 caracteres o None si no es un link de YouTube."""
    url = url.strip()
    for pat in _ID_PATTERNS:
        m = re.search(pat, url)
        if m:
            return m.group(1)
    return None


def is_youtube_url(text: str) -> bool:
    return video_id(text) is not None


def _opts(tmp: Path, progress: Callable[[str, float], None]) -> dict:
    def hook(d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            frac = d.get("downloaded_bytes", 0) / total if total else 0.0
            progress(f"Descargando audio de YouTube… {frac:.0%}", 0.02 + 0.06 * frac)

    opts = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(tmp / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
    }
    if shutil.which("node"):
        opts["js_runtimes"] = {"node": {}}  # necesario para descifrar firmas de YouTube
    return opts


def download_audio(url: str, progress: Callable[[str, float], None] = lambda m, p: None
                   ) -> tuple[Path, str, Path]:
    """Descarga solo el audio. Devuelve (archivo, título, carpeta temporal a borrar)."""
    import yt_dlp

    vid = video_id(url)
    if not vid:
        raise ValueError("No parece un link de YouTube válido")
    tmp = Path(tempfile.mkdtemp(prefix="drumclass_yt_"))
    progress("Conectando con YouTube…", 0.01)
    try:
        with yt_dlp.YoutubeDL(_opts(tmp, progress)) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=True)
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        msg = str(e).replace("ERROR: ", "")
        raise RuntimeError(f"No se pudo descargar de YouTube: {msg}") from e
    files = [p for p in tmp.iterdir() if p.is_file() and not p.suffix == ".part"]
    if not files:
        shutil.rmtree(tmp, ignore_errors=True)
        raise RuntimeError("YouTube no devolvió ningún audio")
    return files[0], info.get("title") or vid, tmp
