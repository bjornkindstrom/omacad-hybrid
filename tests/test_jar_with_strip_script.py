"""The user script burk_med_remsa.py (report 20261226-123938): a screw jar in several styles with a window for the
same text strip as the napkin ring, and holes in the lid for spices."""
import math
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.kernel import CadKernel
from omacad.scripting.loader import read_info
from omacad.scripting.runner import preview_run, run_script

SCRIPT = Path.home() / ".config/omacad/scripts/burk_med_remsa.py"
RING = SCRIPT.with_name("servettring_namnspar.py")
pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="the user script is not installed")
STYLES = ["Japandi", "Japandi räfflad", "Minimal", "Art déco", "Wabi-sabi", "Lantlig", "Facetterad"]


def bodies(script=SCRIPT, **values):
    QApplication.instance() or QApplication([])          # the letters come from Qt
    doc = Document()
    run_script(doc, script, values)
    return {b.name: b.manifold for b in doc.bodies.values()}


def one_piece(manifold):
    return len([p for p in manifold.decompose() if abs(p.volume()) > 1e-3]) == 1


def steep(manifold, limit=44):
    """mm2 of downward faces flatter than `limit` degrees, above the bed."""
    mesh = manifold.to_mesh64()
    v, t = np.array(mesh.vert_properties)[:, :3], np.array(mesh.tri_verts)
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    size = np.linalg.norm(n, axis=1)
    k = (size > 1e-9) & (v[t][:, :, 2].mean(axis=1) > 0.05)
    return size[k][n[k, 2] / size[k] < -math.cos(math.radians(limit))].sum() / 2


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("size", [{}, {"diameter": 50, "height": 55, "lid_height": 13, "holes": 19},
                                  {"diameter": 38, "height": 26, "wall": 1.2, "lid_height": 11, "strip_h": 13.7},
                                  {"diameter": 36, "height": 24, "wall": 1.2, "lid_height": 11, "strip_h": 13.7},
                                  {"diameter": 110, "height": 140, "lid_height": 20, "shift": 30}])
def test_every_style_fits_together_and_prints_without_support(style, size):
    parts = bodies(style=style, view="Monterad", **size)
    jar, lid = parts["Burk monterad Kaffe"], parts["Burk monterad Kaffe lock"]
    strip = parts["Textremsa Kaffe monterad"]
    assert one_piece(jar) and one_piece(lid)
    assert jar.bounding_box()[2] == pytest.approx(0) and jar.genus() == 0        # nothing goes through the wall
    assert (jar ^ lid).volume() < 0.01
    assert (jar ^ strip).volume() < 0.01
    # it is caught: neither sideways, outwards nor down
    for move in ((2, 0, 0), (-2, 0, 0), (0, -1, 0), (0, 0, -0.5)):
        assert (jar ^ strip.translate(move)).volume() > 0.1, move
    assert steep(jar) < 5.0
    assert steep(lid.rotate((180, 0, 0)).translate((0, 0, lid.bounding_box()[5]))) < 5.0


@pytest.mark.parametrize("style", STYLES)
def test_the_smallest_jar_has_no_thin_wall_and_its_lid_turns(style):
    parts = bodies(view="Monterad", style=style, diameter=36, height=24, wall=1.2, lid_height=11, strip_h=13.7)
    jar, lid = parts["Burk monterad Kaffe"], parts["Burk monterad Kaffe lock"]
    size = np.subtract(jar.bounding_box()[3:5], jar.bounding_box()[:2])
    assert size == pytest.approx(36, abs=0.8)                           # the strip did not make it bigger
    assert jar.bounding_box()[5] == pytest.approx(24 + 11 - (4.7 if style == "Art déco" else 2.9), abs=0.01)
    for up in np.arange(0, 9, 1.0):
        assert (jar ^ lid.translate((0, 0, up)).rotate((0, 0, 30 * up))).volume() < 0.01, up
    for z in np.arange(3.1, 30, 0.8):
        for a in np.radians(np.arange(0, 360, 10)):
            hits = sorted(h.distance * 40 for h in jar.ray_cast((0, 0, z), (40 * math.sin(a), -40 * math.cos(a), z)))
            if len(hits) > 1:
                assert hits[1] - hits[0] > 1.0, (z, math.degrees(a))


@pytest.mark.parametrize("starts, lead", [("Tre", 12), ("En", 4)])
@pytest.mark.parametrize("size", [{"diameter": 45, "height": 30, "wall": 1.2, "lid_height": 11, "strip_h": 13.7}, {},
                                  {"style": "Art déco", "diameter": 100, "height": 130, "lid_height": 18}])
def test_the_lid_screws_on_all_the_way(size, starts, lead):
    """Report 20261226-191035: the lid's grooves faded out at its mouth, and the jar's thread ran into solid plastic."""
    parts = bodies(view="Monterad", starts=starts, **size)
    jar, lid = parts["Burk monterad Kaffe"], parts["Burk monterad Kaffe lock"]
    for up in np.arange(0, 18, 0.75):
        assert (jar ^ lid.translate((0, 0, up)).rotate((0, 0, 360 * up / lead))).volume() < 0.01, up
    assert (jar ^ lid.translate((0, 0, 1))).volume() > 10                # it does not come off without turning
    if starts == "Tre":                                                 # and starts in three places
        assert (jar ^ lid.rotate((0, 0, 120))).volume() < 0.01


@pytest.mark.parametrize("release", ["Hål från insidan", "Ingen hjälp"])
def test_the_wall_behind_the_strip_has_no_stray_lines(release):
    """Report 20261226-130637: the slot's cuts had different facets, and the slivers between them got drawn edges."""
    lines = CadKernel.extract_render_mesh(bodies(release=release)["Burk"]).tangent_lines().reshape(-1, 2, 3)
    # the wall behind the strip is 35 - 0.8 - 0.8 mm from the middle; its upper part is clear of the groove and the hole
    inside = ((abs(np.hypot(lines[:, :, 0], lines[:, :, 1]) - 33.4) < 0.05) & (lines[:, :, 1] < 0)
              & (abs(lines[:, :, 0]) < 16.5)).all(axis=1)
    upright = inside & (abs(lines[:, 0, 2] - lines[:, 1, 2]) > 4) & (lines[:, :, 2].max(axis=1) > 45)
    assert not upright.any()


@pytest.mark.parametrize("style", ["Japandi", "Wabi-sabi", "Lantlig"])
@pytest.mark.parametrize("size", [{"diameter": 38, "height": 26, "wall": 1.2, "lid_height": 11, "strip_h": 13.7},
                                  {"wall": 1.2}])
def test_the_thicker_wall_behind_the_strip_has_a_clean_edge(style, size):
    """Björn 2026-12-26: bent from a flat mesh, its long thin triangles gave a saw-toothed line under the neck."""
    lines = CadKernel.extract_render_mesh(bodies(style=style, **size)["Burk"]).sharp_lines
    lines = np.asarray(lines).reshape(-1, 2, 3)
    pad = size.get("diameter", 70) / 2 - 0.8 - 0.8 - 1.3
    on = ((abs(np.hypot(lines[:, :, 0], lines[:, :, 1]) - pad) < 0.02) & (lines[:, :, 1] < 0)
          & (abs(lines[:, :, 0]) < 12)).all(axis=1)
    assert on.any()                                                     # the edge itself, level all along
    assert abs(lines[on][:, 0, 2] - lines[on][:, 1, 2]).max() < 0.002


def test_a_thin_jar_is_hollowed_out():
    """The report's spice jar was 12 975 mm3: 4.5 mm thick at the rounded foot and wide lumps beside the slot."""
    jar = bodies(diameter=45, height=30, wall=1.2, lid_height=11, strip_h=13.7, names="SALT")["Burk"]
    assert jar.volume() < 10400 and one_piece(jar) and jar.genus() == 0
    # the foot follows the outside: 1.2 mm along its 45 degree normal
    c, s = 13.5, 9 * math.sin(math.pi / 4)              # the middle of the rounding, radius 9
    d = math.cos(math.radians(20)), -math.sin(math.radians(20))
    at = [(0.0, c + q * d[0], s + q * d[1]) for q in (12.0, 5.0)]
    hits = sorted(h.distance * 7.0 for h in jar.ray_cast(*at))
    assert hits[1] - hits[0] == pytest.approx(1.2, abs=0.03)


@pytest.mark.parametrize("style", ["Japandi räfflad", "Art déco", "Wabi-sabi", "Lantlig", "Facetterad"])
def test_the_frame_is_narrow_beside_the_strip(style):
    """Report 20261226-192539: the smooth frame went 4 mm past the slot's ends and stood out as a lump on each side."""
    jar = bodies(style=style, diameter=38, height=26, wall=1.2, lid_height=11, strip_h=13.7)["Burk"]
    slot_end = (37 / 2 + 0.3) / (19 - 0.8 - 0.4)        # radians from the front, along the middle of the slot
    edge = slot_end + 1.0 / (19 - 0.8 - 0.4)            # the frame's own edge
    for side in (-1, 1):
        def radius(a):
            hit = jar.ray_cast((30 * side * math.sin(a), -30 * math.cos(a), 13), (0, 0, 13))
            return 30 * (1 - min(h.distance for h in hit))
        assert radius(edge - 0.02) == pytest.approx(19, abs=0.02)       # still smooth past the slot
        assert radius(edge + 0.13) < 18.9                               # and then down to the pattern


def test_the_strip_is_the_same_as_the_napkin_rings():
    if not RING.exists():
        pytest.skip("the napkin ring script is not installed")
    text = {"names": "Happy New Year", "font": "Serif", "lines": "Två rader", "motif": "Nyår", "view": "Bara remsor"}
    ring = bodies(RING, height=24, wall=1.6, card_t=0.6, **text)
    jar = bodies(**text)
    assert set(ring) == set(jar) and len(jar) == 4
    for name in ring:
        a, b = ring[name], jar[name]
        assert np.subtract(a.bounding_box(), a.bounding_box()[:3] * 2) == pytest.approx(
            np.subtract(b.bounding_box(), b.bounding_box()[:3] * 2), abs=0.01)
        assert b.volume() == pytest.approx(a.volume(), rel=0.01)


@pytest.mark.parametrize("count", [1, 7, 19, 40])
def test_spice_holes(count):
    plain, holed = (bodies(style="Minimal", holes=n, hole_d=2.5)["Burk lock"] for n in (0, count))
    assert holed.genus() - plain.genus() == count
    disc = 16 * math.sin(math.pi / 16) * 1.25 ** 2       # a 32-sided circle
    assert plain.volume() - holed.volume() == pytest.approx(count * disc * 2.6, rel=0.002)


def test_too_many_holes_get_smaller_but_stay_apart():
    lid = bodies(diameter=45, holes=61, hole_d=6)["Burk lock"]
    assert one_piece(lid) and lid.genus() == 61


def test_the_hole_to_push_the_strip_out():
    jar = bodies(release="Hål från insidan")["Burk"]
    assert one_piece(jar) and jar.genus() == 1


def test_there_is_no_recess_under_the_strip():
    """Björn 2026-12-26: the nail groove is not needed. A panel that still has it saved gets the plain jar."""
    jar = bodies(release="Nagelspår")["Burk"]
    z = (75 - 17.62) / 2 - 1.5                          # just below the slot's floor
    front = min(h.distance for h in jar.ray_cast((0, -40, z), (0, 0, z)))
    assert 40 - 40 * front == pytest.approx(35, abs=0.02)


def test_a_long_strip_makes_the_jar_bigger():
    parts = bodies(strip_w=100, strip_h=40)
    x0, _, _, x1, _, _ = parts["Burk"].bounding_box()
    assert x1 - x0 >= 90 and one_piece(parts["Burk"])


def test_own_svg(tmp_path):
    svg = tmp_path / "ruta.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>')
    assert "Textremsa Kaffe motiv 1" in bodies(svg=str(svg))


def test_the_buttons_and_presets_work():
    QApplication.instance() or QApplication([])
    info = read_info(SCRIPT)
    assert info.family == "jar"
    for preset in info.presets:
        assert preview_run(SCRIPT, preset["values"])[1].colored
