"""View > Build Plate: what fits the printer, where a too large body is cut, and the plate, chip and menu in the window."""
import math
import os

import numpy as np
import pytest
from PySide6.QtWidgets import QInputDialog, QLabel

from omacad.model import build_plate as bp
from omacad.ui import print_tools
from omacad.ui.settings import get_settings
from omacad.ui.viewport.build_plate_mixin import box_segments, printer_bed
from tests.test_box_select_ui import click
from tests.test_press_pull_and_solid_bar_ui import window     # noqa: F401

needs_gl = pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") == "offscreen", reason="needs OpenGL")
BED = (256.0, 256.0, 256.0)


def test_placement():
    assert bp.placement((256, 256, 256), BED) == "straight"
    assert bp.placement((10, 10, 257), BED) is None
    assert bp.placement((200, 240, 10), (250, 210, 220)) == "quarter"
    assert bp.placement((300, 20, 10), BED) == "slanted"
    assert bp.placement((300, 80, 10), BED) is None
    assert bp.placement((257, 256, 10), BED) is None


@pytest.mark.parametrize("bed", [(256, 256, 256), (250, 210, 220)])
def test_slanted_agrees_with_turning_the_body_step_by_step(bed):
    angles = np.radians(np.linspace(0, 90, 9001))
    for p in range(200, 340, 9):
        for q in range(5, 215, 10):
            wide = p * np.cos(angles) + q * np.sin(angles)
            deep = p * np.sin(angles) + q * np.cos(angles)
            slack = float(np.minimum(bed[0] - wide, bed[1] - deep).max())
            if abs(slack) > 0.05:                       # nearer than the steps of the angle can tell
                assert (bp.placement((p, q, 10), bed) is not None) == (slack > 0), (p, q)


def test_the_plate_stays_at_the_origin_while_it_can():
    assert bp.plate_place([], BED) == (0, 0, 0)
    assert bp.plate_place([(0, 0, -5, 100, 50, 20)], BED) == (0, 0, -5)
    assert bp.plate_place([(100, 0, 3, 200, 50, 20)], BED) == (150, 25, 3)


def test_suggested_cut():
    assert bp.suggest_cut((0, 0, 0, 100, 100, 100), BED) is None
    assert bp.suggest_cut((10, 0, 0, 310, 100, 40), BED) == (0, 160)
    axis, at = bp.suggest_cut((0, 0, -100, 50, 50, 500), BED)                    # three parts: a third up
    assert axis == 2 and at == pytest.approx(100)
    assert bp.suggest_cut((0, 0, 0, 240, 260, 10), (250, 210, 220))[0] == 1      # turned, only one side is over


def test_a_box_has_twelve_edges():
    segs = np.array(box_segments((0, 0, 0), (1, 2, 3))).reshape(-1, 2, 3)
    assert len(segs) == 12 and np.linalg.norm(segs[:, 1] - segs[:, 0], axis=1).sum() == pytest.approx(24)


def test_parse_size():
    assert print_tools.parse_size("256 x 256 × 250,5 mm") == [256, 256, 250.5]
    for bad in ("256", "a x b x c", "0 x 1 x 1", "nan x 5 x 5", ""):
        assert print_tools.parse_size(bad) is None


def test_the_command_shows_and_hides_the_plate_and_changes_no_document(window):
    before = window.doc.snapshot()
    window.command_actions["build_plate"].trigger()
    assert window.viewport.build_plate_shown() and get_settings().get("build_plate")
    assert window.viewport.build_plate_chip() is None               # a small box fits
    window.doc.select_body(next(iter(window.doc.bodies)))
    texts = [x.text() for x in window.inspector.info_container.findChildren(QLabel)]
    assert "Printer:" in texts and "fits" in texts
    window.command_actions["build_plate"].trigger()
    assert not window.viewport.build_plate_shown() and window.doc.snapshot() == before


def test_choosing_a_printer(window, monkeypatch):
    menu = next(a.menu() for a in window.command_actions["build_plate"].associatedObjects()[0].actions()
                if a.text() == "Printer")
    next(a for a in menu.actions() if a.text() == "Prusa MK4").trigger()
    assert printer_bed() == [250, 210, 220] and window.viewport.build_plate_shown()
    print_tools.fill_printer_menu(window, menu)
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["Prusa MK4"]
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("50 x 45 x 100", True))
    print_tools.ask_printer_size(window)
    assert printer_bed() == [50, 45, 100]
    assert "too large" in window.viewport.build_plate_chip()[0]     # the box is 60 x 40 x 20
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("big", True))
    print_tools.ask_printer_size(window)
    assert printer_bed() == [50, 45, 100]


def test_hidden_bodies_and_helpers_are_not_judged(window):
    vp, doc = window.viewport, window.doc
    print_tools.set_printer(window, (30, 30, 30))
    body_id, = doc.bodies
    assert vp.bodies_too_large() == [body_id]
    doc.set_body_construction(body_id, True)
    assert vp.bodies_too_large() == []


def test_cancelled_split_leaves_nothing_behind(window):
    doc = window.doc
    print_tools.set_printer(window, (50, 45, 100))
    before, undo = doc.snapshot(), len(doc.undo_stack)
    body_id, = doc.bodies
    window.viewport.split_to_fit_requested.emit(body_id)
    assert len(doc.construction_planes) == 1
    window.viewport.split_to_fit_requested.emit(body_id)            # again, with the panel open: still one plane
    assert len(doc.construction_planes) == 1
    window.inspector.current_tool_dlg.reject()
    assert doc.snapshot() == before and len(doc.undo_stack) == undo


@pytest.mark.parametrize("bed", [(50, 45, 100), (60, 32, 100), (100, 100, 15)])
def test_accepted_split_fits_and_is_one_undo_step(window, bed):
    doc = window.doc
    print_tools.set_printer(window, bed)
    before, undo = doc.snapshot(), len(doc.undo_stack)
    volume = sum(b.manifold.volume() for b in doc.bodies.values())
    window.viewport.split_to_fit_requested.emit(next(iter(doc.bodies)))
    window.inspector.current_tool_dlg.accept()
    assert len(doc.bodies) == 2 and window.viewport.bodies_too_large() == []
    assert math.isclose(sum(b.manifold.volume() for b in doc.bodies.values()), volume, rel_tol=1e-6)
    assert len(doc.undo_stack) == undo + 1 and doc.undo_label() == "Split Body"
    doc.undo()
    assert doc.snapshot() == before


@needs_gl
def test_the_chip_opens_split_body_and_the_plate_is_drawn(window):
    vp = window.viewport
    empty = vp.grabFramebuffer()
    print_tools.set_printer(window, (50, 45, 100))
    assert vp.grabFramebuffer() != empty
    at = vp._status_chip_rect.center()
    click(vp, at.x(), at.y())
    assert window.inspector.current_tool_dlg.windowTitle() == "Split Body"
    assert vp.build_plate_chip() is None                            # no second click while the tool is open


@needs_gl
def test_the_plate_is_there_while_sketching_too(window):
    from PySide6.QtWidgets import QApplication
    view = window.viewport
    get_settings().set("build_plate", True)
    window.doc.start_sketch("XY")
    assert view.build_plate_shown() and view.build_plate_chip() is None
    view.align_to_plane(window.doc.active_sketch.plane)
    view.distance = 700.0
    QApplication.processEvents()
    with_plate = view.grabFramebuffer()
    get_settings().set("build_plate", False)
    without = view.grabFramebuffer()
    changed = sum(with_plate.pixel(x, y) != without.pixel(x, y) for x in range(0, with_plate.width(), 8)
                  for y in range(0, with_plate.height(), 8))
    assert changed > 300


def test_the_printer_is_chosen_in_the_settings():
    from PySide6.QtWidgets import QApplication
    from omacad.ui.settings_dialog import SettingsDialog
    QApplication.instance() or QApplication([])
    get_settings().set("print_check", {"angle": 40.0, "wall": 0.8, "bed": [256.0, 256.0, 256.0]})
    dlg = SettingsDialog()
    dlg.printer.cmb.setCurrentIndex(dlg.printer.cmb.findText("Prusa MINI"))
    dlg.printer.cmb.activated.emit(dlg.printer.cmb.currentIndex())
    dlg.chk_build_plate.setChecked(True)
    dlg.chk_split_printer.setChecked(False)
    dlg.save_and_close()
    assert printer_bed() == [180, 180, 180] and get_settings().get("print_check")["angle"] == 40.0
    assert get_settings().get("build_plate") and get_settings().get("split_to_printer") is False
    dlg = SettingsDialog()
    dlg.printer.cmb.setCurrentIndex(dlg.printer.cmb.count() - 1)
    dlg.printer.cmb.activated.emit(dlg.printer.cmb.currentIndex())
    dlg.printer.txt.setText("300 x 310 x 320")
    dlg.printer.txt.editingFinished.emit()
    assert dlg.printer.bed() == [300, 310, 320]
    dlg.printer.txt.setText("large")
    dlg.printer.txt.editingFinished.emit()
    assert dlg.printer.bed() == [300, 310, 320] and dlg.printer.txt.text() == "300 × 310 × 320"
    dlg.reject()
