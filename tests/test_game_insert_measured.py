"""A skewed photo corrected by lengths measured on the token, the test print of its hole, and trays kept by name."""
import json
import math

import manifold3d as m3d
import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from omacad import slicers
from omacad.io.exporter import Exporter
from omacad.model.document import Document
from omacad.model.game_insert import fit_test, tokens, trace
from omacad.model.game_insert import plan as P
from omacad.model.game_insert.recipes import Recipes
from omacad.ui.insert_planner import InsertPlanner, fit_menu
from omacad.ui.insert_planner.outline_dialog import OutlineDialog, pixels

QUAD = [(-30.0, -20.0), (30.0, -20.0), (30.0, 20.0), (-30.0, 20.0)]            # 60 x 40 mm
PAIRS = ((0, 1), (1, 2), (2, 3), (3, 0), (0, 2), (1, 3))


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def seen(points, p=0.12, r=-0.08, stretch=0.9, k=4.0):
    """As a camera sees them that is not held level: pixels around 200, 150."""
    out = []
    for x, y in points:
        deep = 1 + p * x / 30 + r * y / 30
        out.append((200 + k * x / deep, 150 + k * stretch * y / deep))
    return out


def lines(picture, true, pairs):
    return [(*picture[a], *picture[b], math.dist(true[a], true[b])) for a, b in pairs]


def test_lengths_take_the_slant_away():
    picture = seen(QUAD)
    matrix, off = trace.correct(lines(picture, QUAD, PAIRS))
    assert off < 0.05
    got = trace.moved(matrix, picture)
    size = trace.per_pixel(lines(got, QUAD, PAIRS))
    for a, b in PAIRS:
        assert math.dist(got[a], got[b]) * size == pytest.approx(math.dist(QUAD[a], QUAD[b]), abs=0.06)
    inner = [(10.0, 5.0), (-12.0, 9.0)]                                         # and what was not measured is right too
    there = trace.moved(matrix, seen(inner))
    assert math.dist(*there) * size == pytest.approx(math.dist(*inner), abs=0.15)


def test_one_length_is_the_scale_and_two_the_proportions():
    square = [(100.0, 100.0), (200.0, 100.0), (200.0, 200.0), (100.0, 200.0)]
    matrix, off = trace.correct([(100, 100, 200, 100, 50.0)])
    assert np.allclose(matrix, np.eye(3), atol=1e-6) and off < 1e-6
    measures = [(100, 100, 200, 100, 50.0), (100, 100, 100, 200, 55.0)]
    matrix, off = trace.correct(measures)
    a, b, c, d = trace.moved(matrix, square)
    assert off < 0.02 and math.dist(a, d) / math.dist(a, b) == pytest.approx(1.1, abs=0.001)
    assert trace.correct([(0, 0, 100, 0, 50.0), (0, 0, 0, 100, 500.0)]) is None         # a slip of the finger
    _, off = trace.correct([(0, 0, 100, 0, 50.0), (0, 0, 100, 0, 52.0)])
    assert off > 0.5                                                                    # said, not hidden


def on_photo(points):
    from PySide6.QtGui import QColor, QPainter, QPolygonF
    image = QImage(400, 300, QImage.Format.Format_RGB888)
    image.fill(QColor(225, 220, 210))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(170, 60, 50))
    p.drawPolygon(QPolygonF([QPointF(*q) for q in points]))
    p.end()
    dlg = OutlineDialog(None, 60.0)
    dlg.show()
    dlg.take(image)
    return dlg


def measure(dlg, a, b, mm):
    """Draw the line and type its length."""
    canvas = dlg.canvas
    a, b = (canvas.to_px(QPointF(*q)).toPoint() for q in (a, b))
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=a)
    QTest.mouseMove(canvas, b)
    canvas._ruler = (canvas._ruler[0], canvas._ruler_end(QPointF(b)))
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=b)
    assert not canvas.field.isHidden()
    canvas.field.setValue(mm)
    QTest.keyClick(canvas.field, Qt.Key.Key_Return)
    assert dlg.isVisible() and canvas.field.isHidden()


def corners(dlg):
    q = [(p.x(), p.y()) for p in dlg.canvas.points]
    return [min(q, key=lambda v: math.dist(v, (x, y))) for x, y in ((0, 0), (400, 0), (400, 300), (0, 300))]


def test_measured_on_the_photo():
    dlg = on_photo(seen(QUAD))
    canvas, steps = dlg.canvas, len(dlg.canvas.past)
    assert dlg.spn_width.isEnabled()
    dlg.btn_measure.click()
    a, b, c, d = corners(dlg)
    measure(dlg, a, b, 60.0)
    assert len(canvas.past) == steps + 1 and len(canvas.measures) == 1 and dlg.width_mm() == pytest.approx(60, abs=0.3)
    a, b, c, d = corners(dlg)
    measure(dlg, b, c, 40.0)
    assert dlg.spn_height.value() == pytest.approx(40, abs=0.5) and dlg.width_mm() == pytest.approx(60, abs=0.5)
    assert not dlg.spn_width.isEnabled() and not dlg.spn_height.isEnabled()             # they come from the lines
    again = trace.trace(pixels(canvas.image))
    wide, tall = np.ptp(np.array(again), axis=0)
    assert wide / tall == pytest.approx(1.5, abs=0.03)                                  # the photo itself is right now
    assert not dlg.grab().isNull()
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=canvas.labels()[1].center().toPoint())
    canvas.field.setValue(44.0)
    QTest.keyClick(canvas.field, Qt.Key.Key_Return)
    assert len(canvas.measures) == 2 and dlg.spn_height.value() == pytest.approx(44, abs=0.6)
    canvas.undo()
    assert dlg.spn_height.value() == pytest.approx(40, abs=0.5)
    for _ in range(2):
        QTest.mouseClick(canvas, Qt.MouseButton.RightButton, pos=canvas.labels()[0].center().toPoint())
    assert canvas.measures == [] and dlg.spn_width.isEnabled()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    assert not canvas.measuring and dlg.isVisible()
    dlg.deleteLater()


def test_a_line_that_is_left_without_a_length_is_gone():
    dlg = on_photo(seen(QUAD))
    canvas, steps = dlg.canvas, len(dlg.canvas.past)
    dlg.btn_measure.click()
    a, b = (canvas.to_px(QPointF(*q)).toPoint() for q in corners(dlg)[:2])
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=a)
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=b)
    QTest.keyClick(canvas.field, Qt.Key.Key_Escape)
    assert canvas.field.isHidden() and canvas._ruler is None and canvas.measures == [] and len(canvas.past) == steps and dlg.isVisible()
    dlg.deleteLater()


@pytest.mark.parametrize("quarter", (0, 1))
def test_the_height_is_typed(quarter):
    dlg = on_photo([(100, 90), (300, 90), (300, 210), (100, 210)])
    for _ in range(quarter):
        dlg.turn()
    steps = len(dlg.canvas.past)
    dlg.spn_height.setValue(45.0 if not quarter else 90.0)
    want = 45.0 if not quarter else 90.0
    x, y = np.array(dlg.outline()).T
    assert (y.max() - y.min()) * dlg.width_mm() == pytest.approx(want, abs=0.1) and dlg.spn_height.value() == pytest.approx(want, abs=0.1)
    assert dlg.width_mm() == 60.0 and len(dlg.canvas.past) == steps + 1 and dlg.canvas.image.width() >= 400
    dlg.canvas.undo()
    assert dlg.spn_height.value() == pytest.approx(36.0 if not quarter else 100.0, abs=1.0)
    dlg.spn_height.setValue(399.0)                              # a slip: said, nothing done
    assert "far from the photo" in dlg.lbl.text() and dlg.spn_height.value() < 110
    dlg.deleteLater()


def test_the_height_goes_with_symmetry():
    dlg = on_photo([(100, 90), (300, 90), (300, 210), (100, 210)])
    dlg.cmb_mirror.setCurrentText("Both ways")
    dlg.cmb_mirror.activated.emit(3)
    dlg.spn_height.setValue(45.0)
    assert dlg.canvas.mirror.mode == "xy" and dlg.spn_height.value() == pytest.approx(45, abs=0.3)
    dlg.deleteLater()


# ---- the test print ---------------------------------------------------------------------------------------------------
BOOT = [[-0.5, 0.7], [-0.5, -0.7], [0.5, -0.7], [0.5, -0.2], [0.0, -0.2], [0.0, 0.7]]


@pytest.mark.parametrize("shape", list(tokens.SHAPES))
def test_the_test_print_is_only_the_hole(shape):
    cell = {**P.new_cell("stack", name="Boot", shape=shape, w=30.0, h=40.0), **({"outline": BOOT, "play": 0.5} if shape == "own" else {})}
    ring = fit_test.ring(cell)
    assert ring.status() == m3d.Error.NoError and len(ring.decompose()) == 1 and ring.genus() == 1
    x0, y0, z0, x1, y1, z1 = ring.bounding_box()
    w, d = (v + P.play_of(cell) for v in P.content_size(cell)[:2])
    assert (x0, y0, z0) == pytest.approx((0, 0, 0)) and z1 == pytest.approx(fit_test.HEIGHT)
    if shape in ("own", "round"):
        assert (x1, y1) == pytest.approx((w + 2 * fit_test.WALL, d + 2 * fit_test.WALL), abs=0.05)
    hole = m3d.CrossSection.square([x1, y1]) - ring.slice(1.5)
    inner = sorted(hole.decompose(), key=lambda c: -c.area())
    want = tokens.hold(tokens.form_of(cell), w, d, P.play_of(cell)).area()
    assert min(abs(c.area() - want) for c in inner) < 0.01 * want                   # exactly the one in the tray
    assert ring.volume() / 1000 * 1.24 < 2.0                                        # grams


def test_the_test_print_from_the_window_with_the_outline(monkeypatch):
    dlg, got = on_photo(seen(QUAD)), []
    monkeypatch.setattr(fit_menu, "offer", lambda button, cell: got.append(cell))
    dlg.spn_play.setValue(0.4)
    dlg.btn_test.click()
    x0, _, _, x1, _, _ = fit_test.ring(got[0]).bounding_box()
    assert x1 - x0 == pytest.approx(60 + 0.8 + 2 * fit_test.WALL, abs=0.05)
    dlg.deleteLater()


def test_the_test_print_is_saved_and_opened(tmp_path, monkeypatch):
    cell = {**P.new_cell("stack", name="A/B token", shape="own", w=30.0), "outline": BOOT}
    monkeypatch.setattr(slicers, "find_slicers", lambda: {"Bambu Studio": ["bambu"]})
    monkeypatch.setattr(fit_menu, "DATA_DIR", tmp_path)
    opened = []
    monkeypatch.setattr(slicers, "open_file", lambda command, path: opened.append((command, path)))
    menu = fit_menu.menu(None, cell)
    assert [a.text() for a in menu.actions()] == ["Open in Bambu Studio", "Save as 3MF…"]
    menu.actions()[0].trigger()
    assert opened[0][0] == ["bambu"] and opened[0][1].is_file()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "ring"), ""))
    menu.actions()[1].trigger()
    assert (tmp_path / "ring.3mf").stat().st_size > 500


# ---- trays kept by name -----------------------------------------------------------------------------------------------
@pytest.fixture
def planner(tmp_path):
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    yield w
    w.timer.stop()
    w.deleteLater()


def test_a_tray_is_saved_and_opened_again(planner, monkeypatch):
    start, finish = planner.start_page, planner.finish
    start.btn_single.click()
    planner.page.add("stack")
    planner.page.entry[1].update(name="Flowers", shape="own", outline=BOOT, handles={"points": BOOT, "corners": [True] * 6, "mirror": None}, w=30.0)
    planner.refresh()
    planner.go(planner.pages.index(finish))
    assert finish.btn_save.text() == "Save"
    finish.txt_recipe.setText("Azul: tiles")
    finish.btn_save.click()
    assert "Saved" in planner.lbl_status.text() and finish.btn_save.text() == "Replace"
    kept = json.loads(json.dumps(planner.plan))
    start.btn_single.click()                                    # it is saved already, so not once more
    assert not planner.plan["trays"] and planner.recipes.names() == ["Azul: tiles"]
    planner.go(0)
    start.lst.setCurrentRow([k[:2] for k in planner.kept()].index(("saved tray", "Azul: tiles")))
    start.btn_go_on.click()
    assert planner.page is planner.single_page and planner.plan["trays"] == kept["trays"] and planner.plan["places"] == kept["places"]
    planner.go(planner.pages.index(finish))
    assert finish.txt_recipe.text() == "Azul: tiles"            # saved again under the same name
    planner.go(0)
    start.lst.setCurrentRow([k[:2] for k in planner.kept()].index(("saved tray", "Azul: tiles")))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    start.btn_remove.click()
    assert planner.recipes.names() == ["Azul: tiles"]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    start.btn_remove.click()
    assert planner.recipes.names() == [] and "saved tray" not in [k[0] for k in planner.kept()]

def test_recipes_do_not_write_over_each_other(tmp_path):
    kept, plan = Recipes(tmp_path / "trays"), P.single_plan()
    assert kept.names() == []
    for name in ("a/b", "a?b", "C"):
        kept.save(name, {**plan, "note": name})
    kept.save("c", {**plan, "note": "again"})                   # the same, whatever its capital letters
    assert kept.names() == ["a/b", "a?b", "c"] and kept.load("a/b")["note"] == "a/b" and kept.load("c")["note"] == "again"
    (tmp_path / "trays" / "broken.json").write_text("{")
    assert kept.names() == ["a/b", "a?b", "c"]


def test_a_damaged_recipe_does_not_stop_the_window(planner, monkeypatch):
    planner.start("tray")
    planner.recipes.save("Odd", {"trays": 5})
    said = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: said.append(a[2])))
    before = planner.plan
    planner.go_on(("saved tray", "Odd"))
    assert said and planner.plan is before


def test_lengths_that_cross_are_written_beside_each_other():
    dlg = on_photo(seen(QUAD))
    dlg.canvas.measures = [(100, 150, 300, 150, 60.0), (200, 90, 200, 210, 40.0), (110, 95, 290, 205, 72.0)]
    rooms = dlg.canvas.labels()
    assert not any(a.intersects(b) for i, a in enumerate(rooms) for b in rooms[:i])
    assert [dlg.canvas._label_under(r.center()) for r in rooms] == [0, 1, 2]
    dlg.deleteLater()
