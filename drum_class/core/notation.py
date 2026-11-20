"""Generación de MusicXML de percusión y render con Verovio.

Voz 1 (plica arriba): caja + hi-hat.  Voz 2 (plica abajo): bombo.
divisions = 12 por negra -> semicorchea = 3, corchea de tresillo = 4.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from xml.sax.saxutils import escape

from .quantize import Score

DIVISIONS = 12
DISPLAY = {  # pieza -> (step, octave, notehead)
    "kick": ("F", 4, None),
    "snare": ("C", 5, None),
    "hihat": ("G", 5, "x"),
    "tom": ("D", 5, None),
    "cymbal": ("A", 5, "x"),
}
VOICES = [("1", ("snare", "hihat", "tom", "cymbal"), "up"), ("2", ("kick",), "down")]

# (div, longitud en slots) -> (duración, tipo, puntillo, tresillo)
DUR = {
    (4, 1): (3, "16th", False, False),
    (4, 2): (6, "eighth", False, False),
    (4, 3): (9, "eighth", True, False),
    (4, 4): (12, "quarter", False, False),
    (3, 1): (4, "eighth", False, True),
    (3, 2): (8, "quarter", False, True),
    (3, 3): (12, "quarter", False, False),
}


@dataclass
class _Item:
    length: int
    pieces: tuple[str, ...] | None  # None = silencio


def _beat_items(slot_map: dict[int, set[str]], div: int) -> list[_Item]:
    note_slots = sorted(slot_map)
    if not note_slots:
        return [_Item(div, None)]
    items = []
    if note_slots[0] > 0:
        items.append(_Item(note_slots[0], None))
    for i, s in enumerate(note_slots):
        nxt = note_slots[i + 1] if i + 1 < len(note_slots) else div
        items.append(_Item(nxt - s, tuple(sorted(slot_map[s]))))
    return items


def _note_xml(item: _Item, div: int, voice: str, stem: str, beam1: str | None,
              beam2: str | None, tuplet: str | None) -> str:
    dur, typ, dot, trip = DUR[(div, item.length)]
    tm = ("<time-modification><actual-notes>3</actual-notes>"
          "<normal-notes>2</normal-notes></time-modification>") if trip else ""
    dot_x = "<dot/>" if dot else ""
    notations = f'<notations><tuplet type="{tuplet}"/></notations>' if tuplet else ""
    if item.pieces is None:
        return (f"<note><rest/><duration>{dur}</duration><voice>{voice}</voice>"
                f"<type>{typ}</type>{dot_x}{tm}{notations}</note>")
    out = []
    for k, piece in enumerate(item.pieces):
        step, octv, head = DISPLAY[piece]
        chord = "<chord/>" if k else ""
        beams = ""
        if k == 0:
            if beam1:
                beams += f'<beam number="1">{beam1}</beam>'
            if beam2:
                beams += f'<beam number="2">{beam2}</beam>'
        nh = f"<notehead>{head}</notehead>" if head else ""
        nt = notations if k == 0 else ""
        out.append(
            f"<note>{chord}<unpitched><display-step>{step}</display-step>"
            f"<display-octave>{octv}</display-octave></unpitched>"
            f"<duration>{dur}</duration><voice>{voice}</voice><type>{typ}</type>{dot_x}{tm}"
            f"<stem>{stem}</stem>{nh}{beams}{nt}</note>")
    return "".join(out)


def _beat_xml(items: list[_Item], div: int, voice: str, stem: str) -> str:
    beamable = [i for i, it in enumerate(items)
                if it.pieces is not None and DUR[(div, it.length)][1] in ("eighth", "16th")]
    b1: dict[int, str] = {}
    b2: dict[int, str] = {}
    if len(beamable) >= 2:
        for k, idx in enumerate(beamable):
            b1[idx] = "begin" if k == 0 else ("end" if k == len(beamable) - 1 else "continue")
            if DUR[(div, items[idx].length)][1] == "16th":
                prev16 = k > 0 and DUR[(div, items[beamable[k - 1]].length)][1] == "16th"
                next16 = (k + 1 < len(beamable)
                          and DUR[(div, items[beamable[k + 1]].length)][1] == "16th")
                if prev16 and next16:
                    b2[idx] = "continue"
                elif next16:
                    b2[idx] = "begin"
                elif prev16:
                    b2[idx] = "end"
                else:
                    b2[idx] = "forward hook" if k == 0 else "backward hook"
    tuplet_beat = div == 3 and not (len(items) == 1 and items[0].length == 3)
    out = []
    for i, it in enumerate(items):
        tup = None
        if tuplet_beat:
            tup = "start" if i == 0 else ("stop" if i == len(items) - 1 else None)
        out.append(_note_xml(it, div, voice, stem, b1.get(i), b2.get(i), tup))
    return "".join(out)


def score_to_musicxml(score: Score, title: str = "", bpm: float | None = None) -> str:
    by_bar = score.hits_by_bar()
    measures = []
    for bar in range(score.num_bars):
        m = [f'<measure number="{bar + 1}">']
        if bar == 0:
            m.append(f"<attributes><divisions>{DIVISIONS}</divisions><key><fifths>0</fifths></key>"
                     f"<time><beats>{score.bpb}</beats><beat-type>4</beat-type></time>"
                     "<clef><sign>percussion</sign><line>2</line></clef></attributes>")
            if bpm:
                m.append('<direction placement="above"><direction-type><metronome>'
                         f"<beat-unit>quarter</beat-unit><per-minute>{round(bpm)}</per-minute>"
                         f'</metronome></direction-type><sound tempo="{round(bpm)}"/></direction>')
        bar_hits = by_bar.get(bar, [])
        for vi, (voice, pieces, stem) in enumerate(VOICES):
            if vi:
                m.append(f"<backup><duration>{score.bpb * DIVISIONS}</duration></backup>")
            vh = [h for h in bar_hits if h.piece in pieces]
            if not vh:
                m.append(f'<note><rest measure="yes"/><duration>{score.bpb * DIVISIONS}</duration>'
                         f"<voice>{voice}</voice></note>")
                continue
            for beat in range(score.bpb):
                gb = bar * score.bpb + beat
                div = score.beat_div(gb)
                slot_map: dict[int, set[str]] = {}
                for h in vh:
                    if h.beat == beat:
                        slot_map.setdefault(h.slot, set()).add(h.piece)
                m.append(_beat_xml(_beat_items(slot_map, div), div, voice, stem))
        m.append("</measure>")
        measures.append("".join(m))
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<score-partwise version="3.1">'
            f"<work><work-title>{escape(title)}</work-title></work>"
            '<part-list><score-part id="P1"><part-name>Batería</part-name></score-part></part-list>'
            f'<part id="P1">{"".join(measures)}</part></score-partwise>')


@dataclass
class RenderedScore:
    pages: list[str]                 # SVG por página
    timemap: list[tuple[float, list[str]]]  # (q en negras, ids de notas que empiezan)


def render_score(musicxml: str, page_width: int = 2400) -> RenderedScore:
    import verovio

    tk = verovio.toolkit()
    tk.setOptions({
        "pageWidth": page_width,
        "pageHeight": 60000,
        "adjustPageHeight": True,
        "scale": 45,
        "breaks": "auto",
        "header": "none",
        "footer": "none",
        "svgViewBox": True,
        "spacingSystem": 10,
    })
    if not tk.loadData(musicxml):
        raise RuntimeError("Verovio no pudo cargar el MusicXML")
    pages = [tk.renderToSVG(p) for p in range(1, tk.getPageCount() + 1)]
    tm = tk.renderToTimemap({"includeRests": False})
    if isinstance(tm, str):
        tm = json.loads(tm)
    timemap = [(float(e["qstamp"]), list(e.get("on", []))) for e in tm if e.get("on")]
    return RenderedScore(pages=pages, timemap=timemap)
