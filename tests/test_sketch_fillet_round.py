"""Sketch Fillet where a line meets a circle or an ellipse (report 20261225-090903): the curve stays whole, the line is
trimmed and the arc touches both."""
import math
from pathlib import Path

import pytest

from omacad.io.exporter import Exporter
from omacad.model.document import Document
from omacad.model.sketch import Sketch
from omacad.model.sketch_extend import crossing_signs, direction, fillet_crossing, line_crossings
from omacad.model.sketch_gaps import open_ends
from omacad.model.sketch_solver import solve_sketch

REPORT = Path(__file__).parent / "data" / "fillet_line_ellipse.omacad"


def _report():
    doc = Exporter.load_project(str(REPORT))
    if doc.active_sketch is None:
        doc.active_sketch = next(iter(doc.sketches.values()))
    doc.active_sketch.solve_profiles()
    return doc


def _round(sk, crossing, toward, radius):
    pt, line, curve = crossing
    return fillet_crossing(sk, pt, line.entity_id, direction(line, pt), curve.entity_id, direction(curve, pt),
                           crossing_signs(line, curve, pt, toward), radius)


def _keyhole(r=10.0, half=6.0, length=30.0):
    """A circle with a flat tongue to the right: two level lines from the circle, closed at the far end."""
    sk = Document().start_sketch("XY")
    circle = sk.add_circle((0.0, 0.0), r)
    x = math.sqrt(r * r - half * half)
    top = sk.add_line((x, half), (length, half))
    sk.add_line((length, half), (length, -half))
    low = sk.add_line((length, -half), (x, -half))
    return sk, circle, top, low


def _touches(sk, arc, line, r):
    """The arc's centre lies its radius from the line and its end on the line; returns the centre."""
    (cx, cy), got, *_ = arc.get_circle_params()
    assert got == pytest.approx(r, abs=1e-6)
    d = direction(line, line.p1)
    assert abs((cx - line.p1[0]) * d[1] - (cy - line.p1[1]) * d[0]) == pytest.approx(r, abs=1e-6)
    assert min(math.dist(arc.p_start, line.p1), math.dist(arc.p_start, line.p2)) < 1e-9
    return cx, cy


def test_line_on_a_circle_is_rounded_exactly_and_the_circle_stays_whole():
    sk, circle, top, low = _keyhole()
    x, r = 8.0, 3.0
    for crossing, y in ((c, c[0][1]) for c in line_crossings(sk)):
        arc, msg = _round(sk, crossing, (x + 1.0, 2.0 * y), r)
        assert arc is not None, msg
        cx, cy = _touches(sk, arc, crossing[1], r)
        # outside the circle, above the tongue: 13 from the centre and 9 from the axis
        assert (cx, abs(cy)) == pytest.approx((math.sqrt(13.0 ** 2 - 9.0 ** 2), 9.0), abs=1e-6)
        assert math.hypot(*arc.p_end) == pytest.approx(10.0, abs=1e-9)
    assert circle.radius == 10.0 and circle in sk.entities
    assert len(sk.profiles) == 2                            # no slivers beside the touching points
    # each notch: the polygon centre - arc centre - Ta - corner, less the circle's and the fillet's sectors
    ox, a, b = math.sqrt(88.0), math.atan2(9.0, math.sqrt(88.0)), math.asin(0.6)
    ring = [(0.0, 0.0), (x, 6.0), (ox, 6.0), (ox, 9.0)]
    polygon = abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(ring, ring[1:] + ring[:1]))) / 2.0
    notch = polygon - 50.0 * (a - b) - r * r / 2.0 * (math.pi / 2.0 - a)
    tongue = 2.0 * (30.0 * 6.0 - x * 6.0 / 2.0 - 50.0 * b)
    assert max(sk.profiles, key=lambda p: max(q[0] for q in p.exterior_pts)).area \
        == pytest.approx(tongue + 2.0 * notch, abs=0.15)    # the circle is drawn with chords


def test_the_reports_ellipse_gets_both_notches_rounded():
    sk = _report().active_sketch
    before = sum(p.area for p in sk.profiles)
    ellipse = sk.get_entity("ellipse_1")
    shape = (ellipse.center, ellipse.major_end, ellipse.minor)
    found = line_crossings(sk)
    assert {c[1].entity_id for c in found} == {"line_2", "line_4"}
    for c in found:
        arc, msg = _round(sk, c, (c[0][0], 2.0 * c[0][1]), 12.9)
        assert arc is not None, msg
        cx, cy = _touches(sk, arc, c[1], 12.9)
        near = min(math.dist((cx, cy), ellipse.point_at(2.0 * math.pi * i / 20000)) for i in range(20000))
        assert near == pytest.approx(12.9, abs=1e-4)        # it touches the ellipse and does not cut into it
    assert (ellipse.center, ellipse.major_end, ellipse.minor) == shape
    assert open_ends(sk) == []                              # nothing is marked as a gap
    assert len(sk.profiles) == 2 and sum(p.area for p in sk.profiles) > before + 1.0


def test_fillet_follows_its_radius_the_circle_and_a_saved_file():
    sk, circle, top, _low = _keyhole()
    solve_sketch(sk)
    crossing = next(c for c in line_crossings(sk) if c[1] is top)
    arc, _msg = _round(sk, crossing, (9.0, 12.0), 3.0)
    solve_sketch(sk)
    assert _touches(sk, arc, top, 3.0) == pytest.approx((math.sqrt(88.0), 9.0), abs=1e-5)   # a solve moves nothing
    assert top.p2 == pytest.approx((30.0, 6.0), abs=1e-6)

    sk = Sketch.from_dict(sk.to_dict())                     # saved and opened again
    arc, top, circle = (sk.get_entity(e.entity_id) for e in (arc, top, circle))
    dim = next(d for d in sk.dimensions if d.target_entity_id == arc.entity_id)
    sk.set_dimension_value(dim.dim_id, 5.0)
    assert _touches(sk, arc, top, 5.0) == pytest.approx((math.sqrt(15.0 ** 2 - 11.0 ** 2), 11.0), abs=1e-5)
    circle.radius = 12.0
    sk.refit_fillets()
    assert _touches(sk, arc, top, 5.0) == pytest.approx((math.sqrt(17.0 ** 2 - 11.0 ** 2), 11.0), abs=1e-5)


def test_a_line_through_the_circle_can_be_rounded_inside_and_too_large_changes_nothing():
    sk = Document().start_sketch("XY")
    sk.add_circle((0.0, 0.0), 10.0)
    sk.add_line((-20.0, 0.0), (20.0, 0.0))
    crossing = next(c for c in line_crossings(sk) if c[0][0] > 0)
    before = sk.to_dict()
    copy = Sketch.from_dict(before)
    big = next(c for c in line_crossings(copy) if c[0][0] > 0)
    assert _round(copy, big, (15.0, 5.0), 500.0)[0] is None
    assert copy.to_dict() == before
    arc, msg = _round(sk, crossing, (5.0, 1.0), 2.0)
    assert arc is not None, msg
    (cx, cy), r, *_ = arc.get_circle_params()
    assert (cx, cy, r) == pytest.approx((math.sqrt(8.0 ** 2 - 2.0 ** 2), 2.0, 2.0), abs=1e-6)


def test_clicking_the_point_or_the_line_and_the_ellipse_rounds_the_notch(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from omacad.ui.viewport.viewport import Viewport3D
    doc = _report()
    sk = doc.active_sketch
    vp = Viewport3D(doc)
    monkeypatch.setattr(type(vp), "prompt_dimension_value",
                        lambda self, *a, on_change=None, **k: (on_change(6.0), (6.0, None))[1])
    try:
        vp.set_sketch_tool("FILLET")
        pt, line, curve = next(c for c in vp._sketch_crossings(sk) if c[0][1] > 0)
        below = (pt[0] + 1.0, pt[1] - 1.0)                  # inside the shapes still means the notch
        vp._fillet_toggle_corner(pt, line.entity_id, curve.entity_id, vp._fillet_quadrant(pt, line, curve, below))
        arc = next(e for e in doc.active_sketch.entities if e.entity_type == "arc")
        assert arc.p_end[0] < pt[0] and arc.p_end[1] > pt[1]
        vp._fillet_line_and_curve(sk.get_entity("ellipse_1"), sk.get_entity("line_4"), (20.0, -38.0))
        assert len([e for e in doc.active_sketch.entities if e.entity_type == "arc"]) == 2
        assert vp._free_endpoints() == []                   # no drag dot that would tear a fillet off the ellipse
        doc.undo()
        assert len([e for e in doc.active_sketch.entities if e.entity_type == "arc"]) == 1
    finally:
        vp.deleteLater()


def test_hovering_anywhere_around_the_point_means_the_notch():
    """Report 20261225-093400: a click a few pixels below the line rounded the filled side instead of the notch."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from omacad.ui.viewport.viewport import Viewport3D
    doc = _report()
    sk = doc.active_sketch
    vp = Viewport3D(doc)
    try:
        vp.resize(1600, 900)
        vp.align_to_plane(sk.plane)
        vp.set_sketch_tool("FILLET")
        for pt, _line, _curve in vp._sketch_crossings(sk):
            sx, sy = vp.world_to_screen(sk.plane.uv_to_world(*pt))[:2]
            for r in (3.0, 8.0, 14.0):
                for k in range(12):
                    p = QPointF(sx + r * math.cos(k * math.pi / 6), sy + r * math.sin(k * math.pi / 6))
                    vp.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, p, p, Qt.MouseButton.NoButton,
                                                  Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
                    assert vp.fillet_hover_signs == (1, 1 if pt[1] > 0 else -1), (pt, r, k)
    finally:
        vp.deleteLater()


def test_the_side_of_a_slanting_line_decides_the_quadrant():
    sk = Document().start_sketch("XY")
    flat = sk.add_line((-20.0, 0.0), (20.0, 0.0))
    steep = sk.add_line((-20.0, -20.0), (20.0, 20.0))
    # the narrow quadrant between 0 and 45 degrees, and the wide one between 45 and 180
    assert crossing_signs(flat, steep, (0.0, 0.0), (9.0, 2.0)) == (1, 1)
    assert crossing_signs(flat, steep, (0.0, 0.0), (2.0, 9.0)) == (-1, 1)
    assert crossing_signs(flat, steep, (0.0, 0.0), (2.0, -9.0)) == (1, -1)


def test_a_line_end_kept_on_the_circle_stays_solved_as_the_sharp_corner():
    from omacad.model.sketch_types import SketchConstraint
    sk, circle, top, _low = _keyhole()
    sk.constraints += [SketchConstraint("k1", "POINT_ON_CIRCLE", [circle.entity_id, top.entity_id], ["p1"]),
                       SketchConstraint("k2", "HORIZONTAL", [top.entity_id]),
                       SketchConstraint("k3", "ORIGIN", [circle.entity_id], ["center"])]
    arc, _msg = _round(sk, next(c for c in line_crossings(sk) if c[1] is top), (9.0, 12.0), 3.0)
    dim = next(d for d in sk.dimensions if d.target_entity_id == circle.entity_id)
    for diameter in (20.0, 24.0):
        sk.set_dimension_value(dim.dim_id, diameter)
        assert solve_sketch(sk, pinned=[(top.entity_id, "p2")]).ok
        y, R = top.p2[1], diameter / 2.0
        assert circle.radius == pytest.approx(R) and top.p1[1] == pytest.approx(y, abs=1e-6)
        assert _touches(sk, arc, top, 3.0) == pytest.approx((math.sqrt((R + 3.0) ** 2 - (y + 3.0) ** 2), y + 3.0), abs=1e-5)


def test_a_remembered_radius_that_is_too_large_starts_at_the_largest_that_fits(monkeypatch):
    """Report 20261225-093959: the box opened with the last radius (30.9), the notch takes 28.4, and nothing said so."""
    import json
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from omacad.ui.settings import get_settings
    from omacad.ui.viewport.viewport import Viewport3D
    data = json.loads((REPORT.parent / "fillet_radius_too_large.json").read_text())
    doc = Document()
    Exporter.apply_dict(doc, data)
    doc.active_sketch = doc.active_sketch or Sketch.from_dict(data["sketches"][0])
    doc.active_sketch.solve_profiles()
    monkeypatch.setitem(get_settings()._data, "fillet_default_radius", 30.9)
    monkeypatch.setattr(type(get_settings()), "set", lambda self, *a: None)
    vp = Viewport3D(doc)
    said, start = [], []
    vp.status_message.connect(said.append)

    def click(answer):
        def box(self, title, label, value, on_change=None, **kw):
            start.append(value)
            on_change(value)
            assert self.fillet_preview is not None          # the arc is shown at once
            on_change(answer or value)
            return answer or value, None
        monkeypatch.setattr(type(vp), "prompt_dimension_value", box)
        sk = doc.active_sketch
        pt, line, curve = next(c for c in vp._sketch_crossings(sk) if c[1].entity_id == "line_6")
        vp._fillet_toggle_corner(pt, "line_6", "ellipse_1", vp._fillet_quadrant(pt, line, curve, pt))
        return [e for e in doc.active_sketch.entities if e.entity_type == "arc"]

    try:
        assert len(click(46.5)) == 1                        # only the fillet that was there before
        most = start[0]
        assert 28.0 < most < 30.0
        assert f"46.5 mm is too large, at most {most:g} mm fits" in said[-2] and f"At most {most:g} mm" in said[-1]
        arcs = click(None)
        assert len(arcs) == 2
        assert arcs[-1].get_circle_params()[1] == pytest.approx(most, abs=1e-6)
        assert open_ends(doc.active_sketch) == []
    finally:
        vp.deleteLater()


def test_the_radius_box_names_the_largest_radius_for_two_clicked_lines_too(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from omacad.ui.settings import get_settings
    from omacad.ui.viewport.viewport import Viewport3D
    doc = Document()
    sk = doc.start_sketch("XY")
    a, b = sk.add_line((0.0, 0.0), (20.0, 0.0)), sk.add_line((0.0, 0.0), (0.0, 10.0))
    monkeypatch.setitem(get_settings()._data, "fillet_default_radius", 50.0)
    monkeypatch.setattr(type(get_settings()), "set", lambda self, *a: None)
    vp = Viewport3D(doc)
    monkeypatch.setattr(type(vp), "prompt_dimension_value", lambda self, t, l, value, **k: (value, None))
    try:
        vp.prompt_fillet_radius(a, b)
        arc = next(e for e in doc.active_sketch.entities if e.entity_type == "arc")
        assert arc.get_circle_params()[1] == pytest.approx(9.95, abs=0.011)   # 99.5 % of the short line
    finally:
        vp.deleteLater()
