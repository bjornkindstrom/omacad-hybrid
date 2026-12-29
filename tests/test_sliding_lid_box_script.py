"""The script Box with Sliding Lid: the same shapes as Game Insert's trays, whole, printable, and with the bottom asked for."""
import math

import numpy as np
import pytest

from omacad.model.document import Document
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
    outside, hollow = solids._slide_shell(w, d, h, 0.8, 1.2 if chamfer is None else 0.6, chamfer)
    assert box.volume() == pytest.approx((outside - hollow).volume(), rel=1e-5)
    assert lid.volume() == pytest.approx(solids._slide_lid(w, d, 0.8).volume(), rel=1e-5)
    room = solids._box(0, 0, 0, 68, 92, 20).translate([(w - 68) / 2, (d - 92) / 2, h - 2.3 - 20])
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
