"""Vista de partitura: SVG de Verovio en QWebEngineView con cursor y resaltado."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QFile, QIODevice, QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView

from ..core.notation import RenderedScore

_TEMPLATE = """<!doctype html><html><head><meta charset="utf-8">
<style>
 html,body{margin:0;background:#fdfcf8;font-family:sans-serif}
 #pages{padding:12px 20px 200px}
 #pages svg{width:100%;height:auto;display:block;margin-bottom:8px}
 g.note.playing, g.note.playing *{fill:#e4572e !important;stroke:#e4572e !important;color:#e4572e}
 g.measure.loop > g.staff > path{stroke:#2a9d8f}
 g.note.hover, g.note.hover *{fill:#2b7de9 !important;stroke:#2b7de9 !important;color:#2b7de9}
 #pages{cursor:pointer}
 #hoverline{position:absolute;width:2px;background:rgba(43,125,233,.45);pointer-events:none;
   display:none;border-radius:2px}
 #tip{position:fixed;padding:3px 8px;background:#2b7de9;color:#fff;font-size:12px;border-radius:4px;
   pointer-events:none;display:none;white-space:nowrap}
 #cursor{position:absolute;width:3px;background:rgba(228,87,46,.55);pointer-events:none;
   display:none;border-radius:2px;transition:left 40ms linear}
 #loopbox{position:absolute;background:rgba(42,157,143,.12);pointer-events:none;display:none}
</style>
<script>__QWEBCHANNEL__</script>
</head><body>
<div id="pages">__PAGES__</div><div id="cursor"></div><div id="hoverline"></div><div id="tip"></div>
<script>
const TM = __TIMEMAP__;   // [[q, [ids]], ...]
let bridge = null;
new QWebChannel(qt.webChannelTransport, ch => { bridge = ch.objects.bridge; });
const measures = Array.from(document.querySelectorAll('g.measure'));
const idToQ = {};
TM.forEach(([q, ids]) => ids.forEach(id => idToQ[id] = q));
const cursor = document.getElementById('cursor');
let lastIdx = -1, lit = [];

function findIdx(q){ let lo=0, hi=TM.length-1, r=-1;
  while(lo<=hi){ const m=(lo+hi)>>1; if(TM[m][0] <= q+1e-6){ r=m; lo=m+1;} else hi=m-1; } return r; }
function elRect(id){ const e=document.getElementById(id); return e ? e.getBoundingClientRect() : null; }
function staffRect(id){ const e=document.getElementById(id); if(!e) return null;
  const m=e.closest('g.measure'); const s=m && m.querySelector('g.staff');
  return (s||m||e).getBoundingClientRect(); }

function setQ(q, follow){
  const i = findIdx(q);
  if(i !== lastIdx){
    lit.forEach(e => e.classList.remove('playing')); lit = [];
    if(i >= 0) TM[i][1].forEach(id => { const e=document.getElementById(id); if(e){ e.classList.add('playing'); lit.push(e);} });
    lastIdx = i;
  }
  if(i < 0){ cursor.style.display='none'; return; }
  const r0 = elRect(TM[i][1][0]); const st = staffRect(TM[i][1][0]);
  if(!r0 || !st){ return; }
  let x = r0.left + r0.width/2;
  if(i+1 < TM.length){
    const r1 = elRect(TM[i+1][1][0]);
    if(r1 && Math.abs(r1.top - r0.top) < st.height*1.5){
      const f = (q - TM[i][0]) / (TM[i+1][0] - TM[i][0]);
      x = x + Math.max(0, Math.min(1, f)) * ((r1.left + r1.width/2) - x);
    }
  }
  cursor.style.display='block';
  cursor.style.left = (x + window.scrollX) + 'px';
  cursor.style.top = (st.top + window.scrollY - 12) + 'px';
  cursor.style.height = (st.height + 24) + 'px';
  if(follow){
    const vh = window.innerHeight;
    if(st.top < 40 || st.bottom > vh - 40) window.scrollTo({top: st.top + window.scrollY - vh*0.25, behavior:'smooth'});
  }
}
function setLoop(a, b){ measures.forEach((m,k) => m.classList.toggle('loop', a>=0 && k>=a && k<=b)); }
// ---- clic / hover: la nota (grupo de golpes simultáneos) más cercana al ratón ----
const BPB = __BPB__;
let geo = null;  // [{i, x, y, top, h}] en coordenadas de documento; se invalida al redimensionar
function geometry(){
  if(geo) return geo;
  geo = [];
  TM.forEach(([q, ids], i) => {
    const r = elRect(ids[0]); const st = staffRect(ids[0]);
    if(r && st) geo.push({i, x: r.left + r.width/2 + scrollX, y: st.top + st.height/2 + scrollY,
                          top: st.top + scrollY, h: st.height});
  });
  return geo;
}
window.addEventListener('resize', () => { geo = null; });
function nearest(ev){
  const x = ev.clientX + scrollX, y = ev.clientY + scrollY;
  let best = null, bd = Infinity;
  for(const g of geometry()){
    const dy = Math.abs(y - g.y);
    if(dy > g.h * 1.6) continue;          // solo el sistema (renglón) bajo el ratón
    const d = Math.abs(x - g.x) + dy * 0.2;
    if(d < bd){ bd = d; best = g; }
  }
  return best;
}
function label(q){
  const bar = Math.floor(q / BPB) + 1, beat = Math.floor(q) % BPB + 1, f = q - Math.floor(q);
  const sub = f < 0.01 ? '' : Math.abs(f-0.5) < 0.01 ? ' y' : Math.abs(f-0.25) < 0.01 ? ' e'
            : Math.abs(f-0.75) < 0.01 ? ' a' : Math.abs(f-1/3) < 0.02 ? ' tri' : Math.abs(f-2/3) < 0.02 ? ' let' : '';
  return `Compás ${bar} · ${beat}${sub}`;
}
let hovered = [], hoverIdx = -1, raf = 0;
const hl = document.getElementById('hoverline'), tip = document.getElementById('tip');
function clearHover(){ hovered.forEach(e => e.classList.remove('hover')); hovered = []; hoverIdx = -1;
  hl.style.display = 'none'; tip.style.display = 'none'; }
document.addEventListener('mousemove', ev => {
  if(raf) return;
  raf = requestAnimationFrame(() => {
    raf = 0;
    const g = nearest(ev);
    if(!g){ clearHover(); return; }
    if(g.i !== hoverIdx){
      clearHover(); hoverIdx = g.i;
      TM[g.i][1].forEach(id => { const e = document.getElementById(id); if(e){ e.classList.add('hover'); hovered.push(e); } });
      hl.style.display = 'block'; hl.style.left = (g.x - 1) + 'px';
      hl.style.top = (g.top - 8) + 'px'; hl.style.height = (g.h + 16) + 'px';
      tip.textContent = label(TM[g.i][0]) + (ev.shiftKey ? '  (Shift: loop)' : '');
    }
    tip.style.display = 'block'; tip.style.left = (ev.clientX + 14) + 'px'; tip.style.top = (ev.clientY + 16) + 'px';
  });
});
document.addEventListener('mouseleave', clearHover);
document.addEventListener('click', ev => {
  if(!bridge) return;
  if(ev.shiftKey){                       // Shift+clic: marcar loop por compases
    let m = ev.target.closest('g.measure');
    if(!m){ const g = nearest(ev); const e = g && document.getElementById(TM[g.i][1][0]); m = e && e.closest('g.measure'); }
    if(m) bridge.seekMeasure(measures.indexOf(m), true);
    return;
  }
  const g = nearest(ev);
  if(g){ bridge.seekQ(TM[g.i][0]); return; }
  const m = ev.target.closest('g.measure');   // compás sin notas (silencio)
  if(m) bridge.seekMeasure(measures.indexOf(m), false);
});
</script></body></html>"""


def _qwebchannel_js() -> str:
    f = QFile(":/qtwebchannel/qwebchannel.js")
    if not f.open(QIODevice.ReadOnly):
        return ""
    data = bytes(f.readAll()).decode("utf-8")
    f.close()
    return data


class _Bridge(QObject):
    seekQRequested = Signal(float)
    measureClicked = Signal(int, bool)

    @Slot(float)
    def seekQ(self, q: float) -> None:
        self.seekQRequested.emit(q)

    @Slot(int, bool)
    def seekMeasure(self, idx: int, shift: bool) -> None:
        self.measureClicked.emit(idx, shift)


class ScoreView(QWebEngineView):
    seekQRequested = Signal(float)
    measureClicked = Signal(int, bool)   # índice compás, shift presionado

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bridge = _Bridge()
        self._bridge.seekQRequested.connect(self.seekQRequested)
        self._bridge.measureClicked.connect(self.measureClicked)
        self._channel = QWebChannel(self.page())
        self._channel.registerObject("bridge", self._bridge)
        self.page().setWebChannel(self._channel)
        self._ready = False
        self.loadFinished.connect(lambda ok: setattr(self, "_ready", ok))
        self.setHtml("<html><body style='font-family:sans-serif;color:#888;padding:40px'>"
                     "<h2>Pulsa <span style='color:#e4572e'>📂 Abrir canción…</span> arriba a la izquierda</h2>"
                     "o <b>pega un link de YouTube</b> en el campo de arriba, o arrastra un archivo de audio "
                     "(mp3, wav, flac, ogg) a esta ventana.</body></html>")

    def show_score(self, rendered: RenderedScore, html_path: Path, beats_per_bar: int = 4) -> None:
        html = (_TEMPLATE.replace("__QWEBCHANNEL__", _qwebchannel_js())
                .replace("__BPB__", str(int(beats_per_bar)))
                .replace("__TIMEMAP__", json.dumps(rendered.timemap))
                .replace("__PAGES__", "\n".join(rendered.pages)))
        html_path.write_text(html, encoding="utf-8")
        self._ready = False
        self.load(QUrl.fromLocalFile(str(html_path)))

    def set_position(self, q: float, follow: bool = True) -> None:
        if self._ready:
            self.page().runJavaScript(f"setQ({q:.4f},{'true' if follow else 'false'})")

    def set_loop_bars(self, a: int, b: int) -> None:
        if self._ready:
            self.page().runJavaScript(f"setLoop({a},{b})")
