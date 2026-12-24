"""Auto Constrain: a plan that changes nothing, then one undo step."""
import pytest

from omacad.model import sketch_autoconstrain as ac
from omacad.model.document import Document


def loose_box():
    """Four lines drawn by hand: corners and angles nearly right, nothing held."""
    doc = Document()
    sk = doc.start_sketch("XY")
    pts = [(0.02, 0.0), (40.0, 0.03), (40.01, 30.0), (0.0, 30.02)]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        sk.add_line(a, b)
    sk.dimensions.clear()
    return doc, sk


def test_the_plan_defines_the_sketch_and_leaves_it_alone():
    doc, sk = loose_box()
    before = sk.to_dict()
    items = ac.plan(sk)
    assert sk.to_dict() == before
    assert {"COINCIDENT", "HORIZONTAL", "VERTICAL", "ORIGIN", "LENGTH"} <= {i.ctype for i in items}
    assert doc.apply_suggestions(sk.sketch_id, items)
    assert doc.active_sketch.dof == 0
    assert doc.undo()
    assert not doc.active_sketch.constraints and not doc.active_sketch.dimensions


def test_nothing_moves_farther_than_the_tolerance():
    doc, sk = loose_box()
    was = {e.entity_id: (e.p1, e.p2) for e in sk.entities}
    assert doc.apply_suggestions(sk.sketch_id, ac.plan(sk))
    for e in doc.active_sketch.entities:
        for p, q in zip(was[e.entity_id], (e.p1, e.p2)):
            assert p == pytest.approx(q, abs=0.2)


def test_only_relations_or_only_dimensions():
    _, sk = loose_box()
    assert {i.kind for i in ac.plan(sk, dimensions=False)} == {"constraint"}
    assert {i.kind for i in ac.plan(sk, relations=False)} == {"dimension"}


def test_a_defined_sketch_gets_no_suggestions():
    doc, sk = loose_box()
    doc.apply_suggestions(sk.sketch_id, ac.plan(sk))
    assert ac.plan(doc.active_sketch) == []


def test_a_level_slot_is_seen_as_level():
    doc = Document()
    sk = doc.start_sketch("XY")
    sk.add_slot((10.0, 10.0), (40.0, 10.0), 5.0)
    sk.dimensions.clear()
    assert "HORIZONTAL" in {i.ctype for i in ac.plan(sk)}
