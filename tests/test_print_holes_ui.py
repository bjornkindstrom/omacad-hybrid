"""Hole > Made for fills in screw and insert measures; Select Similar takes all holes at once."""
import os

import numpy as np
import pytest
from PySide6.QtCore import Qt

from omacad.model.print_holes import hole_values
from omacad.ui.dialogs import HoleDialog
from omacad.ui.settings import get_settings
from tests.test_press_pull_and_solid_bar_ui import click, on_edge, on_face, window     # noqa: F401  (fixture)

# These read what OpenGL drew; CI runs the suite offscreen, without it.
needs_gl = pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") == "offscreen", reason="needs OpenGL")


@pytest.fixture
def extra():
    """The printer's extra is remembered in the settings: put it back."""
    before = get_settings().get("print_hole_extra", 0.0)
    get_settings().set("print_hole_extra", 0.0)
    yield
    get_settings().set("print_hole_extra", before)


def choose(combo, data):
    combo.setCurrentIndex(combo.findData(data))


def test_choosing_an_insert_fills_in_the_hole(window, extra):
    dlg = HoleDialog(window)
    assert dlg.cmb_fit.currentData() is None and not dlg.chk_teardrop.isChecked()
    choose(dlg.cmb_fit, "insert")
    choose(dlg.cmb_size, "M4")
    assert (dlg.spn_diameter.value(), dlg.spn_depth.value(), dlg.chk_through.isChecked()) == (5.7, 9.1, False)
    assert dlg.chk_teardrop.isChecked() and dlg.values()["teardrop"]
    assert dlg.cmb_size.findData("M2.5") < 0
    dlg.spn_extra.setValue(0.2)
    assert dlg.spn_diameter.value() == pytest.approx(5.9)
    assert get_settings().get("print_hole_extra") == pytest.approx(0.2)
    assert dlg.cmb_fit.currentData() == "insert"


def test_a_changed_measure_is_nobodys_screw(window, extra):
    dlg = HoleDialog(window)
    choose(dlg.cmb_fit, "head")
    assert dlg.values()["hole_type"] == "counterbore" and dlg.values()["through"]
    dlg.spn_cb_depth.setValue(7.0)
    assert dlg.cmb_fit.currentData() is None and dlg.cmb_size.isHidden()
    choose(dlg.cmb_fit, "flat_head")
    assert dlg.values()["hole_type"] == "countersink"
    choose(dlg.cmb_fit, None)
    assert dlg.cmb_fit.currentData() is None                       # own measures, starting from the screw's


def test_a_saved_hole_shows_its_screw_again(window, extra):
    values = {**hole_values("head", "M5", 0.1), "points": [], "teardrop": True}
    get_settings().set("print_hole_extra", 0.1)
    dlg = HoleDialog(window, values, editing=True)
    assert (dlg.cmb_fit.currentData(), dlg.cmb_size.currentData()) == ("head", "M5") and dlg.chk_teardrop.isChecked()
    get_settings().set("print_hole_extra", 0.3)                    # the printer was tuned since: the old hole stays as it is
    dlg = HoleDialog(window, values, editing=True)
    assert dlg.cmb_fit.currentData() is None and dlg.spn_diameter.value() == values["diameter"]


def test_formula_gives_way_to_a_screw_size(window, extra):
    dlg = HoleDialog(window)
    dlg.spn_diameter.set_expression("2*3")
    choose(dlg.cmb_fit, "screw")
    assert "diameter" not in dlg.get_expressions() and dlg.spn_diameter.value() == 3.4


def test_similar_edges_from_the_bar(window):
    vp = window.viewport
    click(vp, *on_edge(window))
    options = vp.similar_options()
    assert len(options["same_size"]) == 4 and len(options["same_height"]) == 4
    vp.solid_bar.buttons()["Select Similar"].click()
    menu = next(m for m in vp.findChildren(type(window.menuBar().actions()[0].menu())) if m.isVisible())
    texts = [a.text() for a in menu.actions()]
    assert "Same size (4)" in texts and "Same height (4)" in texts
    menu.actions()[texts.index("Same height (4)")].trigger()
    menu.close()
    assert len(vp.selected_edges) == 4 and vp.solid_bar.isVisible()
    window.prompt_press_pull()
    assert type(window.inspector.current_tool_dlg).__name__ == "RoundEdgesDialog" and len(vp.selected_edges) == 4


def test_widen_all_equal_holes_at_once(window):
    doc, vp = window.doc, window.viewport
    top = on_face(window) and max(next(iter(doc.bodies.values())).faces, key=lambda f: f.origin[2] * f.normal[2])
    lo, hi = np.asarray(top.tris).reshape(-1, 3).min(axis=0), np.asarray(top.tris).reshape(-1, 3).max(axis=0)
    spots = [lo + [10, 10, 0], hi - [10, 10, 0], np.array([lo[0] + 10, hi[1] - 10, lo[2]])]
    doc.add_hole([{"origin": p.tolist(), "normal": [0, 0, 1]} for p in spots], diameter=4.0, through=True)
    from omacad.model.similar import curved_surfaces
    body = next(iter(doc.bodies.values()))
    before = body.manifold.volume()
    vp.select_face(body.body_id, curved_surfaces(body)[0][1])
    vp.take_similar(vp.similar_options()["same_size"])
    assert len(vp.selected_faces) == 3
    window.prompt_press_pull()
    dlg = window.inspector.current_tool_dlg
    assert len(dlg.faces) == 3
    dlg.spn_dist.setValue(-0.5)
    dlg.accept()
    gone = before - next(iter(doc.bodies.values())).manifold.volume()
    assert gone == pytest.approx(3 * np.pi * (2.5 ** 2 - 2.0 ** 2) * 20, rel=0.03)


def test_nothing_selected_says_so(window):
    said = []
    window.viewport.status_message.connect(said.append)
    assert window.viewport.show_similar_menu() is None and "first" in said[-1]


@needs_gl
def test_a_long_status_message_stays_clear_of_the_navigation_bar(window):
    vp = window.viewport
    nav = lambda: (vp.width() - 260) / 2.0
    for text in ("Ready.", "Hole: click to place points on the selected plane. " * 3):
        vp.hud_status.setText(text)
        vp.grabFramebuffer()
        rect = vp._status_text_rect
        assert rect.right() < nav() or rect.bottom() <= vp.height() - 50


def test_every_choice_in_the_hole_panel_can_be_read(window):
    from PySide6.QtWidgets import QComboBox, QStyle, QStyleOptionComboBox
    vp, body = window.viewport, next(iter(window.doc.bodies.values()))
    vp.select_face(body.body_id, body.faces[0])
    window.prompt_hole()
    dlg = window.inspector.current_tool_dlg
    choose(dlg.cmb_fit, "insert")
    seen = 0
    for combo in dlg.findChildren(QComboBox):
        if not combo.isVisible():
            continue
        window.grab()                                              # lays the panel out
        opt = QStyleOptionComboBox()
        combo.initStyleOption(opt)
        room = combo.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, opt,
                                            QStyle.SubControl.SC_ComboBoxEditField, combo).width()
        icon = combo.iconSize().width() + 4 if not combo.itemIcon(0).isNull() else 0
        for i in range(combo.count()):
            assert combo.fontMetrics().horizontalAdvance(combo.itemText(i)) + icon <= room, combo.itemText(i)
        seen += 1
    assert seen >= 3
