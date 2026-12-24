"""What a snap shows is kept as a relation, and which relations fit a selection."""
import math

import pytest

from omacad.model.document import Document
from omacad.model.sketch_relations import (fitting_relations, line_auto_relations, point_relations, rect_auto_relations,
                                           release_ground, selection_relations)
from omacad.model.sketch_solver import sketch_freedom, solve_sketch


@pytest.fixture
def doc():
    return Document()


def kinds(specs):
    return [s[0] for s in specs]


def test_a_line_from_the_origin_is_held_there(doc):
    sk = doc.start_sketch("XY")
    line = sk.add_line((0.0, 0.0), (30.0, 0.0))
    specs = line_auto_relations(sk, line)
    assert "HORIZONTAL" in kinds(specs) and "ORIGIN" in kinds(specs)
    assert doc.add_constraints(sk.sketch_id, specs)
    sk.dimensions.clear()
    sk.add_dimension("LENGTH", line.entity_id, 40.0)
    assert solve_sketch(sk).ok
    line = sk.get_entity(line.entity_id)
    assert line.p1 == pytest.approx((0.0, 0.0), abs=1e-6) and line.p2 == pytest.approx((40.0, 0.0), abs=1e-6)
    sketch_freedom(sk)
    assert sk.dof == 0


def test_square_to_another_line_and_middle_are_stored(doc):
    sk = doc.start_sketch("XY")
    base = sk.add_line((10.0, 10.0), (40.0, 20.0))
    square = sk.add_line((40.0, 20.0), (35.0, 35.0))
    assert "PERPENDICULAR" in kinds(line_auto_relations(sk, square))
    mid = sk.add_line((25.0, 15.0), (22.0, 50.0))
    specs = line_auto_relations(sk, mid)
    assert ("MIDPOINT", [mid.entity_id, base.entity_id], ["p1"]) in [tuple(s) for s in specs]


def test_a_touched_line_gives_parallel(doc):
    sk = doc.start_sketch("XY")
    hint = sk.add_line((0.0, 10.0), (30.0, 20.0))
    line = sk.add_line((5.0, 40.0), (35.0, 50.0))
    assert "PARALLEL" in kinds(line_auto_relations(sk, line, hint))
    assert "PARALLEL" not in kinds(line_auto_relations(sk, line))


def test_a_rectangle_centred_on_the_origin_stays_centred(doc):
    sk = doc.start_sketch("XY")
    lines = sk.add_rect((-20.0, -10.0), (20.0, 10.0))
    lines = [e for e in sk.entities if e.entity_type == "line"][:4] if not isinstance(lines, (list, tuple)) else list(lines)
    specs = rect_auto_relations(sk, lines, [], center=(0.0, 0.0))
    assert "CENTERED" in kinds(specs)
    assert doc.add_constraints(sk.sketch_id, specs)
    us = [p[0] for l in sk.entities if l.entity_type == "line" for p in (l.p1, l.p2)]
    assert min(us) + max(us) == pytest.approx(0.0, abs=1e-6)


def test_release_ground_lets_a_figure_move(doc):
    sk = doc.start_sketch("XY")
    line = sk.add_line((0.0, 0.0), (30.0, 5.0))
    doc.add_constraints(sk.sketch_id, [("ORIGIN", [line.entity_id], ["p1"])])
    assert [c.ctype for c in sk.constraints] == ["ORIGIN"]
    assert release_ground(sk, {line.entity_id}) == 0             # still there: nothing to let go of
    line = sk.get_entity(line.entity_id)
    line.p1, line.p2 = (3.0, 2.0), (33.0, 7.0)
    assert release_ground(sk, {line.entity_id}) == 1 and not sk.constraints


def test_a_point_on_an_axis(doc):
    sk = doc.start_sketch("XY")
    p = sk.add_point((0.0, 12.0))
    assert kinds(point_relations(sk, p, "p")) == ["ON_V_AXIS"]


def test_only_relations_that_fit_are_offered(doc):
    sk = doc.start_sketch("XY")
    a, b = sk.add_line((5.0, 5.0), (30.0, 9.0)), sk.add_line((5.0, 25.0), (30.0, 32.0))
    c = sk.add_circle((60.0, 20.0), 5.0)
    assert set(fitting_relations(sk, [a])) == {"HORIZONTAL", "VERTICAL", "ORIGIN", "FIX"}
    two = fitting_relations(sk, [a, b])
    assert {"PARALLEL", "PERPENDICULAR", "EQUAL"} <= set(two) and "CONCENTRIC" not in two and "TANGENT" not in two
    assert "TANGENT" in fitting_relations(sk, [a, c]) and "PARALLEL" not in fitting_relations(sk, [a, c])
    assert doc.add_constraints(sk.sketch_id, [("HORIZONTAL", [a.entity_id], [])])
    a = sk.get_entity(a.entity_id)
    assert not {"HORIZONTAL", "VERTICAL"} & set(fitting_relations(sk, [a]))     # already level: neither is offered


def test_every_offered_relation_can_be_applied(doc):
    """An offer that is then refused would be worse than none."""
    makers = {
        "line": lambda s, o: s.add_line((5.0 + o, 5.0), (30.0 + o, 11.0 + o / 9)),
        "circle": lambda s, o: s.add_circle((60.0 + o, 30.0), 6.0 + o / 10),
        "arc": lambda s, o: s.add_arc((10.0 + o, 60.0), (20.0 + o, 72.0), (30.0 + o, 60.0)),
        "point": lambda s, o: s.add_point((12.0 + o, 90.0)),
        "ellipse": lambda s, o: s.add_ellipse((25.0 + o, 150.0), (40.0 + o, 154.0), 6.0),
        "slot": lambda s, o: s.add_slot((10.0 + o, 110.0), (40.0 + o, 118.0), 5.0),
    }
    refused = []
    names = list(makers)
    combos = [(n,) for n in names] + [(a, b) for i, a in enumerate(names) for b in names[i:]]
    for combo in combos:
        d = Document()
        sk = d.start_sketch("XY")
        ents = [makers[n](sk, 45.0 * i) for i, n in enumerate(combo)]
        for ctype in fitting_relations(sk, ents):
            d2 = Document()
            s2 = d2.start_sketch("XY")
            e2 = [makers[n](s2, 45.0 * i) for i, n in enumerate(combo)]
            if not d2.add_constraints(s2.sketch_id, selection_relations(s2, ctype, e2)):
                refused.append((combo, ctype, d2.last_message))
    assert not refused


def test_dimension_text_is_short_and_exact(doc):
    from omacad.model.dim_layout import dim_value_text
    sk = doc.start_sketch("XY")
    line = sk.add_line((0.0, 0.0), (12.25, 0.0))
    dim = sk.add_dimension("LENGTH", line.entity_id, 12.25)
    dim = dim or sk.dimensions[-1]
    assert dim_value_text(dim) == "12.25"
    dim.value = 40.0
    assert dim_value_text(dim) == "40"
    assert math.isclose(dim.value, 40.0)
