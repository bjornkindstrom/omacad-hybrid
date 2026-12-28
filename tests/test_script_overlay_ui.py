"""A script's settings beside its live preview: the bar (QUICK) and the sizes drawn on the model (ctx.dimension)."""
import numpy as np
import pytest
from PySide6.QtCore import QRect, Qt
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
    {"name": "roof", "type": "choice", "default": "Flat", "choices": ["Flat", "Gable", "Dome"]},
    {"name": "door", "type": "bool", "default": True},
    {"name": "sign", "type": "str", "default": "Inn"},
    {"name": "secret", "type": "float", "default": 1.0},
]
QUICK = [{"param": "active", "label": "House", "of": "houses"}, "height", {"param": "roof", "label": "Roof"}, "door", "sign"]

PICTURES = {"Roof": "M2 13L12 4l10 9", "roof": {"Flat": "M4 21V9h16v12z", "Gable": "M5 21V11L12 3l7 8v10z"}, "door": "M7 21V8h10v13"}

def run(ctx, params):
    h, x = params["height"], 20.0 * params["active"]
    ctx.box(10, 10, h, at=(x, 0, 0))
    ctx.dimension("height", (x - 5, -5, 0), (x - 5, -5, h))
    ctx.part("Roof", ["roof", "height", "secret"] if params["sign"] != "Gate" else ["roof"],
             {"roof": ["Dome"]} if params["height"] < 50 else {})
    ctx.part("Door", "door")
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
    for _ in range(50):                           # until it is laid out, also on a busy computer
        if win.inspector.x() > win.viewport.width() / 2:
            break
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
    assert texts(bar) == ["◀", "House 1 / 3 ▾", "▶", "Roof", "Door", "Height 30 ▾", "Roof ▾", "Door", "Sign ▾"]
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
    assert texts(bar) == ["Roof", "Door", "Height 30 ▾"]
    dlg.layout_data = dict(dlg.layout_data, hidden=["height", "roof", "secret", "door"])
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


def test_a_part_opens_its_settings_with_pictures_to_choose_from(panel):
    win, dlg, bar = panel
    vp = win.viewport
    roof = bar.buttons()["part/Roof"]
    assert not roof.icon().isNull() and bar.buttons()["part/Door"].icon().isNull()        # no picture: only the name
    roof.click()
    popup = bar.popup
    assert roof.isChecked() and list(popup.fields) == ["roof", "height", "secret"]
    assert popup.geometry().right() < win.inspector.x() and vp.rect().contains(popup.geometry())
    tiles = popup.fields["roof"].tiles
    assert tiles["Flat"].isChecked() and not tiles["Gable"].icon().isNull()
    tiles["Gable"].click()
    popup.fields["height"].setValue(48)
    assert (dlg.values()["roof"], dlg.values()["height"]) == ("Gable", 48)
    assert popup.fields["roof"].caption.text() == "Roof: Gable"
    QTest.qWait(400)
    assert bar.popup is popup and vp.preview_mesh.bounds_max[2] == pytest.approx(48)      # stays open for the next change
    dlg.edit_value("roof", "Flat")                # changed in the panel
    assert popup.value("roof") == "Flat" and tiles["Flat"].isChecked()
    dlg.edit_value("secret", 9.0)                 # the bar gets other buttons
    QTest.qWait(400)
    assert bar.popup is popup and bar.buttons()["part/Roof"].isChecked()
    QTest.keyClick(tiles["Flat"], Qt.Key.Key_Escape)
    assert bar.popup is None and win.inspector.current_tool_dlg is dlg
    assert not bar.buttons()["part/Roof"].isChecked()


def test_a_second_click_on_the_part_closes_it_and_another_part_takes_over(panel):
    win, dlg, bar = panel
    roof, door = bar.buttons()["part/Roof"], bar.buttons()["part/Door"]
    roof.click()
    roof.click()
    assert bar.popup is None and not roof.isChecked()
    roof.click()
    door.click()
    assert list(bar.popup.fields) == ["door"] and (roof.isChecked(), door.isChecked()) == (False, True)


def test_settings_hidden_in_the_panel_are_left_out_of_the_parts(panel):
    win, dlg, bar = panel
    dlg.layout_data = dict(dlg.layout_data, hidden=["roof", "secret", "door"])
    dlg.edit_value("height", 31.0)
    QTest.qWait(400)
    assert "part/Door" not in bar.buttons()
    bar.buttons()["part/Roof"].click()
    assert list(bar.popup.fields) == ["height"]


def test_the_settings_open_on_the_side_with_most_room(panel, monkeypatch):
    """They must not hide what is being changed."""
    win, dlg, bar = panel
    paint(win.viewport)                            # puts the bar in its place
    monkeypatch.setattr(bar, "_room", lambda: (200, 1200))
    monkeypatch.setattr(win.browser, "geometry", lambda: QRect(10, 28, 180, 100))       # a short tree: below it
    for x, left_side in ((400.0, False), (1000.0, True)):
        monkeypatch.setattr(bar, "_anchor", lambda x=x: (x, 300.0))
        bar.open_part("Roof")
        box = bar.popup.geometry()
        assert (box.left() == 8) if left_side else (box.right() == 1199)
        assert not box.intersects(win.browser.geometry())
        bar.close_popup()
    monkeypatch.setattr(win.browser, "geometry", lambda: win.viewport.rect())   # a long tree: beside it
    bar.open_part("Roof")
    assert bar.popup.x() == 200


def test_the_bar_stays_at_the_bottom_and_the_settings_open_low(panel):
    """They floated just above the model and were in the way."""
    win, dlg, bar = panel
    vp = win.viewport
    paint(vp)
    place = bar.geometry()
    assert vp.height() - 100 < place.bottom() < vp.height() - 50          # above the navigation bar
    vp.distance *= 0.3
    vp.azimuth += 70
    paint(vp)
    QTest.qWait(50)
    assert bar.geometry() == place
    bar.open_part("Roof")
    box = bar.popup.geometry()
    assert not box.intersects(place) and box.bottom() in (place.bottom(), place.top() - 5)
    bar.buttons()["height"].click()
    assert bar.popup.geometry().bottom() == place.top() - 5


def test_a_choice_in_the_bar_with_pictures_shows_them(panel):
    win, dlg, bar = panel
    bar.buttons()["roof"].click()
    bar.popup.fields["roof"].tiles["Gable"].click()
    assert dlg.values()["roof"] == "Gable"


def test_a_part_needs_settings_that_exist(script):
    script.write_text(SCRIPT.replace('"door")', '"doors")'))
    with pytest.raises(ScriptRunError, match="doors"):
        preview_run(script)


@pytest.mark.parametrize("pictures, problem", [
    ('{"Roof": "<svg onload=x>"}', "SVG path data"), ('{"roof": {"Tent": "M1 1"}}', "no choice 'Tent'"),
    ('{"height": {"30": "M1 1"}}', "only a choice"), ('["M1 1"]', "must be a dict")])
def test_pictures_are_checked(script, pictures, problem):
    script.write_text(SCRIPT.replace("PICTURES = ", f"PICTURES = {pictures}\nOLD = "))
    assert problem in read_info(script).error


def test_parameters_can_share_colours(tmp_path):
    path = tmp_path / "colours.py"
    path.write_text('''
PARAMS = [{"name": "wall", "type": "choice", "default": "Red", "choices": ["Red", "Blue"]},
          {"name": "edge", "type": "choice", "default": "Red", "choices": ["As the wall", "Red", "Blue"]}]
PICTURES = {("wall", "edge"): {"Red": "#c81414", "Blue": "#1432c8"}}
def run(ctx, params): pass
''')
    info = read_info(path)
    assert not info.error and info.pictures["wall"] == info.pictures["edge"] == {"Red": "#c81414", "Blue": "#1432c8"}


def test_choices_without_effect_are_left_out_and_the_open_part_follows(panel):
    """Several buttons did nothing on the house being made, e.g. doors on a town gate."""
    win, dlg, bar = panel
    bar.open_part("Roof")
    place = bar.popup.pos()
    assert list(bar.popup.fields["roof"].tiles) == ["Flat", "Gable"]
    bar.popup.fields["height"].setValue(60)       # now a dome makes a difference
    QTest.qWait(500)
    assert list(bar.popup.fields["roof"].tiles) == ["Flat", "Gable", "Dome"] and bar.popup.value("height") == 60
    bar.popup.fields["roof"].tiles["Dome"].click()
    dlg.edit_value("height", 30.0)
    QTest.qWait(500)
    assert "Dome" in bar.popup.fields["roof"].tiles         # the choice made is always shown
    dlg.edit_value("sign", "Gate")
    QTest.qWait(1600)
    assert list(bar.popup.fields) == ["roof"] and bar.buttons()["part/Roof"].isChecked()
    assert abs(bar.popup.x() - place.x()) < 200


def test_a_popup_that_shrinks_stays_where_it_is(panel, monkeypatch):
    """With fewer settings it could fit below the browser, and jumped to the left edge of the view."""
    win, dlg, bar = panel
    monkeypatch.setattr(bar, "_far_left", lambda popup: bar._room()[0])
    bar.open_part("Roof")
    bar.popup.move(bar._room()[0], bar.popup.y())
    place = bar.popup.x()
    monkeypatch.setattr(bar, "_far_left", lambda popup: 8)
    dlg.edit_value("sign", "Gate")
    QTest.qWait(1600)
    assert list(bar.popup.fields) == ["roof"] and bar.popup.x() == place > 8


def test_choices_can_only_be_left_out_of_the_parts_own_settings(script):
    script.write_text(SCRIPT.replace('ctx.part("Door", "door")', 'ctx.part("Door", "door", {"roof": ["Flat"]})'))
    with pytest.raises(ScriptRunError, match="not in the part"):
        preview_run(script)


def test_the_view_turns_to_the_side_being_edited(script, panel):
    """Changes to a house at the back of the ring were out of sight, so its buttons seemed to do nothing."""
    win, dlg, bar = panel
    script.write_text(SCRIPT.replace('    ctx.part("Door", "door")', """    ctx.view_from([(0, -1, 0), (1, 0, 0), (0, 1, 0)][params["active"] - 1])
    ctx.part("Door", "door", view_from=(-1, 0, 0))"""))
    vp = win.viewport

    def azimuth():
        return vp.azimuth % 360
    dlg.edit_value("height", 31.0)
    QTest.qWait(500)
    assert azimuth() == 0                         # the first side it hears of
    dlg.edit_value("active", 3)
    QTest.qWait(500)
    assert azimuth() == 180
    vp.azimuth = 100.0                            # turned by hand: stays while values change
    dlg.edit_value("height", 40.0)
    QTest.qWait(500)
    assert azimuth() == 100
    bar.open_part("Roof")
    assert azimuth() == 180
    bar.open_part("Door")
    assert azimuth() == 270
    bar.popup.fields["door"].click()
    QTest.qWait(500)
    assert azimuth() == 270                       # stays at the part's own side while it is changed
    vp.azimuth, vp.elevation = 290.0, 89.9        # seen well enough from the side, but not from above
    bar.close_popup()
    bar.open_part("Door")
    assert (azimuth(), vp.elevation) == (290, 50)


def test_a_side_to_view_from_must_point_sideways(script):
    script.write_text(SCRIPT.replace('ctx.part("Door", "door")', "ctx.view_from((0, 0, 1))"))
    with pytest.raises(ScriptRunError, match="sideways"):
        preview_run(script)


def test_real_mouse_clicks_on_picture_buttons_change_the_value_and_keep_the_popup_open(panel):
    """Report 20261225-130549: a tool button takes no focus from a click, so a real mouse press on a picture moved the
    focus to the 3D view underneath, which closed the popup before the release could choose anything."""
    from PySide6.QtCore import QPoint
    win, dlg, bar = panel
    QApplication.setActiveWindow(win)
    qwin = win.windowHandle()

    def click(widget, pt=None):
        pos = widget.mapTo(win, pt or widget.rect().center())
        QTest.mousePress(qwin, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
        QTest.qWait(20)
        QTest.mouseRelease(qwin, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
        QTest.qWait(20)

    before = None                                      # the bar moves to its place just after the panel opens
    while before != bar.pos():
        before = bar.pos()
        QTest.qWait(200)
    click(bar.buttons()["part/Roof"])
    assert bar.popup is not None and bar.buttons()["part/Roof"].isChecked()

    # Even when a picture takes no focus at all, clicking a tile must change the value and keep the popup open
    gable = bar.popup.fields["roof"].tiles["Gable"]
    gable.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    click(gable)
    assert bar.popup is not None and dlg.values()["roof"] == "Gable" and gable.isChecked()

    # Clicking a label or empty frame inside the popup must not pass through to the 3D view and close it
    click(bar.popup.fields["roof"].caption)
    assert bar.popup is not None

    # A second real click on the part's button in the bar toggles the popup closed
    click(bar.buttons()["part/Roof"])
    assert bar.popup is None and not bar.buttons()["part/Roof"].isChecked()

    # Clicking outside on the 3D view closes an open popup
    click(bar.buttons()["part/Door"])
    assert bar.popup is not None
    click(win.viewport, QPoint(40, 200))
    assert bar.popup is None and not bar.buttons()["part/Door"].isChecked()


def test_enter_in_a_choices_open_list_picks_instead_of_closing_the_popup(panel):
    """The popup watches the whole application for clicks, but only the keys typed in the popup itself are its own."""
    from PySide6.QtWidgets import QComboBox, QLineEdit
    from omacad.ui.script_overlay import ValuePopup
    win, dlg, bar = panel
    QApplication.setActiveWindow(win)
    dlg.info.pictures.pop("roof")                      # a choice without pictures is a list
    bar._open_popup(ValuePopup(bar, "Roof", [bar.params["roof"], bar.params["height"]], dlg.values()), 300, 500)
    combo = bar.popup.fields["roof"]
    assert isinstance(combo, QComboBox)
    combo.showPopup()
    QTest.qWait(50)
    QTest.keyClick(combo.view(), Qt.Key.Key_Down)
    QTest.keyClick(combo.view(), Qt.Key.Key_Return)
    QTest.qWait(50)
    assert bar.popup is not None and dlg.values()["roof"] == "Gable"

    other = QLineEdit(win)                             # a field elsewhere in the window keeps its Enter
    other.show()
    pressed = []
    other.returnPressed.connect(lambda: pressed.append(True))
    QTest.keyClick(other, Qt.Key.Key_Return)
    assert pressed and bar.popup is not None

    QTest.keyClick(bar.popup.fields["height"], Qt.Key.Key_Escape)
    assert bar.popup is None


def test_a_long_name_does_not_cut_the_pictures(panel):
    from omacad.ui.script_pictures import PictureChoice
    win, dlg, bar = panel
    long = "A door with a double staircase and two stone lions"
    choice = PictureChoice("Front door and stairs", ["None", long], {"None": "M4 4h16", long: "M4 20h16"}, "None", win)
    choice.adjustSize()
    choice.show()
    QApplication.processEvents()
    size, place = choice.size(), choice.tiles[long].geometry()
    choice.set_value(long)
    QApplication.processEvents()
    assert choice.minimumSizeHint().height() <= size.height() and choice.rect().contains(place)
    assert choice.tiles[long].geometry() == place
