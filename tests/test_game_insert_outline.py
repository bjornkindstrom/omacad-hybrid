"""Tokens with an outline of their own: traced in a photo, moved by hand, and the hole they get."""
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
from omacad.model.game_insert import design, pack, solids, tokens, trace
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
