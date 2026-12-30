"""A photo with the printed square in it: found, seen from straight above, and measured."""
import math

import manifold3d as m3d
import numpy as np
import pytest

from omacad.model.game_insert import photo_square as sq
from omacad.model.game_insert import trace

TOKEN = [(38.0, 40.0), (68.0, 40.0), (74.0, 60.0), (38.0, 60.0)]        # mm on the square: 36 x 20, not the same on both sides


def photo(tilt=20.0, turn=0.0, way=30.0, wide=1600, high=1200, far=300.0, noise=4.0, seed=1, surface="plain", token=TOKEN, shade=0.35, hide=None):
    """A phone's picture of the square and a token, seen `tilt` degrees from straight above. Returns it and mm -> pixels."""
    t, w, r = (math.radians(v) for v in (tilt, way, turn))
    rot = lambda a: np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    lean = np.array([[1, 0, 0], [0, math.cos(t), -math.sin(t)], [0, math.sin(t), math.cos(t)]])
    whole = rot(r) @ rot(w) @ lean @ rot(-w)
    f = wide * 1.0
    lens = np.array([[f, 0, wide / 2], [0, f, high / 2], [0, 0, 1]])
    to = lens @ np.column_stack([whole[:, 0], whole[:, 1], np.array([0, 0, far])]) @ np.array([[1, 0, -48], [0, 1, -48], [0, 0, 1.0]])
    to = to / to[2, 2]
    rng = np.random.default_rng(seed)
    fine = 2                                                    # drawn twice as large: soft edges
    x, y = np.meshgrid((np.arange(wide * fine) + 0.5) / fine, (np.arange(high * fine) + 0.5) / fine)
    back = np.linalg.inv(to)
    deep = back[2, 0] * x + back[2, 1] * y + back[2, 2]
    u, v = (back[0, 0] * x + back[0, 1] * y + back[0, 2]) / deep, (back[1, 0] * x + back[1, 1] * y + back[1, 2]) / deep
    out = np.empty((*x.shape, 3), np.float32)
    out[:] = (70, 110, 80)
    if surface == "wood":
        out[:] = (150, 110, 75)
        out += (18 * np.sin(v * 1.7 + 2 * np.sin(u / 9)))[..., None]
    arm = ((u > 0) & (v > 0) & (u < sq.ARM) & (v < sq.ARM) & ((u < sq.WIDE) | (v < sq.WIDE)))
    out[arm] = (235, 235, 230)
    for i, (a, b) in enumerate(sq.spots()):
        if i != hide:
            out[np.hypot(u - a, v - b) < sq.DOT / 2] = (30, 30, 32)
    inside = np.ones(x.shape, bool)
    for (a, b), (c, d) in zip(token, token[1:] + token[:1]):
        inside &= (c - a) * (v - b) - (d - b) * (u - a) > 0
    out[inside] = (190, 60, 50)
    out *= (1 - shade * x / wide)[..., None]
    out = out.reshape(high, fine, wide, fine, 3).mean(axis=(1, 3)) + rng.normal(0, noise, (high, wide, 3))
    return np.clip(out, 0, 255).astype(np.uint8), to


@pytest.mark.parametrize("tilt, turn, surface, wide", [(0, 0, "plain", 1600), (10, 35, "wood", 1600), (25, 100, "plain", 1200), (35, 190, "wood", 1600),
                                                       (20, 270, "plain", 900), (30, 315, "wood", 1200)])
def test_the_square_is_found_and_the_token_measured(tilt, turn, surface, wide):
    rgb, to = photo(tilt, turn, wide=wide, high=wide * 3 // 4, surface=surface, noise=6.0)
    found = sq.find(rgb)
    assert found and found.off < 0.15 and abs(found.slant - tilt) < 8
    corners = np.array(TOKEN)
    seen = np.array(trace.moved(found.matrix, trace.moved(to, corners)))
    assert np.linalg.norm(seen - corners, axis=1).max() < 0.15             # where the token is, not only the dots
    flat, lines = sq.flatten(rgb, found)
    per = trace.per_pixel(lines)
    assert flat.shape[0] * per == pytest.approx(sq.ARM + sq.BEYOND - sq.WIDE - sq.FREE)
    points, _corners = trace.find(flat)
    from shapely.geometry import Polygon
    shape = Polygon(points)
    assert shape.area * per * per == pytest.approx(Polygon(TOKEN).area, rel=0.02)
    sides = sorted(np.ptp(np.array(points), axis=0) * per)
    assert sides == pytest.approx([20.0, 36.0], abs=0.3) or turn % 90       # straight in the square is straight in the picture
    assert sides == pytest.approx([20.0, 36.0], abs=0.35)


def test_it_is_turned_as_little_as_possible():
    for turn in (0.0, 90.0, 180.0, 270.0):
        rgb, _to = photo(0, turn, noise=0, shade=0)
        flat, _lines = sq.flatten(rgb, sq.find(rgb))
        red = (flat[..., 0] > 120) & (flat[..., 1] < 100)
        y, x = np.nonzero(red)
        whole = (rgb[..., 0] > 120) & (rgb[..., 1] < 100)
        b, a = np.nonzero(whole)
        assert (np.ptp(x) > np.ptp(y)) == (np.ptp(a) > np.ptp(b))
        assert np.sign(np.median(x) - x.min() - (x.max() - np.median(x))) == np.sign(np.median(a) - a.min() - (a.max() - np.median(a)))


def test_no_square_no_answer():
    assert sq.find(photo(hide=4)[0]) is None                    # one dot is covered
    plain = np.full((600, 800, 3), 180, np.uint8)
    assert sq.find(plain) is None
    rng = np.random.default_rng(3)
    dots = plain.copy()
    y, x = np.mgrid[0:600, 0:800]
    for a, b in rng.uniform((20, 20), (780, 580), (60, 2)):
        dots[np.hypot(x - a, y - b) < 9] = 20
    assert sq.find(dots) is None
    assert sq.find(rng.integers(0, 255, (600, 800, 3)).astype(np.uint8)) is None


def test_what_is_printed(tmp_path):
    (_, plate, _), (_, dots, _) = sq.solids()
    rounds = 1.5 * 1.5 * (1 - math.pi / 4)
    assert plate.volume() == pytest.approx((2 * 94 * 14 - 14 * 14 - 5 * rounds + 0) * 2.0, rel=2e-3)
    assert dots.volume() == pytest.approx(11 * math.pi * 9 * 0.4, rel=5e-3) and len(dots.decompose()) == 11
    assert (plate ^ dots).volume() < 1e-6 and (plate ^ dots.translate([0, 0, -0.1])).volume() == pytest.approx(11 * math.pi * 9 * 0.1, rel=5e-3)
    import zipfile
    with zipfile.ZipFile(sq.save(tmp_path / "square.3mf")) as z:
        text = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".model"))
    assert text.count("<base ") == 2 and text.count("<component ") == 2


@pytest.fixture
def dialog():
    from PySide6.QtWidgets import QApplication

    from omacad.ui.insert_planner.outline_dialog import OutlineDialog
    QApplication.instance() or QApplication([])
    w = OutlineDialog(None, 25.0)
    yield w
    w.deleteLater()


def test_a_photo_with_the_square_gives_the_size_by_itself(dialog):
    from omacad.ui.insert_planner.outline_dialog import SQUARE, picture
    rgb, _to = photo(22, 12, wide=1200, high=900)
    dialog.take(picture(rgb))
    assert "square was found" in dialog.lbl.text() and dialog.canvas.upright == SQUARE
    assert sorted((dialog.spn_width.value(), dialog.spn_height.value())) == pytest.approx([20.0, 36.0], abs=0.35)
    assert not dialog.spn_width.isEnabled() and [m[4] for m in dialog.canvas.measures] == [60.0, 60.0]

    def slanted():
        """The token's slanted side is still 6 mm out over 20."""
        q = np.array(dialog.outline()) * dialog.width_mm()
        return max(np.ptp(q[np.abs(q[:, 1] - y) < 1.0][:, 0]) for y in (q[:, 1].min(), q[:, 1].max())) - \
            min(np.ptp(q[np.abs(q[:, 1] - y) < 1.0][:, 0]) for y in (q[:, 1].min(), q[:, 1].max()))
    assert slanted() == pytest.approx(6.0, abs=0.6)
    dialog.sld_smooth.setValue(10)                              # looked for again: not pulled straight, same size
    assert dialog.canvas.upright == SQUARE and slanted() == pytest.approx(6.0, abs=0.6)
    assert sorted((dialog.spn_width.value(), dialog.spn_height.value())) == pytest.approx([20.0, 36.0], abs=0.35)
    dialog.take(picture(photo(0, 0, hide=2, wide=1200, high=900)[0]))
    assert "square was found" not in dialog.lbl.text() and not dialog.canvas.measures


def test_the_guide_shows_all_steps_and_prints_the_square(dialog, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QLabel

    from omacad.ui.insert_planner import fit_menu, photo_guide
    guide = photo_guide.PhotoGuide(dialog)
    text = " ".join(w.text() for w in guide.findChildren(QLabel))
    assert all(f"{n}. " in text for n in range(1, 5)) and not guide.grab().isNull()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "mine"), ""))
    fit_menu.square_menu(guide).actions()[-1].trigger()
    assert (tmp_path / "mine.3mf").stat().st_size > 1000
