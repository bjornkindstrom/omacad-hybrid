"""The napkin ring user script (report 20261223-194807): a clean pocket behind the strip, text on several rows, the
number of text layers, and strips without a ring."""
from pathlib import Path

import numpy as np
import pytest
import shapely
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.scripting.loader import read_info
from omacad.scripting.runner import preview_run, run_script

SCRIPT = Path.home() / ".config/omacad/scripts/servettring_namnspar.py"
WALL = 0.8                       # no thicker than what is always left behind the strip, so the slot lies on the wall
pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="the user script is not installed")


def bodies(**values):
    QApplication.instance() or QApplication([])          # the letters come from Qt
    doc = Document()
    run_script(doc, SCRIPT, {"names": "EVA", "wall": WALL, **values})
    return {b.name: b.manifold for b in doc.bodies.values()}


def area(manifold, z):
    polys = [shapely.Polygon(p) for p in manifold.slice(z).to_polygons()]
    out = shapely.Polygon()
    for p in polys:
        out = out.symmetric_difference(p.buffer(0))
    return out


def curve(d, u0=-180, u1=0, wall=WALL):
    """Points along the front of the ring, d mm outside the wall, and the length along them from the middle."""
    a, b, off = 19.5, 12.0, wall + d
    t = np.radians(np.linspace(u0, u1, 6001))
    n = np.hypot(np.cos(t) / a, np.sin(t) / b)
    x, y = a * np.cos(t) + off * np.cos(t) / a / n, b * np.sin(t) + off * np.sin(t) / b / n
    s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
    return shapely.points(x, y), s - s[3000]


def test_the_window_wall_is_smooth_up_to_the_bead():
    """A pocket cut in the wall left a wedge under the upper bead. The lower bead slopes just like the upper one."""
    ring = bodies(view="Bara ringen", push_hole=0)["Servettring namnspår"]
    roof = 18 - 2 - 1.08 * (0.4 + 0.2 + 0.8 - 0.27 * 2)
    for z in (18 - roof + 0.05, 9.0, roof - 0.05):
        assert shapely.contains(area(ring, z), curve(-0.02)[0]).all()


def test_long_text_gets_larger_on_more_rows():
    size = {}
    for lines in ("En rad", "Auto"):
        text = bodies(names="Anna Karin Andersson", lines=lines, view="Bara remsor")
        size[lines] = text["Textremsa Anna Karin Andersson text"].volume()
    assert size["Auto"] > 1.8 * size["En rad"]


@pytest.mark.parametrize("layers, thickness", [(1, 0.4), (2, 0.6), (3, 0.8)])
def test_text_layers_keep_a_solid_back(layers, thickness):
    parts = bodies(text_layers=layers, view="Bara remsor")
    assert len(parts) == 2                       # the strip and its text, no ring
    x0, y0, z0, x1, y1, z1 = parts["Textremsa EVA text"].bounding_box()
    assert (z0, z1) == pytest.approx((0, 0.2 * layers))
    strip = parts["Textremsa EVA"]
    assert strip.bounding_box()[5] == pytest.approx(thickness)
    full = area(strip, thickness - 0.05).area    # the back has the slot but no letters
    assert strip.volume() + parts["Textremsa EVA text"].volume() == pytest.approx(full * thickness, rel=1e-4)


@pytest.mark.parametrize("soft", [0, 60, 100])
def test_soft_edges_print_without_support(soft):
    parts = bodies(soft=soft, push_hole=0, view="Bara ringen")
    mesh = parts["Servettring namnspår"].to_mesh64()
    v, t = np.array(mesh.vert_properties)[:, :3], np.array(mesh.tri_verts)
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    size = np.linalg.norm(n, axis=1)
    k = (size > 1e-9) & (v[t][:, :, 2].mean(axis=1) > 0.05)
    assert size[k][n[k, 2] / size[k] < -np.cos(np.radians(44))].sum() / 2 < 0.05        # mm2 flatter than 44 degrees


def test_the_strip_has_air_all_around_in_the_ring():
    parts = bodies(view="Monterad", inner_width=80, inner_depth=80, window=100, height=50)
    ring, strip = parts["Servettring namnspår monterad EVA"], parts["Textremsa EVA monterad"]
    for z in (5.0, 20.0, 35.0):
        assert area(ring, z).intersection(area(strip, z)).area < 1e-6



@pytest.mark.parametrize("grip", [0.5, 1.2])
def test_the_strip_is_caught_in_closed_pockets(grip):
    """It could be pulled out sideways by mistake (Björn 2026-12-23): both sides are closed now, and the strip is so
    long that it stays behind both sides however far it slides."""
    parts = bodies(view="Monterad", grip=grip)
    ring, strip = parts["Servettring namnspår monterad EVA"], parts["Textremsa EVA monterad"]
    at, s = curve(0.3)                           # the middle of the slot
    slot = area(ring, 14.5)
    front = shapely.contains(slot, curve(1.0)[0])
    window = np.abs(s[front]).min()              # half the opening between the sides
    pocket = np.abs(s[shapely.contains(slot, at)]).min()
    half_strip = np.abs(s[shapely.contains(area(strip, 9.0), at)]).max()
    assert window == pytest.approx(17, abs=0.1)
    assert half_strip < pocket - 0.2             # it has room...
    assert 2 * half_strip - pocket - window == pytest.approx(grip, abs=0.1)      # ...but never lets go
    for z in (2.1, 9.0, 14.0):
        assert area(ring, z).intersection(area(strip, z)).area < 1e-6


def test_the_beads_are_mirror_images():
    ring = bodies(view="Bara ringen", push_hole=0, soft=0)["Servettring namnspår"]
    for z in (0.5, 1.5, 2.2, 2.7, 3.5):
        assert area(ring, z).area == pytest.approx(area(ring, 18 - z).area, rel=0.02), z      # + the hidden ledges


def test_the_frame_follows_the_beads_rounding():
    """Report 20261224-082438: the frame went straight up over the bead as a flat block with a hard edge. Its front
    follows the bead's curve inwards and comes out again, at the top and at the bottom."""
    ring = bodies(view="Bara ringen", push_hole=0)["Servettring namnspår"]
    s = curve(0)[1]
    frame = (np.abs(s) > 17.7) & (np.abs(s) < 18.4)
    depth, base = 0.4 + 0.2 + 0.8, 0.4 + 0.2 + 0.8 - 0.27 * 2
    for up, d in ((1.5, (depth + base) / 2), (2.0, base), (2.5, (depth + base) / 2), (3.0, depth), (9.0, depth)):
        for z in (up, 18 - up):
            solid = area(ring, z)
            assert shapely.contains(solid, curve(d - 0.03)[0][frame]).all(), (z, d)
            assert not shapely.contains(solid, curve(d + 0.03)[0][frame]).any(), (z, d)


def test_the_frame_sides_are_slim_and_rounded():
    """Report 20261224-083407: 3.2 mm wide sides with hard edges. At 2.6 mm they fall smoothly to the wall."""
    ring = area(bodies(view="Bara ringen", push_hole=0, bar=2.6)["Servettring namnspår"], 9.0)
    s = curve(0.3)[1]                            # the sides are measured in the middle of the slot
    width = []
    for d in (0.1, 0.5, 0.9, 1.3):
        on = np.abs(s[shapely.contains(ring, curve(d)[0]) & (s > 0)])
        width.append(on.max() - 17)
    assert width[0] == pytest.approx(2.6, abs=0.1)
    assert width == sorted(width, reverse=True) and width[0] - width[-1] > 0.4       # rounded towards the ring
    assert 17.2 < np.abs(s[shapely.contains(ring, curve(1.35)[0])]).min() < 17.6     # and towards the window


@pytest.mark.parametrize("side", [1, -1])
def test_the_frame_slopes_straight_down_to_the_ring(side):
    """Report 20261224-084435: a lump stood out beyond the strip's pocket. From the pocket the front now falls in a
    straight slope to the wall, equally on both sides, and it is never thinner than the frame around the pocket."""
    ring = area(bodies(view="Bara ringen", push_hole=0)["Servettring namnspår"], 9.0)
    s = side * curve(0.3)[1]
    d = np.array([0.1, 0.4, 0.7, 1.0])
    out = np.array([s[shapely.contains(ring, curve(x)[0])].max() - 17 for x in d])
    assert out[0] == pytest.approx(4.3, abs=0.15)
    assert np.diff(out) == pytest.approx(np.full(3, np.diff(out).mean()), abs=0.03)       # straight
    assert np.diff(out).mean() / 0.3 < -1.3                                               # flatter than 40 degrees
    for turn in np.radians([0, 20, 40, 60, 80]):                 # around the pocket's outer corner, from the front
        for r, inside in ((0.76, True), (0.84, turn > 0.9)):       # the slope takes over at 30 degrees
            points = curve(0.6 + r * np.cos(turn))[0]
            at = np.abs(s - (17 + 1.2 + 2 * 0.3 + r * np.sin(turn))).argmin()
            assert shapely.contains(ring, points[at]) == inside, (turn, r)


@pytest.mark.parametrize("wall, sink", [(0.8, 0.0), (1.2, 0.4), (1.6, 0.8), (3.0, 0.8)])
def test_the_strip_is_sunk_into_the_wall(wall, sink):
    """Reports 20261224-085235 and -085432: the whole slot lay outside the wall, so the frame stood out 1.6 mm. It eats
    into the wall down to 0.8 mm, and never deeper than the strip needs. Printed strips still fit."""
    parts = bodies(view="Monterad", wall=wall, card_t=0.6, push_hole=0)
    ring, strip = parts["Servettring namnspår monterad EVA"], parts["Textremsa EVA monterad"]
    solid = area(ring, 9.0)

    def on(d):
        return shapely.contains(solid, curve(d, wall=wall)[0])
    s = curve(0.4 - sink, wall=wall)[1]          # the middle of the slot
    window, beside, away = np.abs(s) < 16.5, (np.abs(s) > 17.7) & (np.abs(s) < 18.7), np.abs(s) > 24
    assert on(-sink - 0.03)[window].all() and not on(-sink + 0.03)[window].any()
    assert on(1.6 - sink - 0.03)[beside].all() and not on(1.6 - sink + 0.03)[beside].any()
    assert on(-0.03)[away].all() and not on(0.03)[away].any()
    outer = 12 + wall + 1.6 - sink               # the beads stand out just as far as the frame
    assert ring.bounding_box()[1] == pytest.approx(-outer, abs=0.01)
    assert len(ring.decompose()) == 1
    assert (ring ^ strip).volume() < 1e-3
    x0, y0, z0, x1, y1, z1 = bodies(view="Bara remsor", wall=wall, card_t=0.6)["Textremsa EVA"].bounding_box()
    assert (x1 - x0, y1 - y0) == pytest.approx((37.0, 11.41), abs=0.1)


@pytest.mark.parametrize("view, strip, ring", [("Utskrift", True, True), ("Monterad", True, True), ("Bara ringen", False, True),
                                               ("Bara remsor", True, False)])
def test_the_parts_in_view_have_buttons_and_every_setting_one_place(view, strip, ring):
    QApplication.instance() or QApplication([])
    parts = {p.label: p.names for p in preview_run(SCRIPT, {"names": "EVA", "view": view})[1].parts}
    assert ("Namn" in parts, "Ringen" in parts) == (strip, ring)
    names = [n for part in parts.values() for n in part]
    assert len(names) == len(set(names))
    pictures = read_info(SCRIPT).pictures
    assert all(label in pictures for label in parts)


def test_settings_without_effect_have_no_button():
    QApplication.instance() or QApplication([])

    def shown(**values):
        return {n for p in preview_run(SCRIPT, {"names": "EVA", **values})[1].parts for n in p.names}
    assert not shown(motif="Ingen") & {"layout", "motif_colour", "detail_colour", "edge_h", "lines"}
    assert shown(motif="Jul", names="EVA MARIA", edge_colour="Guld") >= {"layout", "motif_colour", "detail_colour", "edge_h", "lines"}
