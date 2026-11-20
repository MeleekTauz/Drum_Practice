"""Barra de transporte y controles de práctica."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGroupBox, QHBoxLayout,
                               QLabel, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget)


def fmt_time(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{t % 60:04.1f}"


def _slider(value: int) -> QSlider:
    s = QSlider(Qt.Horizontal)
    s.setRange(0, 100)
    s.setValue(value)
    s.setFixedWidth(90)
    return s


class Transport(QWidget):
    playToggled = Signal()
    stopRequested = Signal()
    seekRequested = Signal(float)
    speedChanged = Signal(float)
    drumModeChanged = Signal(str)
    volumesChanged = Signal(float, float, float)   # batería, resto, click
    metronomeToggled = Signal(bool)
    loopChanged = Signal(bool, int, int)           # activo, compás desde, hasta (1-based)
    setLoopFromCursor = Signal(str)                # "A" | "B"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._length = 1.0
        self._dragging = False
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 4, 8, 8)

        # fila 1: tiempo
        r1 = QHBoxLayout()
        self.btn_play = QPushButton("▶ Play")
        self.btn_play.setFixedWidth(90)
        self.btn_stop = QPushButton("■")
        self.btn_stop.setFixedWidth(36)
        self.pos = QSlider(Qt.Horizontal)
        self.pos.setRange(0, 1000)
        self.lbl_time = QLabel("0:00.0 / 0:00.0")
        self.lbl_time.setMinimumWidth(120)
        r1.addWidget(self.btn_play)
        r1.addWidget(self.btn_stop)
        r1.addWidget(self.pos, 1)
        r1.addWidget(self.lbl_time)
        root.addLayout(r1)

        # fila 2: práctica
        r2 = QHBoxLayout()

        g_mix = QGroupBox("Mezcla")
        lm = QHBoxLayout(g_mix)
        self.drum_mode = QComboBox()
        self.drum_mode.addItems(["Canción completa", "Sin batería (tocar encima)", "Solo batería"])
        self.vol_d, self.vol_b = _slider(100), _slider(100)
        lm.addWidget(self.drum_mode)
        lm.addWidget(QLabel("Bat."))
        lm.addWidget(self.vol_d)
        lm.addWidget(QLabel("Resto"))
        lm.addWidget(self.vol_b)
        r2.addWidget(g_mix)

        g_speed = QGroupBox("Velocidad")
        ls = QHBoxLayout(g_speed)
        self.speed = QSpinBox()
        self.speed.setRange(40, 130)
        self.speed.setSingleStep(5)
        self.speed.setValue(100)
        self.speed.setSuffix(" %")
        self.speed.setKeyboardTracking(False)
        self.lbl_bpm = QLabel("— BPM")
        ls.addWidget(self.speed)
        ls.addWidget(self.lbl_bpm)
        r2.addWidget(g_speed)

        g_met = QGroupBox("Metrónomo")
        lt = QHBoxLayout(g_met)
        self.chk_click = QCheckBox("Click")
        self.chk_countin = QCheckBox("Cuenta previa")
        self.chk_countin.setChecked(True)
        self.vol_c = _slider(60)
        lt.addWidget(self.chk_click)
        lt.addWidget(self.vol_c)
        lt.addWidget(self.chk_countin)
        r2.addWidget(g_met)

        g_loop = QGroupBox("Loop (compases)")
        ll = QHBoxLayout(g_loop)
        self.chk_loop = QCheckBox("Activo")
        self.loop_a = QSpinBox()
        self.loop_b = QSpinBox()
        for s in (self.loop_a, self.loop_b):
            s.setRange(1, 9999)
            s.setKeyboardTracking(False)
        self.btn_a = QPushButton("A=aquí")
        self.btn_b = QPushButton("B=aquí")
        ll.addWidget(self.chk_loop)
        ll.addWidget(self.loop_a)
        ll.addWidget(QLabel("→"))
        ll.addWidget(self.loop_b)
        ll.addWidget(self.btn_a)
        ll.addWidget(self.btn_b)
        r2.addWidget(g_loop)
        r2.addStretch(1)
        root.addLayout(r2)

        # señales
        self.btn_play.clicked.connect(self.playToggled)
        self.btn_stop.clicked.connect(self.stopRequested)
        self.pos.sliderPressed.connect(lambda: setattr(self, "_dragging", True))
        self.pos.sliderReleased.connect(self._released)
        self.speed.valueChanged.connect(lambda v: self.speedChanged.emit(v / 100.0))
        self.drum_mode.currentIndexChanged.connect(
            lambda i: self.drumModeChanged.emit(["normal", "mute", "solo"][i]))
        for s in (self.vol_d, self.vol_b, self.vol_c):
            s.valueChanged.connect(self._vols)
        self.chk_click.toggled.connect(self.metronomeToggled)
        self.chk_loop.toggled.connect(self._loop)
        self.loop_a.valueChanged.connect(self._loop)
        self.loop_b.valueChanged.connect(self._loop)
        self.btn_a.clicked.connect(lambda: self.setLoopFromCursor.emit("A"))
        self.btn_b.clicked.connect(lambda: self.setLoopFromCursor.emit("B"))

    def _released(self) -> None:
        self._dragging = False
        self.seekRequested.emit(self.pos.value() / 1000.0 * self._length)

    def _vols(self) -> None:
        self.volumesChanged.emit(self.vol_d.value() / 100, self.vol_b.value() / 100,
                                 self.vol_c.value() / 100)

    def _loop(self, *_) -> None:
        self.loopChanged.emit(self.chk_loop.isChecked(), self.loop_a.value(), self.loop_b.value())

    # --- API ---
    def set_song(self, length: float, num_bars: int, bpm: float) -> None:
        self._length = max(length, 0.01)
        self._bpm = bpm
        for s in (self.loop_a, self.loop_b):
            s.blockSignals(True)
            s.setMaximum(num_bars)
            s.blockSignals(False)
        self.loop_b.setValue(min(num_bars, max(self.loop_b.value(), 4)))
        self._update_bpm()

    def _update_bpm(self) -> None:
        bpm = getattr(self, "_bpm", 0)
        if bpm:
            self.lbl_bpm.setText(f"{bpm * self.speed.value() / 100:.0f} BPM")

    def set_position(self, t: float, playing: bool) -> None:
        if not self._dragging:
            self.pos.blockSignals(True)
            self.pos.setValue(int(t / self._length * 1000))
            self.pos.blockSignals(False)
        self.lbl_time.setText(f"{fmt_time(t)} / {fmt_time(self._length)}")
        self.btn_play.setText("⏸ Pausa" if playing else "▶ Play")
        self._update_bpm()

    def set_loop_values(self, a: int, b: int, enable: bool = True) -> None:
        for s, v in ((self.loop_a, a), (self.loop_b, b)):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)
        self.chk_loop.blockSignals(True)
        self.chk_loop.setChecked(enable)
        self.chk_loop.blockSignals(False)
        self._loop()
