"""Split Body with pins, loose pins or a dovetail (model/split_joint.py)."""
import json
import math

import manifold3d as m3d
import numpy as np
import pytest

from omacad.io.exporter import Exporter
from omacad.model import split_joint as sj
from omacad.model.document import Document

UP = ([0, 0, 20], [0, 0, 1])


def block():
    return m3d.Manifold.cube((60, 30, 40))


def area(diameter):
    n = sj._segments()
    return n / 2 * (diameter / 2) ** 2 * math.sin(2 * math.pi / n)


@pytest.mark.parametrize("on", ["back", "front"])
def test_pins_reach_into_the_other_half_with_the_clearance_around_them(on):
    joint = sj.plan(block(), *UP, dict(style="pins", on=on, diameter=5, depth=8, count=2, clearance=0.2))
    front, back = sj.halves(block(), *UP, joint)
    holder, other = (front, back) if on == "front" else (back, front)
    z = 20 + 4 if on == "back" else 20 - 4
    assert holder.slice(z).area() == pytest.approx(2 * area(5), rel=1e-6)
    assert 60 * 30 - other.slice(z).area() == pytest.approx(2 * area(5.4), rel=1e-6)
    lo, hi = holder.bounding_box()[2], holder.bounding_box()[5]
    assert (hi if on == "back" else lo) == pytest.approx(28 if on == "back" else 12)
    assert (front ^ back).volume() == pytest.approx(0, abs=1e-6)


def test_loose_pins_fill_both_holes_and_stand_beside_the_model():
    joint = sj.plan(block(), *UP, dict(style="loose", diameter=6, depth=7, count=3, clearance=0.1))
    front, back = sj.halves(block(), *UP, joint)
    for half, z in ((front, 24), (back, 16)):
        assert 60 * 30 - half.slice(z).area() == pytest.approx(3 * area(6.2), rel=1e-6)
    pins = sj.loose_pins(joint)
    x0, y0, z0, x1, y1, z1 = pins.bounding_box()
    assert len(pins.decompose()) == 3 and z0 == pytest.approx(0) and z1 == pytest.approx(14) and x0 > 60
    assert pins.slice(7).area() == pytest.approx(3 * area(6), rel=1e-6)


@pytest.mark.parametrize("turn", [False, True])
def test_a_dovetail_slides_out_sideways_but_not_straight_up(turn):
    joint = sj.plan(block(), *UP, dict(style="dovetail", depth=6, clearance=0.2, turn=turn))
    front, back = sj.halves(block(), *UP, joint)
    width = (30 if turn else 60) / 3
    assert joint["slide"]["width"] == pytest.approx(width)
    length = 60 if turn else 30
    assert back.slice(20 + 3).area() == pytest.approx((width + 2 * 3 * sj.FLARE) * length, rel=1e-6)
    assert (front ^ back).volume() == pytest.approx(0, abs=1e-6)
    side = (25, 0, 0) if turn else (0, 25, 0)
    assert (front.translate(side) ^ back).volume() == pytest.approx(0, abs=1e-6)
    assert (front.translate((0, 0, 3)) ^ back).volume() > 1


def test_a_dovetail_follows_the_outside_of_the_model():
    ball = m3d.Manifold.sphere(30, 96)
    joint = sj.plan(ball, [0, 0, 3], [0, 0, 1], dict(style="dovetail"))
    front, back = sj.halves(ball, [0, 0, 3], [0, 0, 1], joint)
    assert ((front + back) - ball).volume() == pytest.approx(0, abs=1e-3)       # nothing sticks out


def test_pins_keep_material_around_them():
    ball = m3d.Manifold.sphere(20, 96)
    joint = sj.plan(ball, [0, 0, 5], [0, 0, 1], dict(style="loose", count=4))
    r = joint["diameter"] / 2 + joint["clearance"] + 0.85 * sj.WALL
    for x, y in joint["spots"]:
        probe = m3d.Manifold.cylinder(2 * 9, r, r, 48, True).translate((x, y, 0))
        _, _, to_world = sj.plane_frame(np.array([0, 0, 5.0]), np.array([0, 0, 1.0]))
        assert (probe.transform(to_world) - ball).volume() < 1e-2 * probe.volume()


def test_a_thin_wall_says_there_is_no_room():
    box = block() - m3d.Manifold.cube((57, 27, 40)).translate((1.5, 1.5, 2))
    with pytest.raises(sj.NoRoom, match="lip joint"):
        sj.plan(box, *UP, dict(style="pins"))
    with pytest.raises(sj.NoRoom, match="too wide"):
        sj.plan(block(), *UP, dict(style="dovetail", width=59))


# ---- As a step -----------------------------------------------------------------------------------------------
def split(joint):
    doc = Document()
    body = doc.add_box(60, 30, 40)
    lo = np.array(body.manifold.bounding_box()[:3])
    plane = doc.add_construction_plane(doc.origin_planes["XY"], float(lo[2]) + 20.0)
    step = doc.split_body(body.body_id, plane, joint=joint)
    return doc, body.body_id, step


def volumes(doc):
    return sorted(round(b.manifold.volume(), 4) for b in doc.bodies.values())


def test_split_is_one_undo_step_and_survives_the_file():
    doc, first, step = split(dict(style="loose", count=2))
    assert len(doc.bodies) == 3 and len(doc.undo_stack) == 3
    before = volumes(doc)
    again = Document()
    Exporter.apply_dict(again, json.loads(json.dumps(Exporter.document_to_dict(doc))))
    assert volumes(again) == before
    doc.undo()
    assert len(doc.bodies) == 1
    doc.redo()
    assert volumes(doc) == before


def test_editing_the_joint_changes_both_halves_and_the_loose_pins():
    doc, first, step = split(dict(style="loose", count=2))
    index = lambda: next(i for i, f in enumerate(doc.timeline.features) if f.feature_id == step.feature_id)
    source = doc.bodies[first].manifold + doc.bodies[step.result_body_id].manifold
    origin, normal = step.plane_origin, step.plane_normal
    whole = m3d.Manifold.cube((60, 30, 40)).translate(tuple(source.bounding_box()[:3]))

    thick = sj.plan(whole, origin, normal, dict(style="loose", count=3, diameter=8))
    assert doc.edit_feature(index(), joint=thick)
    pins = next(b for i, b in doc.bodies.items() if i not in (first, step.result_body_id))
    assert len(pins.manifold.decompose()) == 3
    a, b = doc.bodies[first].manifold, doc.bodies[step.result_body_id].manifold
    assert a.volume() == pytest.approx(b.volume(), rel=1e-6)                     # cut in the middle, holes alike

    assert doc.edit_feature(index(), joint=sj.plan(whole, origin, normal, dict(style="dovetail")))
    assert len(doc.bodies) == 2 and not any(f.feature_type == "split_pins" for f in doc.timeline.features)
    a, b = doc.bodies[first].manifold, doc.bodies[step.result_body_id].manifold
    assert (a ^ b).volume() == pytest.approx(0, abs=1e-4) and a.volume() < b.volume()
    doc.undo()
    assert len(doc.bodies) == 3
    doc.redo()
    assert doc.edit_feature(index(), joint=None)
    assert sum(volumes(doc)) == pytest.approx(60 * 30 * 40, rel=1e-6)


def test_a_half_can_be_split_again():
    doc, first, step = split(dict(style="pins", count=2))
    joint = dict(style="pins", count=1, diameter=4, depth=6)
    half = doc.bodies[first].manifold.bounding_box()
    plane = doc.add_construction_plane(doc.origin_planes["YZ"], (half[0] + half[3]) / 2)
    doc.split_body(first, plane, joint=joint)
    assert len(doc.bodies) == 3 and not any(f.error for f in doc.timeline.features)
    solids = [b.manifold for b in doc.bodies.values()]
    assert all((solids[i] ^ solids[j]).volume() < 1e-4 for i in range(3) for j in range(i))


def test_deleting_the_split_takes_the_loose_pins_along():
    doc, first, step = split(dict(style="loose", count=2))
    index = next(i for i, f in enumerate(doc.timeline.features) if f.feature_id == step.feature_id)
    doc.delete_feature(index)
    assert not any(f.feature_type == "split_pins" for f in doc.timeline.features)


def test_exact_bodies_get_the_joint_too():
    from omacad.model import brep
    from omacad.ui.settings import get_settings
    get_settings().set("brep_bodies", True)
    if not brep.active():
        pytest.skip("no OpenCascade here")
    doc, first, step = split(dict(style="pins", count=2))
    a, b = doc.bodies[first].manifold, doc.bodies[step.result_body_id].manifold
    assert (a ^ b).volume() == pytest.approx(0, abs=1e-4) and b.volume() > 60 * 30 * 20
