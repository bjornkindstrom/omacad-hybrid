"""Offset keeps arcs as arcs, lets radii follow and leaves no broken joints."""
import math

import pytest
from shapely.geometry import Polygon

from omacad.model.document import Document


def rounded_rect(r=3.0, w=40.0, h=24.0):
    d = Document()
    sk = d.start_sketch("XY")
    sk.add_rect((0, 0), (w, h))
    for pt, la, lb, _a, _b in sk.find_corners():
        sk.fillet_corner(la, lb, r, pt)
    return d, sk


def endpoints(entities):
    pts = []
    for e in entities:
        if e.entity_type == "line":
            pts += [e.p1, e.p2]
        elif e.entity_type == "arc":
            pts += [e.p_start, e.p_end]
    return pts


def is_closed_chain(entities, tol=1e-6):
    """Every end point is shared by exactly two elements."""
    pts = endpoints(entities)
    for p in pts:
        if sum(1 for q in pts if math.hypot(p[0] - q[0], p[1] - q[1]) < tol) != 2:
            return False
    return True


def shape_polygon(sk, ids):
    """The outline of some elements as a polygon (arcs sampled)."""
    from omacad.model.sketch_offset import build_chains, to_seg
    chain, closed = build_chains([to_seg(e) for e in sk.entities if e.entity_id in ids])[0]
    pts = []
    for s in chain:
        pts += s.points(64)[:-1]
    return Polygon(pts)


@pytest.mark.parametrize("dist", [-1.0, -2.0, 2.0, 4.0])
def test_rounded_rectangle_offset_follows_the_radii(dist):
    d, sk = rounded_rect(3.0)
    ids = [e.entity_id for e in sk.entities]
    base = shape_polygon(sk, ids)
    new = sk.offset_entities(ids, dist)
    assert [e.entity_type for e in new].count("arc") == 4 and [e.entity_type for e in new].count("line") == 4
    assert is_closed_chain(new), "the offset has broken joints"
    radii = sorted(round(math.hypot(e.p_start[0] - c[0], e.p_start[1] - c[1]), 3)
                   for e in new if e.entity_type == "arc" for c in [e.get_circle_params()[0]])
    assert radii == [pytest.approx(3.0 + dist, abs=1e-3)] * 4
    expected = base.buffer(dist, join_style=1, quad_segs=256).area
    assert shape_polygon(sk, [e.entity_id for e in new]).area == pytest.approx(expected, rel=2e-3)



def test_inward_offset_larger_than_the_radius_drops_the_arcs_and_stays_closed():
    d, sk = rounded_rect(3.0)
    ids = [e.entity_id for e in sk.entities]
    new = sk.offset_entities(ids, -3.5)
    assert all(e.entity_type == "line" for e in new) and len(new) == 4
    assert is_closed_chain(new)
    assert shape_polygon(sk, [e.entity_id for e in new]).area == pytest.approx((40 - 7) * (24 - 7), rel=1e-6)


def radii_of(entities):
    return [e.get_circle_params()[1] for e in entities if e.entity_type == "arc"]


@pytest.mark.parametrize("dist, radius", [(-4.0, 1.0), (-5.0, 5.0), (-8.0, 5.0)])
def test_a_fillet_without_room_keeps_its_radius(dist, radius):
    """Report 20261229-225453: a 100 x 150 rectangle with R5 corners, 5 mm inward, got sharp corners."""
    d, sk = rounded_rect(5.0, 100.0, 150.0)
    new = sk.offset_entities([e.entity_id for e in sk.entities], dist, keep_fillets=True)
    assert radii_of(new) == [pytest.approx(radius, abs=1e-6)] * 4
    assert len(new) == 8 and is_closed_chain(new)
    want = (100 + 2 * dist) * (150 + 2 * dist) - (4 - math.pi) * radius ** 2
    assert shape_polygon(sk, [e.entity_id for e in new]).area == pytest.approx(want, abs=0.02)


def test_a_kept_fillet_shrinks_to_what_fits():
    d, sk = rounded_rect(5.0, 40.0, 24.0)
    new = sk.offset_entities([e.entity_id for e in sk.entities], -9.0, keep_fillets=True)     # 22 x 6 mm is left
    assert radii_of(new) == [pytest.approx(3.0, abs=1e-6)] * 4
    assert is_closed_chain(new) and [e.entity_type for e in new].count("line") == 2
    assert shape_polygon(sk, [e.entity_id for e in new]).area == pytest.approx(16 * 6 + math.pi * 9, abs=0.02)


def test_kept_fillets_in_an_l_shape_turn_the_right_way():
    """Inward the five outer corners lose their radius, outward the inner one does."""
    pts = [(0, 0), (60, 0), (60, 30), (30, 30), (30, 60), (0, 60)]
    for dist, concentric in ((-4.0, 1), (4.0, 5)):
        sk = Document().start_sketch("XY")
        sk.add_loop(pts, closed=True)
        for pt, la, lb, _a, _b in sk.find_corners():
            sk.fillet_corner(la, lb, 3.0, pt)
        new = sk.offset_entities([e.entity_id for e in sk.entities], dist, keep_fillets=True)
        assert sorted(round(r, 6) for r in radii_of(new)) == [3.0] * (6 - concentric) + [7.0] * concentric
        assert is_closed_chain(new)
        poly = shape_polygon(sk, [e.entity_id for e in new])
        w = 60 + 2 * dist
        k = 1 - math.pi / 4
        outer, inner = (3.0, 7.0) if dist < 0 else (7.0, 3.0)
        assert poly.is_valid
        assert poly.area == pytest.approx(w * w - 900 - 5 * k * outer ** 2 + k * inner ** 2, abs=0.05)


def test_an_open_chain_keeps_its_fillet():
    from omacad.model.sketch import SketchArc, SketchLine
    sk = Document().start_sketch("XY")
    sk.entities = [SketchLine("a", (0, 0), (10, 0)), SketchArc("b", (10, 0), (13.5355339, 1.4644661), (15, 5)),
                   SketchLine("c", (15, 5), (15, 25))]
    new = sk.offset_entities(["a", "b", "c"], 6.0, keep_fillets=True)
    assert radii_of(new) == [pytest.approx(4.5, abs=1e-5)]     # half of the 9 mm line that is left
    assert is_open_connected(new)


@pytest.mark.parametrize("checked, arcs", [(True, 4), (False, 0)])
def test_the_offset_box_asks_about_fillets_and_the_preview_follows(checked, arcs):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from omacad.ui.expr_spin import ExprDoubleSpinBox
    from omacad.ui.viewport.viewport import Viewport3D

    app = QApplication.instance() or QApplication([])
    doc, sk = rounded_rect(5.0, 100.0, 150.0)
    viewport = Viewport3D(doc)
    viewport.selected_entities = {e.entity_id for e in sk.entities}
    n0, sizes, errors = len(sk.entities), [], []

    def answer():
        dlg = viewport.value_prompt
        try:
            dlg.findChild(ExprDoubleSpinBox).setValue(-5.0)
            assert dlg.checkbox.isChecked()
            sizes.append(len(viewport.offset_preview))
            dlg.checkbox.setChecked(checked)
            sizes.append(len(viewport.offset_preview))
        except Exception as e:
            errors.append(e)
        dlg.accept()

    QTimer.singleShot(50, answer)
    try:
        viewport.offset_selected()
        assert not errors, errors
        assert (sizes[0] == sizes[1]) is checked      # sharp corners take fewer lines to draw
        assert [e.entity_type for e in sk.entities[n0:]].count("arc") == arcs
    finally:
        viewport.close()
        viewport.deleteLater()
        app.processEvents()


def test_open_chain_of_a_line_an_arc_and_a_line():
    d = Document()
    sk = d.start_sketch("XY")
    sk.entities = []
    from omacad.model.sketch import SketchArc, SketchLine
    sk.entities += [SketchLine("a", (0, 0), (10, 0)), SketchArc("b", (10, 0), (13.5355339, 1.4644661), (15, 5)), SketchLine("c", (15, 5), (15, 15))]
    new = sk.offset_entities(["a", "b", "c"], 2.0)          # to the left of the travel direction
    types = [e.entity_type for e in new]
    assert types.count("line") == 2 and types.count("arc") == 1 and len(new) == 3
    arc = [e for e in new if e.entity_type == "arc"][0]
    centre, radius = arc.get_circle_params()[0], arc.get_circle_params()[1]
    assert radius == pytest.approx(5.0 - 2.0, abs=1e-3)
    line_a = [e for e in new if e.entity_type == "line"][0]
    assert line_a.p1[1] == pytest.approx(2.0) and line_a.p2[1] == pytest.approx(2.0)
    assert is_open_connected(new)


def is_open_connected(entities):
    pts = endpoints(entities)
    shared = [sum(1 for q in pts if math.hypot(p[0] - q[0], p[1] - q[1]) < 1e-6) for p in pts]
    return shared.count(1) == 2 and all(n in (1, 2) for n in shared)


def test_offset_of_a_circle_and_lines_together():
    d = Document()
    sk = d.start_sketch("XY")
    sk.add_circle((50, 50), 5)
    sk.add_rect((0, 0), (10, 10))
    new = sk.offset_entities([e.entity_id for e in sk.entities], -2)
    assert [e.entity_type for e in new].count("circle") == 1
    assert [e.entity_type for e in new if e.entity_type == "circle"][0] == "circle"
    c = [e for e in new if e.entity_type == "circle"][0]
    assert c.radius == pytest.approx(3.0)


@pytest.mark.parametrize("distance", [1.0, -1.0])
def test_open_spline_offset_distance_and_direction(distance):
    from shapely.geometry import LineString, Point
    from omacad.model.sketch import Sketch, SketchSpline

    sk = Document().start_sketch("XY")
    spline = sk.add_spline([(0, 0), (10, 5), (20, -5), (30, 0)])
    before = spline.to_dict()
    new = sk.offset_entities([spline.entity_id], distance)
    assert len(new) == 1 and isinstance(new[0], SketchSpline)
    original = LineString(spline.get_points(64))
    offset = LineString(new[0].get_points())
    assert offset.is_simple
    for point in new[0].get_points():
        assert original.distance(Point(point)) == pytest.approx(abs(distance), abs=0.15, rel=0.08)
    assert offset.hausdorff_distance(original.offset_curve(distance)) < max(0.18, abs(distance) * 0.08)
    # Initial tangent points up and right, so left is up and left.
    assert (new[0].points[0][0] < spline.points[0][0]) == (distance > 0)
    assert (new[0].points[0][1] > spline.points[0][1]) == (distance > 0)
    assert spline.to_dict() == before
    assert len(new[0].points) < len(spline.get_points(64))
    assert Sketch.from_dict(sk.to_dict()).to_dict() == sk.to_dict()


@pytest.mark.parametrize("distance", [1.0, -1.0, 100.0])
@pytest.mark.parametrize("reverse", [False, True])
def test_closed_spline_offset_is_closed_outward_for_positive_distance(distance, reverse):
    from shapely.geometry import LineString

    sk = Document().start_sketch("XY")
    points = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
    spline = sk.add_spline(points[::-1] if reverse else points)
    original = Polygon(spline.get_points(64))
    new = sk.offset_entities([spline.entity_id], distance)
    assert len(new) == 1
    assert new[0].points[0] == new[0].points[-1]
    result = Polygon(new[0].get_points())
    assert result.is_valid
    expected = original.buffer(distance)
    assert result.area == pytest.approx(expected.area, rel=0.03)
    assert LineString(result.exterior).hausdorff_distance(expected.exterior) < max(0.18, abs(distance) * 0.08)


def test_collapsed_and_degenerate_spline_offsets_leave_originals_intact():
    from omacad.model.sketch import SketchSpline

    sk = Document().start_sketch("XY")
    sk.add_spline([(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)])
    sk.entities.extend([SketchSpline("empty", []), SketchSpline("point", [(1, 1)]),
                        SketchSpline("same", [(1, 1), (1, 1)])])
    before = sk.to_dict()
    assert sk.offset_entities([e.entity_id for e in sk.entities], -1000) == []
    assert sk.to_dict() == before


def test_spline_offset_in_mixed_selection_ignores_construction_and_unselected():
    sk = Document().start_sketch("XY")
    spline = sk.add_spline([(0, 0), (5, 8), (10, 0)])
    sk.add_spline([(0, 50), (5, 58), (10, 50)], is_construction=True)
    unselected = sk.add_spline([(0, 80), (5, 88), (10, 80)])
    sk.add_circle((50, 50), 5)
    sk.add_line((50, 0), (60, 0))
    new = sk.offset_entities([e.entity_id for e in sk.entities if e is not unselected], 1)
    assert sorted(e.entity_type for e in new) == ["circle", "line", "spline"]
    assert len({e.entity_id for e in sk.entities}) == len(sk.entities)
    assert spline in sk.entities and unselected in sk.entities


@pytest.mark.parametrize("distance", [1.0, -1000.0, None])
def test_spline_offset_ui_preview_commit_undo_and_empty_result(distance):
    from PySide6.QtWidgets import QApplication
    from omacad.ui.viewport.viewport import Viewport3D

    app = QApplication.instance() or QApplication([])
    doc = Document()
    sk = doc.start_sketch("XY")
    spline = sk.add_spline([(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)])
    viewport = Viewport3D(doc)
    viewport.selected_entities = {spline.entity_id}
    messages = []
    viewport.status_message.connect(messages.append)
    before = sk.to_dict()
    undo_count = len(doc.undo_stack)

    def prompt(*args, **kwargs):
        kwargs["on_change"](1.0)
        assert viewport.offset_preview is not None
        assert sk.to_dict() == before
        return None if distance is None else (distance, None)

    viewport.prompt_dimension_value = prompt
    try:
        viewport.offset_selected()
        assert viewport.offset_preview is None
        if distance == 1.0:
            after = sk.to_dict()
            assert len(sk.entities) == 2
            assert len(doc.undo_stack) == undo_count + 1
            doc.undo()
            assert doc.active_sketch.to_dict() == before
            doc.redo()
            assert doc.active_sketch.to_dict() == after
        else:
            assert sk.to_dict() == before
            assert len(doc.undo_stack) == undo_count
            if distance is not None:
                assert "nothing could be offset" in messages[-1]
    finally:
        viewport.close()
        viewport.deleteLater()
        app.processEvents()


@pytest.mark.parametrize("distance", [5.0, -5.0])
def test_requested_spline_offsets_at_the_entered_distance(distance):
    from shapely.geometry import LineString, Point

    sk = Document().start_sketch("XZ")
    # Lennart's #131 sketch: the curve shown selected in the attached screenshot.
    spline = sk.add_spline([(25, 0), (30, 10), (25, 25),
                            (19.07748031616211, 30.92251968383789), (15, 40)])
    original = LineString(spline.get_points(64))
    new = sk.offset_entities([spline.entity_id], distance)
    assert len(new) == 1
    assert LineString(new[0].get_points()).is_simple
    assert all(original.distance(Point(p)) == pytest.approx(abs(distance), abs=0.25, rel=0.08)
               for p in new[0].get_points())


def test_large_open_spline_offset_keeps_disconnected_parts_separate():
    from shapely.geometry import LineString, MultiLineString

    sk = Document().start_sketch("XY")
    spline = sk.add_spline([(0, 0), (10, 5), (20, -5), (30, 0)])
    target = LineString(spline.get_points(64)).offset_curve(100)
    assert target.geom_type == "MultiLineString"
    new = sk.offset_entities([spline.entity_id], 100)
    assert len(new) == len(target.geoms)
    result = MultiLineString([e.get_points() for e in new])
    assert all(part.is_simple for part in result.geoms)
    assert result.hausdorff_distance(target) < 1.0


def _face_sketch(sketch_id):
    from pathlib import Path
    from omacad.io.exporter import Exporter
    doc_path = str(Path(__file__).parent / "data" / "lid_face_outline.omacad")
    doc = Exporter.load_project(doc_path)
    sk = doc.start_sketch_on_plane(doc.sketches[sketch_id].plane)
    return sk, [e for e in sk.entities if getattr(e, "projected", False)]


def test_lid_outline_is_lines_and_arcs_in_one_chain():
    for sketch_id in ("sketch_5", "sketch_3"):
        sk, proj = _face_sketch(sketch_id)
        assert sorted(e.entity_type for e in proj) == ["arc"] * 4 + ["line"] * 4
        assert sk.connected_entities(proj[0].entity_id) == {e.entity_id for e in proj}


def test_inward_offset_keeps_the_radius():
    sk, proj = _face_sketch("sketch_5")
    new = sk.offset_entities([e.entity_id for e in proj], -2.0)
    assert sorted(e.entity_type for e in new) == ["arc"] * 4 + ["line"] * 4
    want = 86 * 56 - (4 - 3.141592653589793) * 3 ** 2
    assert any(abs(p.area - want) < 0.5 for p in sk.profiles), sorted(round(p.area, 1) for p in sk.profiles if p.area > 1)


def test_concentric_circles_are_not_linked_as_one_chain():
    """Concentric circles share a centre point, not a chain: picking one in Offset/Move must select only that circle."""
    sk = Document().start_sketch("XY")
    inner = sk.add_circle((45.0, 0.0), 7.5)
    outer = sk.add_circle((45.0, 0.0), 12.5)
    c_rect = sk.add_center_rect((0.0, 0.0), (10.0, 5.0))
    c_rect2 = sk.add_center_rect((0.0, 0.0), (15.0, 10.0))
    assert sk.connected_entities(inner.entity_id) == {inner.entity_id}
    assert sk.connected_entities(outer.entity_id) == {outer.entity_id}
    assert sk.connected_entities(c_rect[0].entity_id) == {e.entity_id for e in c_rect}
    assert sk.connected_entities(c_rect2[0].entity_id) == {e.entity_id for e in c_rect2}

