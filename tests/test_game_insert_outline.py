"""Tokens with an outline of their own: traced in a photo, moved by hand, and the hole they get."""
import json
import math

import manifold3d as m3d
import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPolygonF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from shapely import affinity
from shapely.geometry import Polygon

from omacad.model.document import Document
from omacad.model.game_insert import curves, design, pack, solids, tokens, trace
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner, box_view, guide
from omacad.ui.insert_planner.outline_dialog import OutlineDialog, pixels, read_photo

HEART = [(0, 330), (-300, 30), (-310, -150), (-200, -270), (-80, -260), (0, -170), (80, -260), (200, -270), (310, -150), (300, 30)]
BOOT = [(-0.5, 0.7), (-0.5, -0.7), (0.5, -0.7), (0.5, -0.2), (0.0, -0.2), (0.0, 0.7)]     # not the same mirrored


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def photo(points, turn=0.0, noise=6.0, token=(190, 60, 55)):
    """A token on a table that is lit from one side."""
    image = QImage(800, 600, QImage.Format.Format_RGB32)
    light = QLinearGradient(0, 0, 800, 600)
    light.setColorAt(0, QColor(228, 222, 212))
    light.setColorAt(1, QColor(150, 146, 138))
    p = QPainter(image)
    p.fillRect(image.rect(), light)
    p.translate(400, 300)
    p.rotate(turn)
    p.scale(0.5, 0.5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(*token))
    p.drawPolygon(QPolygonF([QPointF(*q) for q in points]))
    p.end()
    rgb = pixels(image).astype(float) + np.random.default_rng(1).normal(0, noise, (600, 800, 3))
    return np.clip(rgb, 0, 255).astype(np.uint8)[::2, ::2]


def alike(a, b) -> float:
    a, b = Polygon(a), Polygon(b)
    return a.intersection(b).area / a.union(b).area


@pytest.mark.parametrize("token", ((190, 60, 55), (40, 40, 45), (90, 140, 90)))
def test_the_outline_is_found_in_a_photo(token):
    got = trace.trace(photo(HEART, 17, token=token))
    true = affinity.translate(affinity.rotate(affinity.scale(Polygon(HEART), 0.25, 0.25, origin=(0, 0)), 17, origin=(0, 0)), 200, 150)
    assert alike(got, true.exterior.coords) > 0.95 and len(got) < 40


@pytest.mark.parametrize("turn", (0, 17, -30))
def test_it_is_straightened(turn):
    got = trace.trace(photo(HEART, turn))
    up = [(x, -y) for x, y in got]
    out = trace.outline(up, trace.lean(up), down=False)
    k = 1 / 620
    assert alike(out, [(x * k, -(y - 30) * k) for x, y in HEART]) > 0.93
    assert max(x for x, _ in out) - min(x for x, _ in out) == pytest.approx(1, abs=1e-3)


def test_nothing_to_find_is_none():
    assert trace.trace(np.full((200, 200, 3), 180, np.uint8)) is None
    assert trace.clean([(0, 0), (1, 1)]) is None and trace.clean([(0, 0), (1, 1), (2, 2)]) is None
    assert len(trace.clean([(0, 0), (2, 2), (2, 0), (0, 1.5)])) >= 3       # lines that cross leave one whole area


def own(outline=BOOT, w=25.0, **values):
    return {**P.new_cell("stack", name="Own", shape="own", w=w, count=6, piles=1), "outline": [list(q) for q in outline], **values}


@pytest.mark.parametrize("side", design.SIDES)
@pytest.mark.parametrize("turn", (None, True, False))
def test_the_token_goes_into_its_hole_with_the_same_play_all_around(side, turn):
    plan = {**P.default_plan(), "top": 10.0}
    tray = P.new_tray(plan, "Tray", [own(play=0.7, reach=side, **({} if turn is None else {"turn": turn}))])
    design.start(tray)
    assert pack.arrange(plan, 300) is None
    placed = P.settle(plan)
    solid = solids.in_box(solids.build(plan, placed)[0])
    token = next(s for s, _, place in box_view.contents(plan, placed) if place == 0)
    assert (token ^ solid).volume() < 1e-2
    x0, y0, z0, x1, y1, z1 = token.bounding_box()
    middle = (z0 + z1) / 2
    hole = m3d.CrossSection.square([x1 - x0 + 1.4, y1 - y0 + 1.4]).translate([x0 - 0.7, y0 - 0.7]) - solid.slice(middle)
    face = token.slice(middle)
    assert (face.offset(0.65, m3d.JoinType.Round, 2.0, 48) - hole).area() < 0.05          # free all around
    if side in ("front", "left"):                                                         # and held: turned over it does not go in
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        other = face.translate([-cx, -cy]).mirror([1, 0]).translate([cx, cy])
        assert (other ^ solid.slice(middle)).area() > 1       # (the finger notch takes some of the wall)


def test_the_play_is_chosen_and_nothing_thin_is_left():
    assert P.play_of(own()) == P.OWN_PLAY and P.play_of(own(play=0.3)) == 0.6
    assert P.play_of(P.new_cell("stack", shape="round")) == P.CARD_PLAY
    assert P.content_size(own())[:2] == (25.0, pytest.approx(35.0))
    slit = [(-0.5, 0.5), (-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (0.03, 0.5), (0.03, 0.0), (-0.03, 0.0), (-0.03, 0.5)]
    hole = tokens.hold(tuple(slit), 31.4, 31.4, 1.4)
    assert hole.area() == pytest.approx(31.4 ** 2 - (4 - math.pi) * 0.7 ** 2, rel=0.01)      # the 0.4 mm sheet is gone


def test_the_window_traces_turns_and_undoes(tmp_path):
    rgb = photo(HEART, 17)
    path = tmp_path / "token.png"
    QImage(rgb.copy().data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format.Format_RGB888).save(str(path))
    dlg = OutlineDialog(None, 30.0)
    assert dlg.outline() is None and not dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()
    dlg.take(str(path))
    first = dlg.outline()
    assert first and dlg.canvas.image is not None and not dlg.canvas.drawing
    dlg.turn()
    assert max(y for _, y in dlg.outline()) * 2 == pytest.approx(1 / (2 * max(y for _, y in first)), rel=0.02)
    before = list(dlg.canvas.points)
    dlg.show()
    a, b = dlg.canvas.to_px(before[0]), dlg.canvas.to_px(before[1])
    QTest.mouseClick(dlg.canvas, Qt.MouseButton.LeftButton, pos=((a + b) / 2).toPoint())
    assert len(dlg.canvas.points) == len(before) + 1            # a click on the line
    dlg.canvas.undo()
    assert dlg.canvas.points == before
    QTest.mouseClick(dlg.canvas, Qt.MouseButton.RightButton, pos=a.toPoint())
    assert len(dlg.canvas.points) == len(before) - 1
    dlg.take(str(tmp_path / "missing.png"))
    assert "could not be read" in dlg.lbl.text() and read_photo(b"no picture") is None
    dlg.deleteLater()


def test_drawn_by_hand():
    dlg = OutlineDialog()
    dlg.show()
    dlg.draw()
    for q in ((100, 100), (300, 100), (300, 200), (100, 200)):
        QTest.mouseClick(dlg.canvas, Qt.MouseButton.LeftButton, pos=dlg.canvas.to_px(QPointF(*q)).toPoint())
    assert dlg.outline() is None                                # not closed yet
    QTest.mouseClick(dlg.canvas, Qt.MouseButton.LeftButton, pos=dlg.canvas.to_px(QPointF(100, 100)).toPoint())
    assert alike(dlg.outline(), [(-0.5, -0.25), (0.5, -0.25), (0.5, 0.25), (-0.5, 0.25)]) > 0.97
    dlg.deleteLater()


def test_the_page_takes_the_outline(tmp_path, monkeypatch):
    planner = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    planner.go(next(i for i, p in enumerate(planner.pages) if isinstance(p, guide.TokensPage)))
    page = planner.page
    page.add("stack")
    button = page.fields["stack"]["shape"].button(list(tokens.SHAPES).index("own"))
    monkeypatch.setattr(OutlineDialog, "exec", lambda self: False)
    button.click()
    assert page.entry[1]["shape"] == "round"                    # nothing drawn: as it was

    def drawn(self):
        self.canvas.put([(100, 100), (300, 100), (300, 200), (100, 200)])
        self.spn_width.setValue(40.0)
        return True
    monkeypatch.setattr(OutlineDialog, "exec", drawn)
    button.click()
    cell = page.entry[1]
    assert cell["shape"] == "own" and P.content_size(cell)[:2] == (40.0, pytest.approx(20.0, abs=0.01))
    page.fields["stack"]["play"].setValue(1.0)
    page.chk_marks.setChecked(True)
    planner.refresh()
    assert cell["play"] == 1.0 and planner.plan["marks"] and not planner.chk_filled.isChecked()
    assert [c for c in planner.found if c.level == "error"] == [] and planner.parts
    planner.timer.stop()
    planner.deleteLater()


def with_photo(points=HEART):
    rgb = np.ascontiguousarray(photo(points, 17))
    dlg = OutlineDialog(None, 30.0)
    dlg.show()
    dlg.take(QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format.Format_RGB888).copy())
    return dlg


def test_zoom_stays_at_the_mouse_and_points_land_there():
    dlg = with_photo()
    canvas = dlg.canvas
    pos = QPointF(canvas.width() * 0.6, canvas.height() * 0.45)
    there = canvas.from_px(pos)
    canvas.zoom_at(pos, 4.0)
    assert canvas.zoom == 4.0 and (canvas.from_px(pos) - there).manhattanLength() < 1e-6
    dlg.draw()
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=pos.toPoint())
    assert (canvas.points[0] - canvas.from_px(QPointF(pos.toPoint()))).manhattanLength() < 1e-6
    assert (canvas.points[0] - there).manhattanLength() < 1.0
    canvas.zoom_at(pos, 0.01)
    assert canvas.zoom == 1.0 and canvas.moved == QPointF()
    dlg.deleteLater()


def test_the_loupe_is_beside_the_mouse_and_inside_the_view():
    dlg = with_photo()
    canvas = dlg.canvas
    assert not canvas.shows_loupe()
    dlg.draw()
    for x, y in ((3, 3), (canvas.width() - 3, 3), (3, canvas.height() - 3), (canvas.width() - 3, canvas.height() - 3)):
        QTest.mouseMove(canvas, QPointF(x, y).toPoint())
        canvas._mouse, canvas._over = QPointF(x, y), True
        m = canvas.loupe_middle()
        assert canvas.shows_loupe() and 62 <= m.x() <= canvas.width() - 62 and 62 <= m.y() <= canvas.height() - 62
        assert (m - canvas._mouse).manhattanLength() > 62 * 1.5
    assert not dlg.grab().isNull()
    assert dlg.lbl.height() >= dlg.lbl.heightForWidth(dlg.lbl.width())      # the help is not cut off
    dlg.deleteLater()


def drag(canvas, a, b):
    a, b = canvas.to_px(QPointF(*a)).toPoint(), canvas.to_px(QPointF(*b)).toPoint()
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=a)
    QTest.mouseMove(canvas, b)
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=b)


def test_the_photo_is_cropped_and_that_is_one_step():
    dlg = with_photo()
    canvas = dlg.canvas
    before, steps, outline = list(canvas.points), len(canvas.past), dlg.outline()
    dlg.btn_crop.click()
    assert canvas.cropping
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    assert not canvas.cropping and dlg.isVisible() and canvas.image.width() == 400
    dlg.btn_crop.click()
    drag(canvas, (90, 40), (92, 42))                            # a slip: still waiting for a frame
    assert canvas.cropping and canvas.image.width() == 400
    drag(canvas, (90, 40), (310, 260))
    assert not canvas.cropping and canvas.image.width() == pytest.approx(220, abs=3)
    assert alike(dlg.outline(), outline) > 0.95 and len(canvas.past) == steps + 1
    canvas.undo()
    assert canvas.image.width() == 400 and canvas.points == before
    canvas.points[0] += QPointF(4, 0)                           # moved by hand: kept
    mine = [QPointF(q) for q in canvas.points]
    dlg.btn_crop.click()
    drag(canvas, (90, 40), (310, 260))
    shift = {(round(a.x() - b.x()), round(a.y() - b.y())) for a, b in zip(mine, canvas.points)}
    assert len(mine) == len(canvas.points) and len(shift) == 1
    dlg.deleteLater()


PETALS = [(-200, -200), (-80, -200), (-40, -185), (0, -150), (40, -185), (80, -200), (200, -200), (200, -80), (185, -40), (150, 0),
          (185, 40), (200, 80), (200, 200), (80, 200), (40, 185), (0, 150), (-40, 185), (-80, 200), (-200, 200), (-200, 80), (-185, 40),
          (-150, 0), (-185, -40), (-200, -80)]


def slanted(points, turn, p, r):
    """As a camera sees it that is turned and not held level."""
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    out = []
    for x, y in points:
        x, y = c * x - s * y, s * x + c * y
        deep = 1 + (p * x + r * y) / 200
        out.append((x / deep, y / deep))
    return out


def slopes(points, least):
    """Degrees from level or upright of each long line that is nearly so."""
    found = []
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
        a = abs((math.degrees(math.atan2(y1 - y0, x1 - x0)) + 45) % 90 - 45)
        if math.hypot(x1 - x0, y1 - y0) > least and a < 12:
            found.append(a)
    return found


@pytest.mark.parametrize("turn, p, r", ((0, 0, 0), (1.5, 0.02, -0.03), (-12, 0.04, 0.03), (30, -0.03, 0.04)))
def test_a_slanted_photo_is_straightened(turn, p, r):
    matrix, got = trace.straighten(slanted(PETALS, turn, p, r))
    assert len(slopes(got, 80)) == 8 and max(slopes(got, 80)) < 1e-6
    out = trace.outline(got)
    assert alike(out, [(x / 400, y / 400) for x, y in PETALS]) > 0.985
    assert Polygon(got).area == pytest.approx(Polygon(slanted(PETALS, turn, p, r)).area, rel=0.02)


def test_a_free_shape_is_only_turned():
    round_ = [(100 * math.cos(a / 20 * math.pi), 80 * math.sin(a / 20 * math.pi)) for a in range(40)]
    for shape in (round_, HEART):
        matrix, got = trace.straighten(shape)
        assert np.allclose(matrix[2], (0, 0, 1)) and np.linalg.det(matrix) == pytest.approx(1)
        assert Polygon(got).area == pytest.approx(Polygon(shape).area)


def test_the_window_straightens_the_photo_too():
    rgb = np.ascontiguousarray(photo(slanted([(1.3 * x, 1.3 * y) for x, y in PETALS], 9, 0.03, -0.03)))
    dlg = OutlineDialog(None, 30.0)
    dlg.show()
    dlg.take(QImage(rgb.data, 400, 300, 1200, QImage.Format.Format_RGB888).copy())
    canvas = dlg.canvas
    points = trace.fewer(canvas.curve(), 0.001)
    assert canvas.upright and len(slopes(points, 26)) >= 5 and max(slopes(points, 26)) < 0.5
    again = trace.trace(pixels(canvas.image))                   # the photo went along with the points
    assert alike(again, points) > 0.96
    straight = dlg.outline()
    assert alike(straight, [(x / 400, y / 400) for x, y in PETALS]) > 0.95
    dlg.sld_smooth.setValue(35)                                 # looked for again: still straight, the photo is left alone
    assert canvas.upright and max(slopes(trace.fewer(canvas.curve(), 0.001), 26)) < 0.5
    canvas.undo()
    canvas.undo()                                               # as it was taken
    assert canvas.upright is False and alike(trace.outline(canvas.curve()), straight) < 0.95
    dlg.sld_smooth.setValue(30)
    assert canvas.upright is False
    dlg.btn_straight.click()
    assert canvas.upright and alike(dlg.outline(), straight) > 0.97
    assert all(b.width() >= b.sizeHint().width() for b in (dlg.btn_photo, dlg.btn_straight, dlg.btn_undo))
    dlg.deleteLater()


def test_a_drawing_on_paper_is_straightened():
    dlg = OutlineDialog([(-0.5, -0.24), (0.5, -0.26), (0.5, 0.25), (-0.49, 0.25)], 30.0)
    dlg.btn_straight.click()
    assert len(dlg.outline()) == 4 and max(slopes(dlg.outline(), 0.1)) < 1e-3
    dlg.canvas.undo()
    assert dlg.outline()[0][1] != dlg.outline()[1][1]
    dlg.deleteLater()


def test_curves_are_round_and_corners_sharp():
    ring = [(100 * math.cos(a * math.pi / 5), 100 * math.sin(a * math.pi / 5)) for a in range(10)]
    assert Polygon(curves.smooth(ring)).area == pytest.approx(math.pi * 100 ** 2, rel=0.004)
    square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert curves.smooth(square) == square and curves.sharp(square) == [True] * 4
    assert Polygon(curves.smooth(square, [False] * 4)).area > 130         # made soft by hand
    assert Polygon(curves.smooth(ring, [True] * 10)).area == pytest.approx(Polygon(ring).area)


def test_a_round_token_in_a_photo_is_round_with_few_points():
    ring = [(200 * math.cos(a * math.pi / 60), 200 * math.sin(a * math.pi / 60)) for a in range(120)]
    points, corners = trace.find(photo(ring))
    assert len(points) < 24 and not any(corners)
    assert alike(trace.outline(curves.smooth(points, corners)), [(x / 400, y / 400) for x, y in ring]) > 0.985


@pytest.mark.parametrize("mode, count", (("x", 2), ("y", 2), ("xy", 4)))
@pytest.mark.parametrize("angle", (0.0, 20.0))
def test_a_mirror_cuts_and_gives_the_whole_again(mode, count, angle):
    turned = list(affinity.rotate(Polygon(PETALS), angle, origin=(0, 0)).exterior.coords)[:-1]
    mirror = curves.Mirror(mode, 0.0, 0.0, angle)
    for _ in range(count):
        points, corners = mirror.cut(turned, [True] * len(turned))
        assert len(points) < len(turned) / count + 3 and min(mirror.off(i, p) for i in range(len(mode)) for p in points) > -1e-6
        assert alike([p for p, _, _ in mirror.whole(points)], turned) > 0.999
        mirror = mirror.other()
    assert mirror == curves.Mirror(mode, 0.0, 0.0, angle)
    assert curves.Mirror(mode, 900.0, 900.0).cut(turned) is None
    fits = curves.best(mode, [(x + 7, y - 4) for x, y in turned], angle)
    assert ("x" not in mode or abs(fits.x - 7) < 4) and ("y" not in mode or abs(fits.y + 4) < 4)


def click(canvas, *points):
    for q in points:
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=canvas.to_px(QPointF(*q)).toPoint())


def choose(dlg, name):
    dlg.cmb_mirror.setCurrentText(name)
    dlg.cmb_mirror.activated.emit(dlg.cmb_mirror.currentIndex())


def test_only_one_side_is_drawn():
    dlg = OutlineDialog()
    dlg.show()
    choose(dlg, "Left and right")
    dlg.draw()
    canvas = dlg.canvas
    click(canvas, (200, 100), (300, 100), (300, 250), (201, 250))         # the last one is set on the line and ends it
    assert not canvas.drawing and len(canvas.points) == 4 and canvas.points[-1].x() == pytest.approx(200)
    assert alike(dlg.outline(), [(-0.5, -0.375), (0.5, -0.375), (0.5, 0.375), (-0.5, 0.375)]) > 0.97
    drag(canvas, (100, 100), (80, 90))                                    # the image of a point moves the point itself
    assert canvas.points[1].x() == pytest.approx(320, abs=2) and canvas.points[1].y() == pytest.approx(90, abs=2)
    canvas.undo()
    assert canvas.points[1].x() == pytest.approx(300, abs=2)
    drag(canvas, (200, 200), (220, 200))                                  # the line itself
    assert canvas.mirror.x == pytest.approx(220, abs=2) and dlg.outline()
    assert max(x for x, _ in canvas.curve()) - min(x for x, _ in canvas.curve()) == pytest.approx(160, abs=4)
    canvas.undo()
    choose(dlg, "None")                                                   # what is seen stays
    assert canvas.mirror is None and max(q.x() for q in canvas.points) - min(q.x() for q in canvas.points) == pytest.approx(200, abs=3)
    dlg.deleteLater()


def test_a_quarter_is_drawn():
    dlg = OutlineDialog()
    dlg.show()
    choose(dlg, "Both ways")
    dlg.draw()
    click(dlg.canvas, (200, 100), (280, 120), (300, 200))
    assert not dlg.canvas.drawing and len(dlg.canvas.spots()) == 8
    x, y = np.array(dlg.outline()).T
    assert (x.max(), y.max()) == pytest.approx((0.5, 0.5), abs=0.02) and (x.min(), y.min()) == pytest.approx((-0.5, -0.5), abs=0.02)
    dlg.deleteLater()


def test_symmetry_on_a_photo_and_when_opened_again():
    dlg = with_photo()
    canvas = dlg.canvas
    choose(dlg, "Left and right")
    assert canvas.mirror and alike(dlg.outline(), [(-x, y) for x, y in dlg.outline()]) > 0.999
    one = dlg.outline()
    dlg.btn_side.click()
    assert dlg.outline() != one and alike(dlg.outline(), one) > 0.93
    steps = len(canvas.past)
    dlg.sld_smooth.setValue(45)                                           # one step, and still symmetrical
    assert canvas.mirror and len(canvas.past) == steps + 1
    turn = [at for kind, _, at in canvas.handles() if kind == "turn"][0]
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=turn.toPoint())
    QTest.mouseMove(canvas, (turn + QPointF(25, 0)).toPoint())
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=(turn + QPointF(25, 0)).toPoint())
    assert 3 < abs(canvas.mirror.angle) < 45
    assert alike(dlg.outline(), [(-x, y) for x, y in dlg.outline()]) > 0.995       # the line stands upright in the tray
    for quarter in range(2):
        kept, shape = dlg.handles(), dlg.outline()
        again = OutlineDialog(shape, 30.0, handles=json.loads(json.dumps(kept)))
        assert again.canvas.mirror.mode == "xy"[quarter] and len(again.canvas.points) < 30
        assert alike(again.outline(), shape) > 0.985
        again.deleteLater()
        dlg.turn()
    dlg.deleteLater()


def test_a_double_click_makes_a_corner_of_a_curve():
    dlg = OutlineDialog([(-0.5, 0.5), (-0.5, -0.5), (0.5, -0.5), (0.5, 0.5)], 30.0)
    dlg.show()
    canvas = dlg.canvas
    pos = canvas.to_px(canvas.points[0]).toPoint()
    QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton, pos=pos)
    assert canvas.corners[0] is False and len(canvas.curve()) > 4
    QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton, pos=pos)
    assert canvas.corners[0] is True and len(canvas.curve()) == 4
    dlg.deleteLater()
