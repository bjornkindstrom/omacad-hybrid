"""Every kind of lid: it goes on, sits free, and something holds it when it is pulled off."""
import runpy
from pathlib import Path

import manifold3d as m3d
import pytest

from omacad.model.document import Document
from omacad.model.features.lid import LidFeature
from omacad.model.features.primitives import BoxFeature
from omacad.model.game_insert import plan as P
from omacad.model.game_insert import solids

EXAMPLES = Path(__file__).parents[1] / "omacad" / "scripting" / "examples"


class Ctx:
    circle_segments, sphere_segments, preview, name, changed = 96, 48, False, "Box", None

    def __init__(self):
        self.made = []

    def solid(self, solid, *_a, **_k):
        self.made.append(solid)
        return solid

    def group(self, *_a, **_k):
        pass

    log = group


def script(name, **values):
    mod = runpy.run_path(str(EXAMPLES / f"{name}.py"))
    ctx = Ctx()
    mod["run"](ctx, {**{p["name"]: p["default"] for p in mod["PARAMS"]}, **values})
    return ctx.made


def hit(box, lid, x=0.0, z=0.0, turn=0.0):
    return (box ^ lid.rotate([0, 0, turn]).translate([x, 0, z])).volume()


def row(lock=True, **values):
    doc = Document()
    got = doc.add_box_row(**{**dict(count=1, has_lid=True, lip_height=2.2, outer_round=2.0, inner_round=1.0, lid_lock=lock), **values})
    return got[0].manifold, got[1].manifold


# ---- Box in a Row ------------------------------------------------------------------------------------------------------
SIZES = [{}, dict(length=35.0, width=30.0), dict(length=150.0, width=90.0), dict(clearance=0.3), dict(wall_thickness=1.2), dict(lid_top=3.0, lip_height=3.2),
         dict(lid_top=1.2), dict(lid_top=1.6, clearance=0.3), dict(honeycomb=True), dict(inner_round=5.0, inner_round_kind="chamfer"), dict(outer_round=6.0, inner_round=4.0)]


@pytest.mark.parametrize("size", SIZES)
def test_the_lid_of_a_box_in_a_row_snaps_shut(size):
    box, lid = row(**size)
    assert len(box.decompose()) == len(lid.decompose()) == 1
    assert hit(box, lid) < 1e-3
    out = [hit(box, lid, x=0.2 * i) for i in range(1, 16)]
    assert max(out[:7]) > 0.2                               # held within 1.4 mm
    loose, plain = row(False, **size)
    assert max(hit(loose, plain, x=0.2 * i) for i in range(1, 16)) < 1e-3       # as before without the lock
    assert box.volume() > loose.volume() and (size.get("honeycomb") or lid.volume() < plain.volume())     # fewer cells beside the tongues
    assert box.bounding_box() == pytest.approx(loose.bounding_box()) and lid.bounding_box() == pytest.approx(plain.bounding_box())


def test_only_the_tongues_are_in_the_way_of_the_lid():
    """Everything the bumps touch on the way in is on the tongues, so the lid can bend past them."""
    box, lid = row()
    x0 = lid.bounding_box()[0]
    rest = lid - m3d.Manifold.cube([16.0, 100.0, 100.0]).translate([x0, -50, 0])
    middle = lid ^ m3d.Manifold.cube([16.0, 28.0, 100.0]).translate([x0, -14, 0])
    for i in range(60):
        assert hit(box, rest, x=float(i)) < 1e-3 and hit(box, middle, x=float(i)) < 1e-3, i


def test_a_box_without_room_for_springs_gets_none_that_break():
    for size in (dict(length=20.0, width=30.0), dict(length=60.0, width=14.0)):
        assert row(**size)[1].volume() == pytest.approx(row(False, **size)[1].volume())


def test_old_boxes_stay_as_they_were_and_the_lock_is_a_setting():
    kept = BoxFeature("f", "B", 60, 40, 30, wall_thickness=2.0, lip_height=2.2, lip_step=1.0, lid_lock=True).to_dict()
    assert BoxFeature.from_dict(kept).lid_lock
    kept.pop("lid_lock")
    assert not BoxFeature.from_dict(kept).lid_lock
    doc = Document()
    doc.add_box_row(count=2, has_lid=True, lip_height=2.2)
    group = doc.object_groups[0]
    group["params"].pop("lid_lock")                         # as in an older file
    before = [b.manifold.volume() for b in doc.bodies.values()]
    doc.edit_box_row_group_param(group["id"], "lid_lock", "1")
    assert all(abs(a - b.manifold.volume()) > 0.5 for a, b in zip(before, doc.bodies.values()))
    doc.undo()
    assert [b.manifold.volume() for b in doc.bodies.values()] == pytest.approx(before)


def test_the_script_has_the_same_lock():
    for size in ({}, dict(length=150.0, width=90.0, lip_height=3.0, clearance=0.3), dict(lid_top=3.0)):
        p = {**dict(length=60.0, width=40.0, lip_height=6.0, outer_round=0.0, inner_round=0.0), **size}
        mine = script("box_in_a_row", count=1, has_lid=True, **size)
        for a, b in zip(mine, row(**p)):
            assert a.volume() == pytest.approx(b.volume(), rel=1e-6)
        assert hit(*mine) < 1e-3 and hit(*mine, x=1.0) > 0.2


# ---- jars --------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("size", [{}, dict(profile="round"), dict(profile="iso_60", pitch=3.0), dict(diameter=80.0, neck_diameter=70.0, pitch=5.0, neck_height=14.0),
                                  dict(pitch=1.5)])
def test_the_script_jars_lid_screws_all_the_way_on(size):
    """The grooves in the lid ended before its mouth, so the jar's thread ran into plastic."""
    jar, lid = script("jar_with_lid", lid_beside=False, **size)
    pitch, high = size.get("pitch", 4.0), size.get("neck_height", 10.0)
    for i in range(23):
        up = i * high / 20
        assert hit(jar, lid, z=up, turn=360 * up / pitch) < 0.05, up
    assert hit(jar, lid, z=pitch / 4) > 3.0 and len(lid.decompose()) == len(jar.decompose()) == 1


# ---- lids that slide in ------------------------------------------------------------------------------------------------
def test_tongues_of_short_sliding_lids_are_not_too_short():
    """The bump is 4.35 mm in; a tongue of 10 mm was bent almost 5 %."""
    for wide in (26.0, 30.0, 60.0):
        lid = solids._slide_lid(wide, 60.0, 1.6)
        y = 1.6 + solids.SLIDE_PLAY + solids.EDGE + solids.SLIT / 2
        slit = m3d.Manifold.cube([wide, 0.2, 0.2]).translate([0, y, 0.4]) ^ lid
        open_to = slit.bounding_box()[0] - 1.6 - solids.SLIDE_PLAY
        assert open_to - 4.0 >= (7.0 if wide < 30 else 8.9)
        assert 3 * solids.EDGE * 0.6 / (2 * (open_to - 4.0) ** 2) < 0.036


def test_the_script_box_has_walls_as_strong_as_in_game_insert():
    mod = runpy.run_path(str(EXAMPLES / "sliding_lid_box.py"))
    assert next(p["default"] for p in mod["PARAMS"] if p["name"] == "wall") == P.WALL
    p = {**{q["name"]: q["default"] for q in mod["PARAMS"]}, "width": 25.0}
    _solid, w, d, _h, _r, ends = mod["box"](p)
    assert mod["lid"](w, d, p["wall"], ends).volume() == pytest.approx(solids._slide_lid(w, d, p["wall"]).volume(), rel=0.02)


# ---- lids that are pressed on ------------------------------------------------------------------------------------------
def test_ribs_of_press_lids_reach_past_what_a_printer_misses():
    assert solids.RIB >= 0.15


def hollow(w, d, h, t):
    return m3d.Manifold.cube([w, d, h]) - m3d.Manifold.cube([w - 2 * t, d - 2 * t, h]).translate([t, t, t])


def test_barbs_hold_also_when_the_lid_sits_to_one_side():
    box = hollow(60, 40, 30, 1.2)
    lid = LidFeature("f", "L", "b", grip="barbs", grip_size=0.4, groove=True)
    lid.checked(box)
    solid, groove, _ = lid.parts(box)
    grooved = lid.cut_groove(box, groove)
    assert hit(grooved, solid) < 1e-3
    for side in (0.0, 0.25, -0.25):                         # as far as the play lets it
        assert hit(grooved, solid, x=side, z=0.8) > 3.0


def test_a_groove_that_leaves_a_skin_is_refused_for_a_new_lid():
    lid = LidFeature("f", "L", "b", grip="barbs", grip_size=0.4, groove=True)
    with pytest.raises(ValueError, match="too thin"):
        lid.checked(hollow(60, 40, 30, 0.8))
    assert lid.parts(hollow(60, 40, 30, 0.8))[1] is not None         # one that is in a file is still built
