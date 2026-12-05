"""Ventana principal."""
from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (QDockWidget, QFileDialog, QFormLayout, QGroupBox, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from ..audio.player import Player
from ..audio.stretch import Stretcher
from ..core.models import PIECE_NAMES
from ..core.pipeline import ScoreData, SongData, build_score, process_song
from ..core.quantize import position_label
from ..core.youtube import is_youtube_url
from .score_view import ScoreView
from .transport import Transport
from .workers import run_task

AUDIO_EXTS = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aiff")
AUDIO_FILTER = f"Audio ({' '.join('*' + e for e in AUDIO_EXTS)});;Todos (*.*)"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Drum Class")
        self.resize(1400, 900)
        self.player = Player()
        self.song: SongData | None = None
        self.sd: ScoreData | None = None
        self.stretcher: Stretcher | None = None
        self._wanted_speed = 1.0
        self._busy = False
        self._tasks = []
        self._bar_cells: dict[int, dict[tuple[int, int, int], list[str]]] = {}
        self._last_cell = None

        self.view = ScoreView()
        self.transport = Transport()
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view, 1)
        lay.addWidget(self.transport)
        self.setCentralWidget(central)
        self._build_side_panel()
        self._build_menu()

        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress)
        self.statusBar().showMessage("Abre una canción para empezar (Ctrl+O)")

        self._wire()
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    # ---------------- construcción ----------------
    def _build_menu(self) -> None:
        m = self.menuBar().addMenu("&Archivo")
        a_open = QAction("Abrir canción…", self, shortcut=QKeySequence.Open)
        a_open.triggered.connect(self.open_dialog)
        a_re = QAction("Reprocesar canción (ignorar cache)", self)
        a_re.triggered.connect(lambda: self.song and self.load_song(self.song.source, force=True))
        a_quit = QAction("Salir", self, shortcut=QKeySequence.Quit)
        a_quit.triggered.connect(self.close)
        for a in (a_open, a_re):
            m.addAction(a)
        m.addSeparator()
        m.addAction(a_quit)
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self.toggle_play)

        # botón visible en barra superior
        tb = self.addToolBar("Principal")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.btn_open = QPushButton("📂  Abrir canción…")
        self.btn_open.setToolTip("Abrir un mp3/wav/flac/ogg (Ctrl+O). También puedes arrastrar "
                                 "el archivo a la ventana.")
        self.btn_open.setStyleSheet("QPushButton{font-size:14px;font-weight:bold;padding:6px 16px;"
                                    "background:#e4572e;color:white;border-radius:4px}"
                                    "QPushButton:hover{background:#f06b42}"
                                    "QPushButton:disabled{background:#888}")
        self.btn_open.clicked.connect(self.open_dialog)
        tb.addWidget(self.btn_open)

        # link de YouTube
        self.yt_edit = QLineEdit()
        self.yt_edit.setPlaceholderText("…o pega aquí un link de YouTube y pulsa Enter")
        self.yt_edit.setMinimumWidth(420)
        self.yt_edit.setClearButtonEnabled(True)
        self.yt_edit.setStyleSheet("font-size:13px;padding:5px;margin-left:12px")
        self.yt_edit.returnPressed.connect(self.load_youtube)
        self.btn_yt = QPushButton("▶  Cargar link")
        self.btn_yt.setStyleSheet("QPushButton{font-size:13px;font-weight:bold;padding:6px 14px;"
                                  "background:#c4302b;color:white;border-radius:4px;margin-left:4px}"
                                  "QPushButton:hover{background:#e0403a}"
                                  "QPushButton:disabled{background:#888}")
        self.btn_yt.clicked.connect(self.load_youtube)
        tb.addWidget(self.yt_edit)
        tb.addWidget(self.btn_yt)
        tb.addSeparator()
        self.lbl_current = QLabel("  Ninguna canción cargada")
        self.lbl_current.setStyleSheet("font-size:13px;padding-left:10px")
        tb.addWidget(self.lbl_current)

        # arrastrar y soltar archivos sobre la ventana
        self.setAcceptDrops(True)
        self.view.setAcceptDrops(False)

    def _build_side_panel(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)

        g_info = QGroupBox("Canción")
        f = QFormLayout(g_info)
        self.lbl_song = QLabel("—")
        self.lbl_song.setWordWrap(True)
        self.lbl_bpm = QLabel("—")
        self.lbl_sig = QLabel("—")
        self.lbl_hits = QLabel("—")
        f.addRow("Canción:", self.lbl_song)
        f.addRow("Tempo:", self.lbl_bpm)
        f.addRow("Compás:", self.lbl_sig)
        f.addRow("Golpes:", self.lbl_hits)
        v.addWidget(g_info)

        g_now = QGroupBox("Ahora")
        nv = QVBoxLayout(g_now)
        self.lbl_now = QLabel("—")
        self.lbl_now.setStyleSheet("font-size:18px;font-weight:bold")
        self.lbl_bar = QLabel("")
        self.lbl_bar.setTextFormat(Qt.RichText)
        self.lbl_bar.setWordWrap(True)
        nv.addWidget(self.lbl_now)
        nv.addWidget(self.lbl_bar)
        v.addWidget(g_now)

        g_adj = QGroupBox("Ajustes de compás")
        fa = QFormLayout(g_adj)
        self.spin_bpb = QSpinBox()
        self.spin_bpb.setRange(2, 9)
        self.spin_bpb.setValue(4)
        self.spin_off = QSpinBox()
        self.spin_off.setRange(-8, 8)
        self.btn_apply = QPushButton("Aplicar")
        self.btn_apply.clicked.connect(self.rebuild_score)
        fa.addRow("Tiempos por compás:", self.spin_bpb)
        fa.addRow("Desplazar inicio (tiempos):", self.spin_off)
        fa.addRow(self.btn_apply)
        v.addWidget(g_adj)

        help_lbl = QLabel("<small><b>Leyenda</b> (de arriba abajo): x sobre el pentagrama = platos, "
                          "x arriba = hi-hat, nota 2º espacio = caja, línea sup. = tom, "
                          "abajo (plica abajo) = bombo.<br><br>"
                          "<b>Clic</b> en cualquier punto de la partitura: salta a la nota más cercana "
                          "(se resalta en azul al pasar el ratón).<br>"
                          "Shift+click en compás: marcar loop.<br>Espacio: play/pausa.</small>")
        help_lbl.setStyleSheet("color:#777")
        help_lbl.setWordWrap(True)
        v.addWidget(help_lbl)
        v.addStretch(1)

        dock = QDockWidget("Análisis", self)
        dock.setWidget(w)
        dock.setFeatures(QDockWidget.DockWidgetMovable)
        dock.setMinimumWidth(300)
        dock.setMaximumWidth(380)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)

    def _wire(self) -> None:
        t = self.transport
        t.playToggled.connect(self.toggle_play)
        t.stopRequested.connect(self.stop)
        t.seekRequested.connect(self.player.seek)
        t.speedChanged.connect(self.set_speed)
        t.drumModeChanged.connect(lambda m: setattr(self.player, "drum_mode", m))
        t.volumesChanged.connect(self._set_vols)
        t.metronomeToggled.connect(lambda on: setattr(self.player, "metronome", on))
        t.loopChanged.connect(self._apply_loop)
        t.setLoopFromCursor.connect(self._loop_from_cursor)
        self.view.seekQRequested.connect(self._seek_q)
        self.view.measureClicked.connect(self._measure_clicked)

    # ---------------- carga ----------------
    def open_dialog(self) -> None:
        start = (str(self.song.local_path.parent) if self.song and self.song.local_path
                 else str(Path.home() / "Music"))
        path, _ = QFileDialog.getOpenFileName(self, "Abrir canción", start, AUDIO_FILTER)
        if path:
            self.load_song(Path(path))

    def load_youtube(self) -> None:
        url = self.yt_edit.text().strip()
        if not url:
            return
        if not is_youtube_url(url):
            QMessageBox.warning(self, "Link no válido",
                                "Eso no parece un link de YouTube.\n"
                                "Ejemplo: https://www.youtube.com/watch?v=XXXXXXXXXXX")
            return
        self.load_song(url)

    @staticmethod
    def _dropped_audio(ev) -> str | None:
        """Archivo de audio local o link de YouTube arrastrado desde el navegador."""
        md = ev.mimeData()
        for url in md.urls() if md.hasUrls() else []:
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if p.suffix.lower() in AUDIO_EXTS and p.is_file():
                    return str(p)
            elif is_youtube_url(url.toString()):
                return url.toString()
        if md.hasText() and is_youtube_url(md.text()):
            return md.text().strip()
        return None

    def dragEnterEvent(self, ev) -> None:
        if self._dropped_audio(ev) and not self._busy:
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:
        p = self._dropped_audio(ev)
        if p:
            ev.acceptProposedAction()
            self.load_song(p)

    def _set_busy(self, busy: bool, msg: str = "") -> None:
        self._busy = busy
        self.progress.setVisible(busy)
        for w in (self.btn_open, self.btn_yt, self.yt_edit):
            w.setEnabled(not busy)
        if msg:
            self.statusBar().showMessage(msg)

    def _on_progress(self, msg: str, frac: float) -> None:
        self.progress.setValue(int(frac * 100))
        self.statusBar().showMessage(msg)

    def _on_error(self, msg: str) -> None:
        self._set_busy(False, "Error")
        QMessageBox.critical(self, "Error", msg)

    def load_song(self, source: str | Path, force: bool = False) -> None:
        if self._busy:
            return
        source = str(source)
        name = "link de YouTube" if is_youtube_url(source) else Path(source).name
        self.player.pause()
        self._set_busy(True, f"Procesando {name}… (la primera vez tarda ~1 min)")
        self.lbl_current.setText(f"  ⏳ Procesando {name}…")
        self._tasks.append(run_task(lambda p: process_song(source, p, force=force),
                                    on_done=self._song_ready, on_error=self._on_error,
                                    on_progress=self._on_progress))

    def _song_ready(self, song: SongData) -> None:
        self.song = song
        a = song.analysis
        self.player.load(song.drums, song.backing)
        self.stretcher = Stretcher(song.drums, song.backing, song.sr)
        self.transport.speed.blockSignals(True)
        self.transport.speed.setValue(100)
        self.transport.speed.blockSignals(False)
        self._wanted_speed = 1.0
        self.lbl_song.setText(f"{song.title}<br><small>{'YouTube' if song.local_path is None else song.local_path.name}</small>")
        self.lbl_current.setText(f"  🎵 {song.title}")
        self.yt_edit.clear()
        self.lbl_bpm.setText(f"{a.bpm:.1f} BPM")
        counts = defaultdict(int)
        for h in a.hits:
            counts[h.piece] += 1
        self.lbl_hits.setText(", ".join(f"{PIECE_NAMES[p]} {counts[p]}" for p in PIECE_NAMES))
        self.spin_bpb.setValue(a.beats_per_bar)
        self.spin_off.setValue(0)
        self._busy = False
        self.rebuild_score()

    def rebuild_score(self) -> None:
        if not self.song or self._busy:
            return
        song, bpb, off = self.song, self.spin_bpb.value(), self.spin_off.value()
        self._set_busy(True, "Generando partitura…")
        self._tasks.append(run_task(
            lambda p: build_score(song.analysis, song.title, bpb, off),
            on_done=self._score_ready, on_error=self._on_error))

    def _score_ready(self, sd: ScoreData) -> None:
        self.sd = sd
        self.lbl_sig.setText(f"{sd.grid.bpb}/4 · {sd.score.num_bars} compases")
        self.player.set_beats(sd.grid.beat_times(), sd.grid.ibi, sd.grid.bpb)
        self.transport.set_song(self.player.length, sd.score.num_bars, self.song.analysis.bpm)
        cells: dict[int, dict] = defaultdict(lambda: defaultdict(list))
        for h in sd.score.hits:
            cells[h.bar][(h.beat, h.slot, h.div)].append(PIECE_NAMES[h.piece])
        self._bar_cells = cells
        self._last_cell = None
        self.view.show_score(sd.rendered, self.song.cache.score_html_path, sd.grid.bpb)
        self._set_busy(False, "Listo. Espacio para reproducir.")
        self._apply_loop(self.transport.chk_loop.isChecked(), self.transport.loop_a.value(),
                         self.transport.loop_b.value())

    # ---------------- transporte ----------------
    def toggle_play(self) -> None:
        if not self.song:
            return
        if self.player.playing:
            self.player.pause()
        else:
            self.player.play(count_in=self.transport.chk_countin.isChecked())

    def stop(self) -> None:
        self.player.pause()
        self.player.seek(0)

    def set_speed(self, speed: float) -> None:
        if not self.stretcher:
            return
        self._wanted_speed = speed
        self.statusBar().showMessage(f"Ajustando velocidad a {speed:.0%}…")
        st = self.stretcher

        def done(res, speed=speed):
            if abs(self._wanted_speed - speed) < 1e-6:
                self.player.set_speed_buffers(speed, *res)
                self.statusBar().showMessage(f"Velocidad {speed:.0%}")

        self._tasks.append(run_task(lambda p: st.get(speed), on_done=done,
                                    on_error=self._on_error))

    def _set_vols(self, d: float, b: float, c: float) -> None:
        self.player.vol_drums, self.player.vol_backing, self.player.vol_click = d, b, c

    def _seek_q(self, q: float) -> None:
        if self.sd:
            self.player.seek(self.sd.grid.q_to_time(q))

    def _measure_clicked(self, idx: int, shift: bool) -> None:
        if not self.sd:
            return
        bar = idx + 1
        if shift:
            t = self.transport
            if not t.chk_loop.isChecked():
                t.set_loop_values(bar, bar)
            elif bar < t.loop_a.value():
                t.set_loop_values(bar, t.loop_b.value())
            else:
                t.set_loop_values(t.loop_a.value(), bar)
        else:
            self.player.seek(self.sd.grid.bar_start(idx))

    def _apply_loop(self, enabled: bool, a: int, b: int) -> None:
        if not self.sd:
            return
        if b < a:
            a, b = b, a
        g = self.sd.grid
        self.player.loop = (g.bar_start(a - 1), g.bar_start(b))
        self.player.loop_enabled = enabled
        self.view.set_loop_bars(a - 1 if enabled else -1, b - 1)
        if enabled and not (self.player.loop[0] <= self.player.time < self.player.loop[1]):
            self.player.seek(self.player.loop[0])

    def _loop_from_cursor(self, which: str) -> None:
        if not self.sd:
            return
        bar = int(self.sd.grid.time_to_q(self.player.time) // self.sd.grid.bpb) + 1
        t = self.transport
        a, b = t.loop_a.value(), t.loop_b.value()
        if which == "A":
            a = bar
            b = max(b, bar)
        else:
            b = bar
            a = min(a, bar)
        t.set_loop_values(a, b)

    # ---------------- refresco ----------------
    def _tick(self) -> None:
        if not self.song:
            return
        t = self.player.time
        self.transport.set_position(t, self.player.playing)
        if not self.sd:
            return
        q = self.sd.grid.time_to_q(t) + 1e-3  # evita que un salto exacto caiga en el slot anterior
        self.view.set_position(q, follow=self.player.playing)
        bpb = self.sd.grid.bpb
        bar = int(q // bpb)
        beat = int(math.floor(q)) % bpb
        frac = q - math.floor(q)
        div = self.sd.score.beat_div(int(math.floor(q)))
        slot = min(div - 1, int(frac * div))
        cell = (bar, beat, slot, div)
        if cell == self._last_cell:
            return
        self._last_cell = cell
        self.lbl_now.setText(f"Compás {bar + 1} · {position_label(beat, slot, div)}")
        rows = []
        for (b_, s_, d_), pieces in sorted(self._bar_cells.get(bar, {}).items(),
                                           key=lambda kv: kv[0][0] + kv[0][1] / kv[0][2]):
            txt = f"<b>{position_label(b_, s_, d_)}</b>: {' + '.join(sorted(pieces))}"
            if (b_, s_, d_) == (beat, slot, div):
                txt = f"<span style='color:#e4572e'>{txt}</span>"
            rows.append(txt)
        self.lbl_bar.setText("<br>".join(rows) or "<i>(sin golpes)</i>")

    def closeEvent(self, ev) -> None:
        self.player.close()
        super().closeEvent(ev)
