"""Inspect > Print Check: each finding against a shape whose answer is known exactly."""
import math
from types import SimpleNamespace

import manifold3d as m3d
import pytest

from omacad.model import print_check as pc

BOX = m3d.Manifold.cube


def body(solid, name="Part"):
    return SimpleNamespace(body_id=name, name=name, manifold=solid)


def kinds(*solids, **options):
    return [i.kind for i in pc.check_bodies([body(s, f"P{n}") for n, s in enumerate(solids)], **options)]


def test_a_plain_box_has_nothing_to_report_also_when_it_floats():
    assert kinds(BOX((20, 20, 10))) == []
    assert kinds(BOX((20, 20, 10)).translate((0, 0, 40))) == []


def test_a_table_top_is_an_overhang_of_exactly_its_free_underside():
    table = BOX((10, 10, 10)) + BOX((30, 10, 5)).translate((0, 0, 10))
    issue, = pc.check_bodies([body(table)])
    assert issue.kind == "overhang" and "flat ceiling" in issue.text
    assert issue.value == pytest.approx(200.0)


def test_the_angle_limit_decides_about_a_cone():
    def cone(deg):              # standing on its small end, leaning out `deg` from upright
        return m3d.Manifold.cylinder(10, 10, 10 + 10 * math.tan(math.radians(deg)), 96)
    assert kinds(cone(45)) == []
    assert kinds(cone(50)) == ["overhang"]
    assert kinds(cone(50), overhang_deg=55) == []


def test_thin_wall_is_measured_and_a_sharp_edge_is_not_one():
    cup = BOX((20, 20, 20)) - BOX((18.8, 18.8, 20)).translate((0.6, 0.6, 2))
    issue, = pc.check_bodies([body(cup)])
    assert issue.kind == "thin" and issue.value == pytest.approx(0.6, abs=1e-6)
    assert kinds(cup, min_wall=0.5) == []
    wedge = m3d.Manifold.hull_points([(0, 0, 0), (20, 0, 0), (0, 20, 0), (20, 20, 0), (0, 0, 5), (0, 20, 5)])
    assert kinds(wedge) == []


def test_a_thin_spot_under_a_large_face_is_found():
    plate = BOX((60, 60, 5)) - BOX((8, 8, 5)).translate((40, 12, 0.4))
    assert [i.kind for i in pc.check_bodies([body(plate)]) if i.kind == "thin"] == ["thin"]


def test_loose_pieces_overlap_and_touching_bodies():
    two = BOX((5, 5, 5)) + BOX((5, 5, 5)).translate((10, 0, 0))
    issue, = pc.check_bodies([body(two)])
    assert issue.kind == "loose" and issue.value == 2
    a = BOX((10, 10, 10))
    issue, = pc.check_bodies([body(a, "A"), body(a.translate((8, 0, 0)), "B")])
    assert issue.kind == "overlap" and issue.body_ids == ("A", "B") and issue.value == pytest.approx(200.0)
    assert kinds(a, a.translate((10, 0, 0))) == []


def test_a_closed_cavity_is_not_a_loose_piece_but_a_ball_inside_it_is():
    hollow = BOX((20, 20, 20)) - BOX((10, 10, 10)).translate((5, 5, 5))
    assert "loose" not in kinds(hollow)
    assert "loose" in kinds(hollow + BOX((4, 4, 4)).translate((8, 8, 8)))


def test_size_may_turn_a_quarter_but_not_lie_down():
    assert kinds(BOX((100, 200, 10)), bed=(210, 110, 50)) == []
    assert kinds(BOX((10, 10, 60)), bed=(210, 110, 50)) == ["size"]


def test_a_body_without_a_solid_is_reported_and_marks_become_one_mesh():
    assert kinds(m3d.Manifold()) == ["solid"]
    table = BOX((10, 10, 10)) + BOX((30, 10, 5)).translate((0, 0, 10))
    mesh = pc.highlight_mesh(pc.check_bodies([body(table)]))
    assert len(mesh.vertices) == mesh.color_ranges[0][1] > 0
    assert pc.highlight_mesh([]) is None
