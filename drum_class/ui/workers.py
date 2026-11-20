"""Tareas pesadas en hilos para no congelar la UI."""
from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    progress = Signal(str, float)
    done = Signal(object)
    error = Signal(str)


class Task(QRunnable):
    """Ejecuta fn(progress_cb) en el pool global. fn recibe un callback (msg, frac)."""

    def __init__(self, fn: Callable[[Callable[[str, float], None]], Any]):
        super().__init__()
        self.fn = fn
        self.signals = _Signals()

    def _emit(self, sig, *args) -> None:
        try:
            sig.emit(*args)
        except RuntimeError:
            pass  # la ventana ya se cerró

    def run(self) -> None:
        try:
            res = self.fn(lambda m, p: self._emit(self.signals.progress, m, p))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._emit(self.signals.error, f"{type(e).__name__}: {e}")
        else:
            self._emit(self.signals.done, res)


def run_task(fn, on_done=None, on_error=None, on_progress=None) -> Task:
    t = Task(fn)
    if on_done:
        t.signals.done.connect(on_done)
    if on_error:
        t.signals.error.connect(on_error)
    if on_progress:
        t.signals.progress.connect(on_progress)
    QThreadPool.globalInstance().start(t)
    return t
