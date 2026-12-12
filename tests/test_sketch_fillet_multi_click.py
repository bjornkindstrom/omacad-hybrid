"""Sketch Fillet: plain clicks collect corners while the radius box is open, with a live preview (no Shift)."""
import pytest

from omacad.model.document import Document


def _square(sk):
    pts = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]
    return [sk.add_line(pts[i], pts[(i + 1) % 4]) for i in range(4)]


@pytest.fixture
def view():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from omacad.ui.viewport.viewport import Viewport3D
    doc = Document()
    vp = Viewport3D(doc)
    vp.resize(600, 400)
    yield doc, vp
    vp.deleteLater()


def test_clicks_in_the_open_radius_box_add_corners_and_the_preview_follows(view, monkeypatch):
    doc, vp = view
    sk = doc.start_sketch()
    lines = _square(sk)
    vp.set_sketch_tool("FILLET")
    corners = {tuple(pt): (pt, la, lb) for pt, la, lb, _a, _b in sk.find_corners()}
    seen = []

    def box(self, title, label, value, lo=0.1, hi=2000.0, on_change=None, **kw):
        on_change(3.0)
        seen.append(None if self.fillet_preview is None else len(self.fillet_preview))
        for c in ((0.0, 20.0), (20.0, 20.0)):              # two more plain clicks while the box is open
            pt, la, lb = corners[c]
            self._fillet_toggle_corner(pt, la.entity_id, lb.entity_id)
            seen.append(len(self.fillet_preview))
        pt, la, lb = corners[(20.0, 20.0)]                 # clicking a picked corner again drops it
        self._fillet_toggle_corner(pt, la.entity_id, lb.entity_id)
        seen.append(len(self.fillet_preview))
        return 3.0, None

    monkeypatch.setattr(type(vp), "prompt_dimension_value", box)
    pt, la, lb = corners[(0.0, 0.0)]
    vp._fillet_toggle_corner(pt, la.entity_id, lb.entity_id)   # the first click opens the box
    assert seen[0] > 0 and seen[1] > seen[0] and seen[2] > seen[1] and seen[3] == seen[1]
    arcs = [e for e in doc.active_sketch.entities if e.entity_type == "arc"]
    assert len(arcs) == 2 and vp.fillet_picked == [] and vp.fillet_preview is None
    doc.undo()
    assert not [e for e in doc.active_sketch.entities if e.entity_type == "arc"]   # one undo step for both


def test_cancel_drops_every_picked_corner(view, monkeypatch):
    doc, vp = view
    sk = doc.start_sketch()
    _square(sk)
    vp.set_sketch_tool("FILLET")
    monkeypatch.setattr(type(vp), "prompt_dimension_value", lambda self, *a, **k: None)
    pt, la, lb, _a, _b = sk.find_corners()[0]
    vp._fillet_toggle_corner(pt, la.entity_id, lb.entity_id)
    assert vp.fillet_picked == [] and not [e for e in doc.active_sketch.entities if e.entity_type == "arc"]


def test_inner_corner_where_two_rectangles_cross_is_rounded_in_the_quadrant_under_the_mouse(view, monkeypatch):
    from omacad.model.sketch_extend import line_crossings, crossing_signs
    doc, vp = view
    sk = doc.start_sketch()
    for x0, y0, x1, y1 in ((0, 0, 30, 10), (0, 0, 10, 30)):
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for i in range(4):
            sk.add_line(pts[i], pts[(i + 1) % 4])
    vp.set_sketch_tool("FILLET")
    pt, la, lb = next(c for c in line_crossings(sk) if c[0] == pytest.approx((10.0, 10.0)))
    monkeypatch.setattr(type(vp), "prompt_dimension_value", lambda self, *a, on_change=None, **k: (on_change(3.0), (3.0, None))[1])
    vp._fillet_toggle_corner(pt, la.entity_id, lb.entity_id, crossing_signs(la, lb, pt, (12.0, 12.0)))
    sk = doc.active_sketch
    arc = next(e for e in sk.entities if e.entity_type == "arc")
    assert arc.p_mid[0] > 10.0 and arc.p_mid[1] > 10.0                  # the outside quadrant of the L
    areas = sorted(p.area for p in sk.profiles)
    assert areas == [pytest.approx(100.0), pytest.approx(400.0 + 9.0 - 9.0 * 3.14159265 / 4, abs=0.01)]
    doc.undo()
    assert not [e for e in doc.active_sketch.entities if e.entity_type == "arc"]


def test_crossings_are_x_and_t_junctions_not_plain_corners():
    from omacad.model.sketch_extend import line_crossings
    doc = Document()
    sk = doc.start_sketch()
    _square(sk)
    assert line_crossings(sk) == []
    sk.add_line((10.0, -5.0), (10.0, 25.0))                          # cuts through top and bottom
    assert sorted(c[0] for c in line_crossings(sk)) == [pytest.approx((10.0, 0.0)), pytest.approx((10.0, 20.0))]


def test_near_miss_open_corner_is_found_and_filleted_from_true_intersection(view, monkeypatch):
    """Report 20261212-224048: closing a 5-sided chain left a 0.043 mm gap at the last corner; Fillet must find and
    round that corner along the true lines so the outline closes cleanly."""
    import math
    from omacad.model.sketch_gaps import open_ends

    doc, vp = view
    sk = doc.start_sketch("XY")
    l1 = sk.add_line((-29.191635131835938, 17.09738540649414), (-1.4352996261918394, 39.59570821230923))
    l2 = sk.add_line((12.950687646427841, 40.85196616420538), (48.10223973362922, 21.330534723289517))
    l3 = sk.add_line((51.57776757196457, 1.592985643102434), (47.89915433758714, -2.641604782612852))
    l4 = sk.add_line((39.74788113589813, -6.9836402590649005), (-12.410588545036774, -13.45062363834515))
    l5 = sk.add_line((-26.79984366206987, -2.235930723381447), (-29.191635131835938, 17.054699164211815))
    sk.add_arc(l1.p2, (5.565437963924115, 42.42544954776902), l2.p1)
    sk.add_arc(l2.p2, (54.543754098597944, 12.290029972547599), l3.p1)
    sk.add_arc(l3.p2, (44.22541288588768, -5.56709750771569), l4.p1)
    sk.add_arc(l4.p2, (-21.927855055167033, -10.823389491824079), l5.p1)
    sk.solve_profiles()
    assert sk.profiles == [] and len(open_ends(sk)) == 2

    u1_before = ((l1.p2[0] - l1.p1[0]) / math.dist(l1.p1, l1.p2), (l1.p2[1] - l1.p1[1]) / math.dist(l1.p1, l1.p2))
    u5_before = ((l5.p2[0] - l5.p1[0]) / math.dist(l5.p1, l5.p2), (l5.p2[1] - l5.p1[1]) / math.dist(l5.p1, l5.p2))

    corners = sk.find_corners()
    assert len(corners) == 1
    pt, ca, cb, _ea, _eb = corners[0]
    assert {ca.entity_id, cb.entity_id} == {l1.entity_id, l5.entity_id}

    vp.set_sketch_tool("FILLET")
    monkeypatch.setattr(type(vp), "prompt_dimension_value", lambda self, *a, on_change=None, **k: (on_change(12.9), (12.9, None))[1])
    vp._fillet_toggle_corner(pt, ca.entity_id, cb.entity_id)

    assert len(sk.profiles) == 1 and open_ends(sk) == []
    l1_after, l5_after = sk.get_entity(l1.entity_id), sk.get_entity(l5.entity_id)
    u1_after = ((l1_after.p2[0] - l1_after.p1[0]) / math.dist(l1_after.p1, l1_after.p2),
                (l1_after.p2[1] - l1_after.p1[1]) / math.dist(l1_after.p1, l1_after.p2))
    u5_after = ((l5_after.p2[0] - l5_after.p1[0]) / math.dist(l5_after.p1, l5_after.p2),
                (l5_after.p2[1] - l5_after.p1[1]) / math.dist(l5_after.p1, l5_after.p2))
    assert u1_before[0] * u1_after[0] + u1_before[1] * u1_after[1] == pytest.approx(1.0, abs=1e-12)
    assert u5_before[0] * u5_after[0] + u5_before[1] * u5_after[1] == pytest.approx(1.0, abs=1e-12)
