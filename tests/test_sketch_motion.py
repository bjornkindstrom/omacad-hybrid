"""How loose points can move, and moving a held figure anyway."""
import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.sketch_motion import free_directions, let_go


def test_a_loose_line_can_go_anywhere_and_the_sketch_is_untouched():
    sk = Document().start_sketch("XY")
    sk.add_line((5.0, 5.0), (30.0, 9.0))
    sk.dimensions.clear()
    before = sk.to_dict()
    assert [len(d) for _, d in free_directions(sk)] == [2, 2]
    assert sk.to_dict() == before


def test_a_point_on_a_slanted_line_slides_along_it():
    doc = Document()
    sk = doc.start_sketch("XY")
    line = sk.add_line((0.0, 0.0), (40.0, 30.0))
    p = sk.add_point((20.0, 15.0))
    assert doc.add_constraints(sk.sketch_id, [("FIX", [line.entity_id], []), ("POINT_ON_LINE", [p.entity_id, line.entity_id], ["p"])])
    ((_, (d,)),) = free_directions(doc.active_sketch)
    assert abs(d[0]) == pytest.approx(0.8, abs=0.01) and abs(d[1]) == pytest.approx(0.6, abs=0.01)


def test_a_defined_sketch_has_no_arrows():
    doc = Document()
    sk = doc.start_sketch("XY")
    line = sk.add_line((0.0, 0.0), (40.0, 30.0))
    doc.add_constraints(sk.sketch_id, [("FIX", [line.entity_id], [])])
    assert free_directions(doc.active_sketch) == []


def test_only_what_is_in_the_way_is_let_go():
    doc = Document()
    sk = doc.start_sketch("XY")
    a, b = sk.add_line((0.0, 0.0), (40.0, 0.0)), sk.add_line((40.0, 0.0), (40.0, 30.0))
    sk.dimensions.clear()
    assert doc.add_constraints(sk.sketch_id, [("ORIGIN", [a.entity_id], ["p1"]), ("HORIZONTAL", [a.entity_id], []),
                                              ("COINCIDENT", [b.entity_id, a.entity_id], ["p1", "p2"])])
    sk = doc.active_sketch
    a = sk.get_entity(a.entity_id)
    a.p1, a.p2 = (5.0, 8.0), (45.0, 8.0)
    assert let_go(sk, {a.entity_id}) == 1
    assert [c.ctype for c in sk.constraints if c.ctype == "ORIGIN"] == []
    assert {c.ctype for c in sk.constraints} == {"HORIZONTAL", "COINCIDENT"}
    assert sk.get_entity(b.entity_id).p1 == pytest.approx((45.0, 8.0), abs=1e-5)


def test_a_refused_drag_offers_to_let_go_as_one_undo_step():
    QApplication.instance() or QApplication([])
    from omacad.ui.viewport.viewport import Viewport3D
    doc = Document()
    vp = Viewport3D(doc)
    sk = doc.start_sketch("XY")
    line = sk.add_line((0.0, 0.0), (40.0, 0.0))
    assert doc.add_constraints(sk.sketch_id, [("ORIGIN", [line.entity_id], ["p1"])])
    vp.selected_entities = {line.entity_id}
    vp._begin_move(vp.selected_entities)
    vp._apply_move(10.0, 5.0)
    vp._end_move(True, dragged=True)
    assert doc.active_sketch.get_entity(line.entity_id).p1 == pytest.approx((0.0, 0.0))
    assert "Held by 1 relation" in vp.sketch_status_chip()[0]
    assert vp.let_go_and_move()
    assert doc.active_sketch.get_entity(line.entity_id).p1 == pytest.approx((10.0, 5.0)) and not doc.active_sketch.constraints
    doc.undo()
    assert [c.ctype for c in doc.active_sketch.constraints] == ["ORIGIN"]
    vp.deleteLater()


def test_joined_corners_show_their_freedom_too():
    """A rectangle held level by its bottom left corner: the others slide or go anywhere, the held one is still."""
    doc = Document()
    sk = doc.start_sketch("XY")
    lines = sk.add_rect((0.0, 0.0), (80.0, 50.0))
    sk.dimensions.clear()
    corner = next((l, n) for l in lines for n in ("p1", "p2") if getattr(l, n) == (0.0, 0.0))
    assert doc.add_constraints(sk.sketch_id, [("ORIGIN", [corner[0].entity_id], [corner[1]])])
    arrows = {(round(p[0]), round(p[1])): d for p, d in free_directions(doc.active_sketch)}
    assert set(arrows) == {(80, 0), (80, 50), (0, 50)}
    assert len(arrows[(80, 50)]) == 2 and len(arrows[(80, 0)]) == len(arrows[(0, 50)]) == 1
    assert abs(arrows[(80, 0)][0][0]) == pytest.approx(1.0) and abs(arrows[(0, 50)][0][1]) == pytest.approx(1.0)


def test_a_doubled_dimension_does_not_bend_the_arrows():
    """Two equal circles that both have a diameter: the arrows pointed wherever the only push that settled went."""
    doc = Document()
    sk = doc.start_sketch("XY")
    a, b = sk.add_circle((25.0, 25.0), 9.0), sk.add_circle((55.0, 25.0), 9.0)
    sk.dimensions.clear()
    for c in (a, b):
        sk.add_dimension("DIAMETER", c.entity_id, 18.0)
    assert doc.add_constraints(sk.sketch_id, [("EQUAL", [a.entity_id, b.entity_id], [])])
    sk = doc.active_sketch
    sk.add_dimension("DIAMETER", b.entity_id, 18.0) if len(sk.driving_dimensions) < 2 else None
    before = sk.to_dict()
    assert [d for _, d in free_directions(sk)] == [[(1.0, 0.0), (0.0, 1.0)]] * 2
    assert sk.to_dict() == before
