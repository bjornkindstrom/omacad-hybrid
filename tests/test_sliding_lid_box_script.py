"""The script Box with Sliding Lid: the same shapes as Game Insert's trays, whole, printable, and with the bottom asked for."""
import math

import numpy as np
import pytest

from omacad.model.document import Document
from omacad.model.game_insert import plan as P
from omacad.model.game_insert import solids
from omacad.scripting.folder import EXAMPLES
from omacad.scripting.loader import read_info
from omacad.scripting.runner import run_script

BOX = EXAMPLES / "sliding_lid_box.py"
PLAIN = {"notch": "None", "open_floor": 0.0, "lid_beside": False}


def made(**values):
    doc = Document()
    run_script(doc, BOX, values)
    return [b.manifold for b in doc.bodies.values()]


@pytest.mark.parametrize("chamfer", [None, 0.0, 1.0, 3.0])
def test_same_shapes_as_game_insert(chamfer):
    bottom = {"bottom": "Foot that clicks"} if chamfer is None else {"bottom": "Chamfer", "chamfer": chamfer}
    box, lid = made(**PLAIN, **bottom)
    w, d, h = box.bounding_box()[3:]
    outside, hollow = solids._slide_shell(w, d, h, P.WALL, 1.4 if chamfer is None else 0.6, chamfer)
    assert box.volume() == pytest.approx((outside - hollow).volume(), rel=1e-5)
    assert lid.volume() == pytest.approx(solids._slide_lid(w, d, P.WALL, clicks=chamfer is None).volume(), rel=1e-5)
    room = solids._box(0, 0, 0, 68, 92, 20).translate([(w - 68) / 2, (d - 92) / 2, h - P.SEAT - 20])
    assert (room ^ (box + lid)).volume() < 1e-3                     # the contents have the room that was asked for


@pytest.mark.parametrize("values", [
    {}, {"bottom": "Chamfer"}, {"bottom": "Chamfer", "chamfer": 0.0, "notch": "Wall"}, {"notch": "Wall", "open_floor": 40.0},
    {"columns": 3, "rows": 2, "width": 40.0, "depth": 40.0}, {"columns": 2, "rows": 3, "width": 25.0, "depth": 25.0, "wall": 1.6},
    {"width": 25.0, "depth": 25.0, "height": 3.0}, {"bottom": "Chamfer", "chamfer": 3.0, "wall": 3.0, "floor": 4.0}])
def test_whole_printable_and_the_lid_fits(values):
    box, lid = made(**{**values, "lid_beside": False})
    assert (box ^ lid).volume() < 1e-3
    assert (box ^ lid.translate([0, 0, 1.0])).volume() > 0.5        # held down by the rails
    for solid in (box, lid):
        assert len(solid.decompose()) == 1
        mesh = solid.to_mesh64()
        t = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=int)]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        area = np.linalg.norm(n, axis=1)
        ok = area > 1e-6
        steep = (n[ok, 2] / area[ok] < -math.sin(math.radians(45.5))) & (t[ok][:, :, 2].max(axis=1) > t[:, :, 2].min() + 0.01)
        assert area[ok][steep].sum() / 2 < 1.0


@pytest.mark.parametrize("opens", ["Left", "Front", "Back"])
@pytest.mark.parametrize("bottom", ["Foot that clicks", "Chamfer"])
def test_the_lid_slides_in_from_the_chosen_side(opens, bottom):
    test_whole_printable_and_the_lid_fits({"opens": opens, "bottom": bottom})
    test_whole_printable_and_the_lid_fits({"opens": opens, "bottom": bottom, "columns": 2, "rows": 2, "width": 40.0, "depth": 30.0})
    ways = {"Right": (1, 0), "Left": (-1, 0), "Front": (0, -1), "Back": (0, 1)}
    box, lid = made(opens=opens, bottom=bottom, lid_beside=False)
    _x, _y, _z, w, d, h = box.bounding_box()
    assert (w, d) == pytest.approx((74.9, 98.9))                    # the box itself is not turned
    for side, (x, y) in ways.items():                               # past the bumps it is free one way, and only that way
        hits = max((box ^ lid.translate([x * s, y * s, 0])).volume() for s in (12.0, 30.0, 60.0))
        assert (hits < 1e-3) == (side == opens), side
    room = solids._box(0, 0, 0, 68, 92, 20).translate([(w - 68) / 2, (d - 92) / 2, h - P.SEAT - 20])
    assert (room ^ (box + lid)).volume() < 1e-3
    gap = solids._box(w / 2 - 10.9, -1, h - 8, w / 2 + 10.9, 1.9, h - P.SEAT - 0.1)
    assert (box ^ gap).volume() < 1e-6                              # the finger notch is still in front


@pytest.mark.parametrize("wall", [0.8, 1.2, 1.6, 2.4, 3.0])
@pytest.mark.parametrize("chamfer", [None, 1.0, 3.0])
def test_the_contents_have_room_also_between_thick_walls(wall, chamfer):
    bottom = {} if chamfer is None else {"bottom": "Chamfer", "chamfer": chamfer}
    box, lid = made(wall=wall, lid_beside=False, **bottom)
    w, d, h = box.bounding_box()[3:]
    room = solids._box(0, 0, 0, 68, 92, 20).translate([(w - 68) / 2, (d - 92) / 2, h - P.SEAT - 20])
    assert (room ^ (box + lid)).volume() < 1e-3


def ran(changed=None, **values):
    return run_script(Document(), BOX, values, changed=changed)


def test_a_card_sets_the_size_and_a_flat_bottom():
    res = ran("card", card="Poker / TCG 63 × 88")
    assert res.adjusted == {"width": 64.0, "depth": 89.0, "bottom": "Chamfer"}
    res = ran("sleeves", card="Poker / TCG 63 × 88", sleeves="Premium", width=64.0, depth=89.0)
    assert res.adjusted == {"width": 67.0, "depth": 93.0}           # the foot is kept when it was chosen after the card
    assert ran("width", card="Poker / TCG 63 × 88", width=80.0, depth=89.0).adjusted == {"card": "Own size"}
    assert ran("card").adjusted == {}
    card = next(p for p in read_info(BOX).params if p.name == "card")
    for name in card.choices[1:]:
        w, d = (float(v) for v in name.split()[-3::2])
        assert ran("card", card=name).adjusted.items() >= {"width": w + 1, "depth": d + 1}.items()
    for preset in read_info(BOX).presets:
        assert ran(**preset["values"]).adjusted == {}


def test_a_width_typed_in_the_browser_lets_go_of_the_card():
    doc = Document()
    run_script(doc, BOX, {"card": "Poker / TCG 63 × 88", "width": 64.0, "depth": 89.0, "bottom": "Chamfer"})
    group = doc.object_groups[0]
    doc.edit_script_group_param(group["id"], "width", "80")
    params = doc.object_groups[0]["params"]
    assert (params["card"], params["width"]) == ("Own size", 80.0)


def test_cards_lie_flat_on_the_chamfered_bottom():
    """A card pushed down from the lid stops 0.6 mm up, on the floor; on the foot's slope it stops 3 mm over the floor."""
    def lies(bottom, floor):
        box, _lid = made(bottom=bottom, open_floor=0.0, notch="None")
        w, d = box.bounding_box()[3:5]
        card = solids._box(0, 0, 0, 68, 92, 0.3).translate([(w - 68) / 2, (d - 92) / 2, 0])
        free = [z for z in np.arange(floor, 8.0, 0.05) if (box ^ card.translate([0, 0, z])).volume() < 1e-3]
        return free[0] - floor
    assert lies("Chamfer", 0.6) < 0.1
    assert lies("Foot that clicks", 1.4) > 3.0


def test_only_the_foot_needs_springs_in_the_lid():
    """The recess in a lid for a chamfered box is a plain rectangle with a whole plate; the tongues that lock it are kept."""
    ends = lambda lid: [solids._box(x, 40, 0, x + 6, 56, 3) ^ lid for x in (1.15, 65.8)]
    foot, plain = made(bottom="Foot that clicks", lid_beside=False)[1], made(bottom="Chamfer", lid_beside=False)[1]
    foot, plain = (m.translate([0, 0, -m.bounding_box()[2]]) for m in (foot, plain))
    assert all(len(end.decompose()) > 1 for end in ends(foot))      # slits beside the springs
    assert all(len(end.decompose()) == 1 for end in ends(plain))
    assert plain.genus() == 0 < foot.genus()
    tongue = solids._box(0, 0, 0, 14, 6, 4)
    assert (foot ^ tongue).volume() == pytest.approx((plain ^ tongue).volume(), rel=1e-6)


@pytest.mark.parametrize("values", [
    {"opens": "Front"}, {"opens": "Back"}, {"opens": "Right"}, {"opens": "Front", "notch": "Wall"}, {"opens": "Back", "rows": 2, "depth": 60.0},
    {"opens": "Front", "columns": 2, "width": 60.0}, {"opens": "Front", "columns": 3, "width": 50.0}])
def test_the_box_above_is_held_at_both_ends(values):
    """The bumps go beside a notch that cuts through the foot: free when seated, in the way when lifted."""
    test_whole_printable_and_the_lid_fits(values)
    box, lid = made(**values, lid_beside=False)
    w, d = box.bounding_box()[3:5]
    down = lid.bounding_box()[2] + P.LID_PLATE                      # the foot stands on the lid's plate
    assert (lid ^ box.translate([0, 0, down])).volume() < 0.01
    hit = lid ^ box.translate([0, 0, down + 0.45])
    halves = ((0, -9, w, d / 2), (0, d / 2, w, d + 9)) if values["opens"] != "Right" else ((-9, 0, w / 2, d), (w / 2, 0, w + 9, d))
    each = [(hit ^ solids._box(x0, y0, -9, x1, y1, 99)).volume() for x0, y0, x1, y1 in halves]
    assert min(each) > 0.2, each


def test_no_flaps_beside_the_notch():
    box, _lid = made()
    w, _, h = box.bounding_box()[3:]
    gap = solids._box(w / 2 - 11.5, -1, h - 1.5, w / 2 + 11.5, 6, h + 1)        # the notch is 22 wide, and wider at the top
    assert (box ^ gap).volume() < 1e-6


def test_the_floor_is_as_open_as_asked():
    area = lambda share: made(**{**PLAIN, "open_floor": share})[0].slice(0.6).area()
    corners = (4 - math.pi) * 9.0
    assert area(0.0) - area(100.0) == pytest.approx(54.0 * 78.0 - corners, rel=1e-3)
    assert area(0.0) - area(50.0) == pytest.approx(54.0 * 78.0 / 2 - corners, rel=1e-3)


def test_presets_run():
    for preset in read_info(BOX).presets:
        made(**preset["values"])
