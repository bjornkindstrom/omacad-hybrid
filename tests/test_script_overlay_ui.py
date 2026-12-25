"""A script's settings beside its live preview: the bar (QUICK) and the sizes drawn on the model (ctx.dimension)."""
import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omacad.scripting.loader import read_info
from omacad.scripting.runner import ScriptRunError, preview_run, run_script

SCRIPT = '''
NAME = "Row of houses"
PARAMS = [
    {"name": "houses", "type": "int", "default": 3, "min": 1, "max": 9},
    {"name": "active", "type": "int", "default": 1, "min": 1, "max": 9},
    {"name": "height", "type": "float", "default": 30.0, "min": 10.0, "max": 80.0, "unit": "mm"},
    {"name": "roof", "type": "choice", "default": "Flat", "choices": ["Flat", "Gable"]},
    {"name": "door", "type": "bool", "default": True},
    {"name": "sign", "type": "str", "default": "Inn"},
    {"name": "secret", "type": "float", "default": 1.0},
]
QUICK = [{"param": "active", "label": "House", "of": "houses"}, "height", {"param": "roof", "label": "Roof"}, "door", "sign"]

def run(ctx, params):
    h, x = params["height"], 20.0 * params["active"]
    ctx.box(10, 10, h, at=(x, 0, 0))
    ctx.dimension("height", (x - 5, -5, 0), (x - 5, -5, h))
    ctx.spot("Roof", (x, 0, h), ["roof", "height", "secret"], normal=(0, 0, 1))
    ctx.spot("Door", (x, 0, 0), "door", normal=(0, 0, -1))
    if params["secret"] > 5:
        ctx.toolbar(["height"], at=(x, 0, h))
'''


@pytest.fixture
def script(tmp_path):
    path = tmp_path / "houses.py"
    path.write_text(SCRIPT)
    return path


@pytest.fixture
def panel(script):
    app = QApplication.instance() or QApplication([])
    from omacad.ui.main_window import MainWindow
    from omacad.ui.scripts_ui import ScriptParamsDialog
    win = MainWindow()
    win.resize(1600, 900)
    win.show()
    dlg = ScriptParamsDialog(read_info(script), {}, win)
    win._script_preview(dlg, script)
    win.inspector.dock_tool(dlg)
    QTest.qWait(100)
    yield win, dlg, win.viewport.script_overlay
    dlg.reject()
    app.processEvents()
    assert win.viewport.script_overlay is None
    win.doc.is_dirty = False
    win.hide()
    win.deleteLater()


def paint(vp):
    """Draws the dimensions without OpenGL: {parameter: box}."""
    image = QImage(vp.width(), vp.height(), QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    vp._label_rects = []
    vp.draw_model_dimensions(painter)
    painter.end()
    QApplication.processEvents()
    return {d.key: rect for rect, d in vp.model_badges}


def texts(bar):
    return [b.text() for b in bar.buttons().values() if not b.isHidden()]


def test_quick_is_checked_and_defaults_to_the_first_easy_settings(tmp_path):
    path = tmp_path / "s.py"
    params = [{"name": n, "type": "float", "default": 1.0, "label": f"{n.upper()} (long help)"} for n in "abcdefg"]
    tail = "\ndef run(ctx, params):\n    ctx.box(1, 1, 1)\n"

    def info(extra):
        path.write_text(f"PARAMS = {params!r}\n{extra}{tail}")
        return read_info(path)
    assert [q["param"] for q in info("").quick] == list("abcde")
    assert [q["param"] for q in info('EASY_PARAMS = ["g", "b"]').quick] == ["g", "b"]
    assert info('QUICK = ["c"]').quick == [{"param": "c", "label": "C", "step": False, "of": None}]
    assert info("QUICK = []").quick == []
    for bad in ('["nope"]', '["a", "a"]', '[{"label": "x"}]', '[{"param": "a", "step": True}]', '"a"'):
        assert "QUICK" in info(f"QUICK = {bad}").error


def test_the_run_returns_sizes_and_the_place_of_the_bar(script):
    _, res = preview_run(script, {"height": 44.0, "active": 2, "secret": 9.0})
    dim, = res.dimensions
    assert (dim.key, dim.value, dim.text) == ("height", 44.0, "44")
    assert np.allclose(dim.places, [[[35, -5, 0], [35, -5, 44]]])
    assert np.allclose(dim.centre, (np.asarray(res.bounds[0]) + res.bounds[1]) / 2)
    assert res.toolbar == ["height"] and res.toolbar_at == (40.0, 0.0, 44.0)


def test_a_size_must_be_a_number_setting(script):
    script.write_text(SCRIPT.replace('ctx.dimension("height"', 'ctx.dimension("roof"'))
    with pytest.raises(ScriptRunError, match="number in PARAMS"):
        preview_run(script)


def test_run_makes_the_same_model_as_without_the_overlay(script):
    from omacad.model.document import Document
    doc = Document()
    run_script(doc, script)
    assert sum(b.manifold.volume() for b in doc.bodies.values()) == pytest.approx(3000.0)


def test_the_bar_shows_and_changes_the_settings(panel):
    win, dlg, bar = panel
    paint(win.viewport)
    assert bar.isVisible()
    assert texts(bar) == ["◀", "House 1 / 3 ▾", "▶", "Height 30 ▾", "Roof ▾", "Door", "Sign ▾"]
    b = bar.buttons()
    b["active:previous"].click()                      # round to the last
    assert dlg.values()["active"] == 3 and dlg.last_changed == "active"
    b["active:next"].click()
    assert dlg.values()["active"] == 1
    b["door"].click()
    assert dlg.values()["door"] is False and not dlg.fields["door"][1].isChecked()
    menu = bar._choices(bar.params["roof"], "Flat")
    menu.actions()[1].trigger()
    assert dlg.values()["roof"] == "Gable" and dlg.fields["roof"][1].currentText() == "Gable"
    QTest.qWait(400)
    assert win.viewport.preview_mesh is not None


def test_a_number_is_set_in_the_popup_and_enter_closes_it(panel):
    win, dlg, bar = panel
    paint(win.viewport)
    bar.buttons()["height"].click()
    popup = bar.popup
    place = bar.pos()
    popup.fields["height"].setValue(52)
    assert dlg.values()["height"] == 52 and "Height 52 ▾" in texts(bar)
    QTest.qWait(400)
    paint(win.viewport)
    assert bar.popup is popup and bar.pos() == place          # stays put while the model grows
    assert win.viewport.preview_mesh.bounds_max[2] == pytest.approx(52)
    dlg.fields["height"][1].setValue(40)                      # the panel is followed too
    assert popup.fields["height"].value() == 40
    QTest.keyClick(popup.fields["height"], Qt.Key.Key_Return)
    assert bar.popup is None
    assert win.inspector.current_tool_dlg is dlg


def test_escape_closes_only_the_popup(panel):
    win, dlg, bar = panel
    paint(win.viewport)
    bar.buttons()["sign"].click()
    bar.popup.fields["sign"].setText("Pub")
    QTest.keyClick(bar.popup.fields["sign"], Qt.Key.Key_Escape)
    assert bar.popup is None and dlg.values()["sign"] == "Pub"
    assert win.inspector.current_tool_dlg is dlg


def test_a_size_on_the_model_is_typed(panel, monkeypatch):
    win, dlg, bar = panel
    vp = win.viewport
    centre = paint(vp)["height"].center()
    hit = vp.model_dimension_at(centre.x(), centre.y())
    assert hit == ("script", "height")
    asked = []
    monkeypatch.setattr(vp, "prompt_dimension_value", lambda *a, **k: asked.append(a) or (61.5, None))
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=centre.toPoint())
    assert asked[0][2:6] == (30.0, 10.0, 80.0, " mm")
    assert dlg.values()["height"] == 61.5 and dlg.last_changed == "height"
    QTest.qWait(400)
    assert vp.preview_mesh.bounds_max[2] == pytest.approx(61.5)


def test_the_script_chooses_what_the_bar_shows_and_hidden_settings_stay_hidden(panel):
    win, dlg, bar = panel
    dlg.edit_value("secret", 9.0)
    QTest.qWait(400)
    assert texts(bar) == ["Height 30 ▾"]
    dlg.layout_data = dict(dlg.layout_data, hidden=["height"])
    bar.refresh()
    assert not bar.isVisible()


def test_a_narrow_view_leaves_out_whole_buttons(panel, monkeypatch):
    win, dlg, bar = panel
    monkeypatch.setattr(bar, "_room", lambda: (300, 560))
    bar.refresh()
    QApplication.processEvents()
    assert texts(bar)[:3] == ["◀", "House 1 / 3 ▾", "▶"]
    shown = [b for b in bar.buttons().values() if not b.isHidden()]
    assert 1 <= len(shown) < 7 and bar.width() <= 260
    assert all(b.width() >= b.minimumSizeHint().width() for b in shown)


def test_a_failing_run_keeps_the_bar_but_no_sizes(panel, script):
    win, dlg, bar = panel
    script.write_text(SCRIPT.replace("h, x =", 'raise ValueError("no")\n    h, x ='))
    dlg.edit_value("height", 33.0)
    QTest.qWait(400)
    assert paint(win.viewport) == {}
    assert bar.isVisible() and "Height 33 ▾" in texts(bar)


def click_spot(vp, label):
    paint(vp)
    x, y = next((x, y) for x, y, i in vp.script_overlay.spot_places if vp.script_overlay._spots[i].label == label)
    assert vp.model_dimension_at(x + 5, y)[0] == "spot"
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))


def test_a_point_opens_the_settings_of_its_part(panel):
    win, dlg, bar = panel
    vp = win.viewport
    paint(vp)
    assert [bar._spots[i].label for _, _, i in bar.spot_places] == ["Roof"]       # the door faces down, away from the viewer
    click_spot(vp, "Roof")
    popup = bar.popup
    assert list(popup.fields) == ["roof", "height", "secret"]
    assert popup.geometry().right() < win.inspector.x() and vp.rect().contains(popup.geometry())
    popup.fields["roof"].setCurrentIndex(1)
    popup.fields["height"].setValue(48)
    assert (dlg.values()["roof"], dlg.values()["height"]) == ("Gable", 48)
    QTest.qWait(400)
    assert bar.popup is popup and vp.preview_mesh.bounds_max[2] == pytest.approx(48)      # stays open for the next change
    dlg.edit_value("secret", 9.0)                 # the bar gets other buttons
    QTest.qWait(400)
    assert bar.popup is popup and popup.value("secret") == 9.0
    QTest.keyClick(popup.fields["height"], Qt.Key.Key_Escape)
    assert bar.popup is None and win.inspector.current_tool_dlg is dlg


def test_a_second_click_on_the_point_closes_it_and_hidden_settings_are_left_out(panel):
    win, dlg, bar = panel
    vp = win.viewport
    click_spot(vp, "Roof")
    assert bar.popup is not None
    click_spot(vp, "Roof")
    assert bar.popup is None
    dlg.layout_data = dict(dlg.layout_data, hidden=["roof", "secret"])
    dlg.edit_value("height", 31.0)
    QTest.qWait(400)
    click_spot(vp, "Roof")
    assert list(bar.popup.fields) == ["height"]


def test_a_point_needs_settings_that_exist(script):
    script.write_text(SCRIPT.replace('"door", normal', '"doors", normal'))
    with pytest.raises(ScriptRunError, match="doors"):
        preview_run(script)


@pytest.mark.parametrize("places, side", [([500, 600, 700], "right"), ([800, 1000, 1100], "left"), ([250, 700, 1150], "point")])
def test_the_settings_open_beside_all_the_points(panel, monkeypatch, places, side):
    """Close to the point they hid what was being changed (the text on the napkin ring)."""
    win, dlg, bar = panel
    paint(win.viewport)
    monkeypatch.setattr(bar, "_room", lambda: (200, 1200))
    bar.spot_places = [(float(x), 300.0, i) for x, i in zip(places, (1, 0, 2))]
    bar.open_spot(0)
    box = bar.popup.geometry()
    if side == "right":
        assert box.left() > places[-1] + 13 and box.right() <= 1200
    elif side == "left":
        assert box.right() < places[0] - 13 and box.left() >= 200
    else:
        assert box.left() > places[1] + 13 and box.right() <= 1200
