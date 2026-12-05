"""Reproductor en tiempo real: mezcla stems, mute/solo batería, loop, metrónomo, velocidad."""
from __future__ import annotations

import threading

import numpy as np

from .metronome import click_sound, render_click_track


class Player:
    def __init__(self, sr: int = 44100):
        self.sr = sr
        self._lock = threading.RLock()
        self._stream = None
        self._drums: np.ndarray | None = None    # (n, 2) a la velocidad actual
        self._backing: np.ndarray | None = None
        self._click: np.ndarray | None = None    # (n,)
        self._pos = 0
        self._preroll: np.ndarray | None = None
        self._preroll_pos = 0
        self.speed = 1.0
        self.playing = False
        self.drum_mode = "normal"   # normal | mute | solo
        self.vol_drums = 1.0
        self.vol_backing = 1.0
        self.vol_click = 0.6
        self.metronome = False
        self.loop_enabled = False
        self.loop: tuple[float, float] | None = None  # segundos (tiempo original)
        self.beats: list[tuple[float, bool]] = []
        self.ibi = 0.5
        self.bpb = 4

    # ---------- carga ----------
    def load(self, drums: np.ndarray, backing: np.ndarray) -> None:
        """drums/backing (2, n) a velocidad 1."""
        with self._lock:
            self.playing = False
            self.speed = 1.0
            self._drums = np.ascontiguousarray(drums.T, dtype=np.float32)
            self._backing = np.ascontiguousarray(backing.T, dtype=np.float32)
            self._pos = 0
            self._render_click()
        self._ensure_stream()

    def set_beats(self, beats: list[tuple[float, bool]], ibi: float, bpb: int) -> None:
        with self._lock:
            self.beats, self.ibi, self.bpb = beats, ibi, bpb
            self._render_click()

    def set_speed_buffers(self, speed: float, drums: np.ndarray, backing: np.ndarray) -> None:
        """Buffers ya estirados (n, 2)."""
        with self._lock:
            t = self.time
            self.speed = speed
            self._drums, self._backing = drums, backing
            self._pos = min(int(t / speed * self.sr), len(drums) - 1)
            self._render_click()

    def _render_click(self) -> None:
        if self._drums is None:
            return
        self._click = render_click_track(self.beats, self.speed, len(self._drums), self.sr)

    # ---------- transporte ----------
    @property
    def length(self) -> float:
        return 0.0 if self._drums is None else len(self._drums) / self.sr * self.speed

    @property
    def time(self) -> float:
        return self._pos / self.sr * self.speed

    def seek(self, t: float) -> None:
        with self._lock:
            if self._drums is None:
                return
            self._pos = int(np.clip(round(t / self.speed * self.sr), 0, len(self._drums) - 1))
            self._preroll = None

    def play(self, count_in: bool = False) -> None:
        with self._lock:
            if self._drums is None:
                return
            if self._pos >= len(self._drums) - 1:
                self._pos = 0
            if count_in:
                self._preroll = self._make_count_in()
                self._preroll_pos = 0
            self.playing = True
        self._ensure_stream()

    def pause(self) -> None:
        with self._lock:
            self.playing = False
            self._preroll = None

    def close(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def _make_count_in(self) -> np.ndarray:
        interval = self.ibi / self.speed
        n = int(interval * self.sr * self.bpb)
        buf = np.zeros(n, dtype=np.float32)
        for k in range(self.bpb):
            c = click_sound(self.sr, accent=(k == 0))
            i = int(k * interval * self.sr)
            seg = buf[i:i + len(c)]
            seg += c[: len(seg)]
        return buf

    # ---------- audio ----------
    def _ensure_stream(self) -> None:
        if self._stream is not None:
            return
        import sounddevice as sd

        self._stream = sd.OutputStream(samplerate=self.sr, channels=2, dtype="float32",
                                       callback=self._callback, blocksize=1024)
        self._stream.start()

    def _gains(self) -> tuple[float, float]:
        gd = 0.0 if self.drum_mode == "mute" else self.vol_drums
        gb = 0.0 if self.drum_mode == "solo" else self.vol_backing
        return gd, gb

    def _callback(self, outdata, frames, time_info, status) -> None:
        outdata.fill(0)
        if not self._lock.acquire(blocking=False):
            return
        try:
            if not self.playing or self._drums is None:
                return
            filled = 0
            if self._preroll is not None:
                take = min(frames, len(self._preroll) - self._preroll_pos)
                chunk = self._preroll[self._preroll_pos:self._preroll_pos + take] * self.vol_click
                outdata[:take, 0] = chunk
                outdata[:take, 1] = chunk
                self._preroll_pos += take
                filled = take
                if self._preroll_pos >= len(self._preroll):
                    self._preroll = None
            n = len(self._drums)
            gd, gb = self._gains()
            loop = None
            if self.loop_enabled and self.loop and self.loop[1] > self.loop[0]:
                a = int(self.loop[0] / self.speed * self.sr)
                b = min(n, int(self.loop[1] / self.speed * self.sr))
                if b - a > 256:
                    loop = (a, b)
            guard = 0
            while filled < frames and guard < 8:
                guard += 1
                end = n
                if loop:
                    if self._pos >= loop[1]:
                        self._pos = loop[0]
                    end = loop[1] if self._pos < loop[1] else n
                take = min(frames - filled, end - self._pos)
                if take <= 0:
                    if loop:
                        self._pos = loop[0]
                        continue
                    self.playing = False
                    break
                sl = slice(self._pos, self._pos + take)
                mix = self._drums[sl] * gd + self._backing[sl] * gb
                if self.metronome and self._click is not None:
                    mix = mix + (self._click[sl] * self.vol_click)[:, None]
                outdata[filled:filled + take] = mix
                self._pos += take
                filled += take
            np.clip(outdata, -1.0, 1.0, out=outdata)
        finally:
            self._lock.release()
