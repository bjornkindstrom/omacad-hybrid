"""Sketch mode's on-screen help: the bar beside the selection, Shift lock, status chip, symbols, Auto Constrain panel."""
import json
import math

import pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QThread
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.sketch_snap import SnapResult, lock_to_direction


@pytest.fixture
def view():
    QApplication.instance() or QApplication([])
    from omacad.ui.viewport.viewport import Viewport3D
    doc = Document()
    vp = Viewport3D(doc)
    vp.resize(1100, 700)
    doc.start_sketch("XY")
    vp.on_document_changed()
    yield vp
    vp.deleteLater()


def select(vp, *ents):
    vp.selected_entities = {e.entity_id for e in ents}
    vp.context_bar.anchor = (400.0, 300.0)
    vp.selection_changed.emit()


def press(vp, key, text):
    ev = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text)
    vp.keyPressEvent(ev)


def test_the_bar_offers_what_fits_and_applies_it(view):
    sk = view.doc.active_sketch
    a = sk.add_line((5.0, 5.0), (30.0, 9.0))
    b = sk.add_line((5.0, 25.0), (30.0, 32.0))
    select(view, a)
    assert not view.context_bar.isHidden()
    assert {"Horizontal", "Vertical", "Construction"} <= set(view.context_bar.buttons())
    assert "Parallel" not in view.context_bar.buttons()
    select(view, a, b)
    view.context_bar.buttons()["Parallel"].click()
    assert "PARALLEL" in [c.ctype for c in view.doc.active_sketch.constraints]
    view.set_sketch_tool("LINE")
    assert view.context_bar.isHidden()


def test_the_bar_goes_away_with_the_selection(view):
    a = view.doc.active_sketch.add_line((5.0, 5.0), (30.0, 9.0))
    select(view, a)
    press(view, Qt.Key.Key_Escape, "")
    assert not view.selected_entities and view.context_bar.isHidden()


def test_a_menu_click_uses_the_selection(view):
    """Picking a relation used to clear the selection the tooltip had asked for."""
    a = view.doc.active_sketch.add_line((5.0, 5.0), (30.0, 9.0))
    select(view, a)
    view.handle_constraint_clicked("HORIZONTAL")
    assert [c.ctype for c in view.doc.active_sketch.constraints] == ["HORIZONTAL"]


def test_keys_give_relations_only_with_a_selection(view):
    a = view.doc.active_sketch.add_line((5.0, 5.0), (30.0, 9.0))
    press(view, Qt.Key.Key_H, "h")
    assert not view.doc.active_sketch.constraints
    select(view, a)
    press(view, Qt.Key.Key_H, "h")
    assert [c.ctype for c in view.doc.active_sketch.constraints] == ["HORIZONTAL"]


def test_shift_holds_the_direction_and_levels_with_a_point():
    d = (math.cos(math.radians(30)), math.sin(math.radians(30)))
    free = lock_to_direction((0.0, 0.0), d, (20.0, 0.0), SnapResult(uv=(20.0, 0.0), snap_type="GRID"))
    assert free.locked and math.atan2(free.uv[1], free.uv[0]) == pytest.approx(math.radians(30))
    level = lock_to_direction((0.0, 0.0), (1.0, 0.0), (24.0, 3.0), SnapResult(uv=(25.0, 40.0), snap_type="ENDPOINT"))
    assert level.uv == pytest.approx((25.0, 0.0)) and level.inferences == (((25.0, 40.0), (25.0, 0.0)),)


def test_shift_while_drawing_a_line(view):
    view.set_sketch_tool("LINE")
    view.sketch_start_uv = (0.0, 0.0)
    view.sketch_current_uv = (10.0, 10.0)
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(10, 10), QPointF(10, 10), Qt.MouseButton.NoButton,
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.ShiftModifier)
    res = view._direction_lock(ev, (30.0, 0.0), SnapResult(uv=(30.0, 0.0), snap_type="NONE"))
    assert res.locked and res.uv[0] == pytest.approx(res.uv[1])
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(10, 10), QPointF(10, 10), Qt.MouseButton.NoButton,
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    raw = SnapResult(uv=(30.0, 0.0), snap_type="NONE")
    assert view._direction_lock(ev, (30.0, 0.0), raw) is raw and view._dir_lock is None


def test_symbols_beside_the_cursor_tell_what_will_be_held(view):
    view.set_sketch_tool("LINE")
    view.sketch_current_uv = (0.0, 0.0)
    assert view.coming_relations() == ["ORIGIN"]
    view.sketch_start_uv, view.sketch_current_uv = (0.0, 0.0), (30.0, 0.0)
    assert "HORIZONTAL" in view.coming_relations()


def test_relation_symbols_step_off_the_dimension_boxes(view):
    view.dim_badges = {"d1": (QRectF(100, 100, 60, 18),)}
    moved = view._clear_of_dimensions(QRectF(110, 104, 18, 18))
    assert not moved.intersects(QRectF(100, 100, 60, 18))
    view.dim_badges = {}


def test_auto_constrain_panel_keeps_what_is_ticked(view):
    from omacad.ui.dialogs.auto_constrain_dlg import AutoConstrainDialog
    doc = view.doc
    doc.active_sketch.add_line((5.0, 5.0), (30.0, 5.0))
    dlg = AutoConstrainDialog(doc, doc.active_sketch, view)
    n = dlg.list.count()
    assert n and "Horizontal" in dlg.list.item(0).text()
    dlg.list.item(n - 1).setCheckState(Qt.CheckState.Unchecked)
    assert len(dlg.kept()) == n - 1
    dlg.accept()
    sk = doc.active_sketch
    assert len(sk.constraints) + len(sk.dimensions) >= n - 1 and "HORIZONTAL" in [c.ctype for c in sk.constraints]
    dlg.deleteLater()


def test_the_old_black_for_defined_becomes_green_once(tmp_path, monkeypatch):
    from omacad.ui import settings
    names = [n for n in dir(settings) if n.isupper() and "FILE" in n]
    assert names, dir(settings)
    file = tmp_path / "settings.json"
    monkeypatch.setattr(settings, names[0], file)
    cls = type(settings.get_settings())
    file.write_text(json.dumps({"sketch_fully_constrained_color": "#000000"}))
    assert cls().get("sketch_fully_constrained_color") != "#000000"
    file.write_text(json.dumps({"sketch_fully_constrained_color": "#000000", "sketch_context_bar": True}))
    assert cls().get("sketch_fully_constrained_color") == "#000000"          # chosen since: kept


def test_the_bar_does_not_cover_a_dimension_when_it_can_avoid_it(view):
    a = view.doc.active_sketch.add_line((5.0, 5.0), (30.0, 9.0))
    select(view, a)
    first = QRectF(view.context_bar.geometry())
    view.dim_badges = {"d1": (QRectF(first.center().x(), first.top(), 40, 18),)}
    view.context_bar.refresh()
    assert not QRectF(view.context_bar.geometry()).intersects(view.dim_badges["d1"][0])
    view.dim_badges = {}


def test_the_guide_lines_go_with_the_tool(view):
    view.set_sketch_tool("LINE")
    view.active_snap = SnapResult(uv=(1.0, 1.0), snap_type="ANGLE", guide_line=((0.0, 0.0), (9.0, 9.0)))
    view.set_sketch_tool("NONE")
    assert view.active_snap is None


def test_a_closed_shape_shows_the_colour_of_its_state(view):
    """The profile tint had its own outline, which hid whether the lines were loose or defined."""
    if QApplication.instance().platformName() in ("offscreen", "minimal"):
        pytest.skip("needs a display with OpenGL")
    from omacad.ui.settings import get_settings
    doc = view.doc
    lines = doc.active_sketch.add_rect((0.0, 0.0), (80.0, 50.0))
    assert doc.add_constraints(doc.active_sketch.sketch_id, [("FIX", [l.entity_id], []) for l in lines])
    sk = doc.active_sketch
    view.show()
    view.align_to_plane(sk.plane)
    view.zoom_to_sketch(sk.sketch_id)
    for _ in range(80):
        QApplication.processEvents()
        QThread.msleep(10)
    img = view.grabFramebuffer()
    at = view.world_to_screen(sk.plane.uv_to_world(80.0, 15.0))
    if img.isNull() or at is None or not view.isValid():
        pytest.skip("no OpenGL here")
    k = img.width() / view.width()
    near = [img.pixelColor(int(at[0] * k) + dx, int(at[1] * k)) for dx in range(-3, 4)]
    if all(c.lightness() == 0 for c in near):
        pytest.skip("no OpenGL here")
    want = get_settings().sketch_fully_constrained_color_rgb01()
    assert want[1] > max(want[0], want[2])                      # the default is green
    assert any(c.green() > c.red() + 40 and c.green() > c.blue() + 20 for c in near), [c.name() for c in near]
    view.hide()
