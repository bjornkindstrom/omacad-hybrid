"""Export Sketch as DXF: exact lines, circles and arcs; other curves as polylines."""
from types import SimpleNamespace

import pytest

from omacad.io.dxf import sketch_to_dxf
from omacad.model.sketch import SketchArc, SketchCircle, SketchEllipse, SketchLine, SketchPoint


def parse(text):
    lines = text.splitlines()
    pairs = list(zip(lines[::2], lines[1::2]))
    out = []
    for code, value in pairs[pairs.index(("2", "ENTITIES")) + 1:]:
        if code == "0":
            out.append((value, {}))
        elif out:
            out[-1][1][int(code)] = value
    return [(k, v) for k, v in out if k not in ("ENDSEC", "EOF")]


def dxf(*entities):
    return parse(sketch_to_dxf(SimpleNamespace(entities=list(entities))))


def test_line_and_circle_keep_their_numbers():
    (k1, line), (k2, circle) = dxf(SketchLine("a", (0, 1), (30, 2.5)), SketchCircle("b", (5, 6), 7.25))
    assert (k1, k2) == ("LINE", "CIRCLE")
    assert [float(line[c]) for c in (10, 20, 11, 21)] == [0, 1, 30, 2.5]
    assert [float(circle[c]) for c in (10, 20, 40)] == [5, 6, 7.25]


@pytest.mark.parametrize("start, mid, end, angles", [
    ((10, 0), (7.0710678, 7.0710678), (0, 10), (0, 90)),        # drawn counter-clockwise
    ((0, 10), (7.0710678, 7.0710678), (10, 0), (0, 90)),        # the same arc drawn clockwise
    ((10, 0), (-10, 0), (0, -10), (0, 270)),                    # more than half a turn
])
def test_arcs_run_counter_clockwise(start, mid, end, angles):
    (kind, arc), = dxf(SketchArc("a", start, mid, end))
    assert kind == "ARC" and float(arc[40]) == pytest.approx(10, abs=1e-5)
    assert (float(arc[50]) % 360, float(arc[51]) % 360) == pytest.approx(angles, abs=1e-4)


def test_other_curves_are_closed_polylines_and_helpers_stay_out():
    out = dxf(SketchEllipse("e", (0, 0), (20, 0), 10), SketchPoint("p", (1, 1)),
              SketchLine("c", (0, 0), (5, 5), is_construction=True))
    assert out[0][0] == "POLYLINE" and out[0][1][70] == "1" and out[-1][0] == "SEQEND"
    assert {k for k, _ in out} == {"POLYLINE", "VERTEX", "SEQEND"}
    assert sketch_to_dxf(SimpleNamespace(entities=[])) == ""
