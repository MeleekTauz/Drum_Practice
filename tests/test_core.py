import numpy as np

from drum_class.core.models import Hit
from drum_class.core.notation import render_score, score_to_musicxml
from drum_class.core.quantize import BeatGrid, choose_div, position_label, quantize
from drum_class.core.transcription import transcribe

from .synth import SR, rock_pattern


def _grid(bpm=120.0, bars=4, start=0.5, bpb=4):
    beat = 60 / bpm
    beats = [start + i * beat for i in range(bars * bpb)]
    return BeatGrid(beats, beats[::bpb], bpb, start + bars * bpb * beat + 0.5), beat, start


def test_grid_roundtrip():
    g, beat, start = _grid()
    assert g.time_to_q(start) % 4 == 0  # el primer downbeat cae en inicio de compás
    for t in (0.1, 0.77, 3.3):
        assert abs(g.q_to_time(g.time_to_q(t)) - t) < 1e-9


def test_quantize_positions():
    g, beat, start = _grid()
    q0 = g.time_to_q(start)
    hits = [Hit(start + 0.01, "kick"), Hit(start + beat / 2 - 0.012, "hihat"),
            Hit(start + beat * 1.75, "snare"), Hit(start + beat * 4 + 0.005, "kick")]
    sc = quantize(hits, g)
    pos = [(h.bar, h.beat, h.slot, h.div, h.piece) for h in sc.hits]
    b0 = int(q0 // 4)
    assert (b0, 0, 0, 4, "kick") in pos
    assert (b0, 0, 2, 4, "hihat") in pos
    assert (b0, 1, 3, 4, "snare") in pos
    assert (b0 + 1, 0, 0, 4, "kick") in pos


def test_triplets_detected():
    assert choose_div([0.0, 1 / 3, 2 / 3]) == 3
    assert choose_div([0.0, 0.5]) == 4
    assert choose_div([0.25, 0.75]) == 4


def test_labels():
    assert position_label(0, 0, 4) == "1"
    assert position_label(1, 2, 4) == "2 y"
    assert position_label(2, 3, 4) == "3 a"
    assert position_label(3, 1, 3) == "4 tri"


def test_musicxml_renders():
    g, beat, start = _grid()
    hits = []
    for i in range(16):
        t = start + i * beat
        hits += [Hit(t, "hihat"), Hit(t + beat / 2, "hihat"),
                 Hit(t + beat / 4, "kick") if i % 3 == 0 else Hit(t, "kick")]
        if i % 2:
            hits.append(Hit(t, "snare"))
    # un beat con tresillos
    hits += [Hit(start + 8 * beat + k * beat / 3, "snare") for k in range(3)]
    sc = quantize(hits, g)
    xml = score_to_musicxml(sc, "test", 120)
    r = render_score(xml)
    assert r.pages and "<svg" in r.pages[0]
    assert len(r.timemap) > 10
    assert all(ids for _, ids in r.timemap)


def _match(found, expected, tol=0.03):
    ok = 0
    used = set()
    for t, p in expected:
        for i, h in enumerate(found):
            if i not in used and h.piece == p and abs(h.time - t) < tol:
                used.add(i)
                ok += 1
                break
    return ok, len(found) - len(used)


def test_transcription_synthetic():
    y, expected, *_ = rock_pattern(bars=8)
    hits = transcribe(y, SR)
    for piece in ("kick", "snare", "hihat"):
        exp = [e for e in expected if e[1] == piece]
        got = [h for h in hits if h.piece == piece]
        ok, false_pos = _match(got, exp)
        recall = ok / len(exp)
        print(piece, f"recall={recall:.2f} falsos={false_pos}")
        assert recall >= 0.9, piece
        assert false_pos <= 0.1 * len(exp), piece
