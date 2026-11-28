"""Sketch UI: independent presets, staged numeric geometry and diagnostic navigation."""
import math

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.sketch_entities import SketchLine
from omacad.model.sketch_gaps import open_ends
from omacad.ui.sketch_guidance import tool_hint
from omacad.ui.viewport import Viewport3D


@pytest.fixture
def vp():
    app = QApplication.instance() or QApplication([])
    doc = Document()
    doc.start_sketch()
    view = Viewport3D(doc)
    view.sketch_palette.chk_auto_constraints.setChecked(False)
    yield view
    view.set_sketch_tool("NONE")
    view.close()
    view.deleteLater()
    app.processEvents()


def begin(vp, tool):
    vp.set_sketch_tool(tool)
    vp.sketch_start_uv = (0., 0.)
    vp._raw_mouse_uv = (10., 5.)
    vp._arm_dyn()
    vp._refresh_dyn()


def test_unlock_only_one_preset(vp):
    begin(vp, "RECT")
    vp.tool_panel.spins["Width"].setValue(25)
    vp.tool_panel.spins["Height"].setValue(12)
    vp.tool_panel.lock_buttons["Height"].click()
    vp._raw_mouse_uv = (3, 8)
    vp._refresh_dyn()
    assert vp.sketch_current_uv == pytest.approx((25, 8))
    assert vp.tool_panel.locks == {"Width": 25}


@pytest.mark.parametrize("tool,first,size,last,width", [
    ("ELLIPSE", "Major axis", 40., "Minor axis", 10.),
    ("SLOT", "Centre distance", 40., "Width", 2.),
])
def test_staged_fields_commit_exact_geometry(vp, tool, first, size, last, width):
    begin(vp, tool)
    vp.tool_panel.spins[first].setValue(size)
    vp.tool_panel.spins["Angle"].setValue(30)
    vp._commit_sketch_point(vp.sketch_current_uv)
    assert vp.dyn.names == [last]
    vp.tool_panel.spins[last].setValue(width)
    vp._refresh_dyn()
    vp._commit_sketch_point(vp.sketch_current_uv)
    ent = vp.doc.active_sketch.entities[-1]
    if tool == "ELLIPSE":
        assert ent.major == pytest.approx(size / 2)
        assert ent.minor == pytest.approx(width / 2)
        assert ent.angle == pytest.approx(math.radians(30))
    else:
        assert math.dist(ent.center1, ent.center2) == pytest.approx(size)
        assert ent.radius == pytest.approx(width / 2)


def test_center_arc_enter_uses_signed_sweep(vp):
    begin(vp, "CENTER_ARC")
    vp.tool_panel.spins["Radius"].setValue(20)
    vp.tool_panel.spins["Start angle"].setValue(30)
    vp._commit_sketch_point(vp.sketch_current_uv)
    assert vp.dyn.names == ["Sweep angle"]
    vp.tool_panel.spins["Sweep angle"].setValue(-240)
    QTest.keyClick(vp, Qt.Key.Key_Return)
    arc = vp.doc.active_sketch.entities[-1]
    assert arc.get_circle_params()[1] == pytest.approx(20)
    expected = (20 * math.cos(math.radians(-210)), 20 * math.sin(math.radians(-210)))
    assert arc.p_end == pytest.approx(expected)


def test_invalid_formula_blocks_mouse_commit_and_explains(vp):
    begin(vp, "RECT")
    vp.dyn.texts = ["10/", "20"]
    assert "operator" in vp.dyn.error(0)
    vp._commit_sketch_point((10, 20))
    assert not vp.doc.active_sketch.entities
    assert vp.dyn.texts[0] == "10/"


def test_escape_returns_to_previous_numeric_stage(vp):
    begin(vp, "ELLIPSE")
    vp._commit_sketch_point((10, 0))
    QTest.keyClick(vp, Qt.Key.Key_Escape)
    assert vp.sketch_second_uv is None
    assert vp.dyn.names == ["Major axis", "Angle"]


def test_gap_search_works_above_old_limit(vp):
    sk = vp.doc.active_sketch
    sk.entities = [SketchLine(str(i), (i * 20., 50.), (i * 20. + 5, 50.)) for i in range(450)]
    sk.entities += [SketchLine("a", (0, 0), (10, 0)), SketchLine("b", (10, 0), (10, 5))]
    assert set(open_ends(sk)) == {(0, 0), (10, 5)}
    assert len(vp.sketch_open_ends(sk)) == 2
    messages = []
    vp.status_message.connect(messages.append)
    vp.next_sketch_gap()
    vp.next_sketch_gap()
    assert "2/2" in messages[-1] and "mm" in messages[-1]


def test_free_selection_and_zoom_do_not_modify_sketch(vp):
    sk = vp.doc.active_sketch
    line = sk.add_line((100, 100), (120, 105))
    sk.free_ids = {line.entity_id}
    before = sk.to_dict()
    vp.select_free_sketch_elements(zoom=True)
    assert vp.selected_entities == {line.entity_id}
    assert sk.to_dict() == before
    assert vp.target == pytest.approx(sk.plane.uv_to_world(110, 102.5))


def test_view_options_preserve_values_when_collapsed(vp):
    palette = vp.sketch_palette
    palette.chk_show_dims.setChecked(False)
    palette.view_toggle.click()
    assert not palette.view_options.isHidden()
    palette.view_toggle.click()
    assert palette.view_options.isHidden()
    assert not palette.chk_show_dims.isChecked()


def test_guidance_changes_with_stage(vp):
    begin(vp, "ELLIPSE")
    assert "2/3" in tool_hint(vp)
    vp._commit_sketch_point((10, 0))
    assert "3/3" in tool_hint(vp) and "minor axis" in tool_hint(vp)


def test_snap_hint_describes_actual_line_relation(vp):
    from omacad.model.sketch_snap import SnapResult
    from omacad.ui.sketch_guidance import snap_hint
    begin(vp, "LINE")
    vp.sketch_current_uv = (10, 0)
    vp.active_snap = SnapResult(uv=(10, 0), snap_type="ORTHO_H")
    assert "position only" in snap_hint(vp)
    vp.sketch_palette.chk_auto_constraints.setChecked(True)
    assert "Horizontal" in snap_hint(vp)
    assert not vp.doc.active_sketch.constraints  # prediction does not mutate the sketch


def test_panel_labels_and_hint_fit_a_narrow_palette(vp):
    from PySide6.QtWidgets import QFormLayout
    begin(vp, "ELLIPSE")
    panel = vp.tool_panel
    panel.set_hint(tool_hint(vp))
    vp.sketch_palette.show()
    QApplication.processEvents()
    for index in (1, 2):
        label = panel.form.itemAt(index, QFormLayout.ItemRole.LabelRole).widget()
        assert label.width() >= label.sizeHint().width()
    assert panel.hint.height() >= panel.hint.minimumHeight()
    assert not panel.form.isRowVisible(3)
    vp._commit_sketch_point((10, 0))
    assert panel.form.isRowVisible(3) and not panel.form.isRowVisible(1)


@pytest.mark.parametrize("sweep", [359.99, -359.99, 0.1, -0.1])
def test_center_arc_preview_and_commit_have_identical_endpoints(vp, sweep):
    begin(vp, "CENTER_ARC")
    vp.tool_panel.spins["Radius"].setValue(20)
    vp.tool_panel.spins["Start angle"].setValue(30)
    vp._commit_sketch_point(vp.sketch_current_uv)
    vp.tool_panel.spins["Sweep angle"].setValue(sweep)
    preview_end = vp.sketch_current_uv
    from omacad.model.sketch_entities import center_arc_points
    preview_points = center_arc_points(vp.sketch_start_uv, vp.sketch_second_uv, vp._pending_center_arc_sweep())
    QTest.keyClick(vp, Qt.Key.Key_Return)
    arc = vp.doc.active_sketch.entities[-1]
    assert arc.p_end == pytest.approx(preview_end, abs=1e-9)
    assert [arc.p_start, arc.p_mid, arc.p_end] == list(preview_points)
    assert arc.get_circle_params()[1] == pytest.approx(20, abs=1e-5)


@pytest.mark.parametrize("sweep", [0, 0.01, -0.01, 360, -360])
@pytest.mark.parametrize("commit", ["mouse", "enter"])
def test_invalid_sweep_keeps_drawing_and_explains(vp, sweep, commit):
    begin(vp, "CENTER_ARC")
    vp._commit_sketch_point((20, 0))
    vp.dyn.texts = [str(sweep)]
    vp._refresh_dyn()
    before = vp.doc.active_sketch.to_dict()
    undo_count = len(vp.doc.undo_stack)
    messages = []
    vp.status_message.connect(messages.append)
    if commit == "mouse":
        vp._commit_sketch_point(vp.sketch_current_uv)
    else:
        QTest.keyClick(vp, Qt.Key.Key_Return)
    assert vp.sketch_start_uv == (0, 0) and vp.sketch_second_uv == (20, 0)
    assert vp.dyn.texts == [str(sweep)] and vp.dyn.invalid(0)
    assert vp.doc.active_sketch.to_dict() == before
    assert len(vp.doc.undo_stack) == undo_count
    assert "Sweep" in messages[-1]


@pytest.mark.parametrize("tool,point", [("CIRCLE", (0.1, 0)), ("POLYGON", (0.1, 0)),
                                       ("RECT", (10, 0)), ("SLOT", (0, 0)), ("CENTER_ARC", (0, 0))])
def test_degenerate_shape_keeps_start_and_reports_reason(vp, tool, point):
    begin(vp, tool)
    messages = []
    vp.status_message.connect(messages.append)
    vp._commit_sketch_point(point)
    assert vp.sketch_start_uv == (0, 0)
    assert not vp.doc.active_sketch.entities
    assert messages[-1]


@pytest.mark.parametrize("tool,field,value", [("ELLIPSE", "Minor axis", 0.01), ("SLOT", "Width", 0.01)])
def test_too_small_width_keeps_axis_and_input(vp, tool, field, value):
    begin(vp, tool)
    vp._commit_sketch_point((20, 0))
    vp.tool_panel.spins[field].setValue(value)
    vp._commit_sketch_point(vp.sketch_current_uv)
    assert vp.sketch_second_uv == (20, 0)
    assert not vp.doc.active_sketch.entities
    assert vp.dyn.invalid(0)


def test_escape_clears_only_current_stage_locks(vp):
    begin(vp, "ELLIPSE")
    vp.tool_panel.spins["Major axis"].setValue(40)
    vp.tool_panel.spins["Angle"].setValue(30)
    vp._commit_sketch_point(vp.sketch_current_uv)
    vp.tool_panel.spins["Minor axis"].setValue(10)
    QTest.keyClick(vp, Qt.Key.Key_Escape)
    assert vp.tool_panel.locks == {"Major axis": 40, "Angle": 30}
    QTest.keyClick(vp, Qt.Key.Key_Escape)
    assert vp.sketch_second_uv is None
    assert vp.dyn.locked_values() == {"Major axis": 40, "Angle": 30}


def test_repeated_arc_uses_preset_immediately_after_second_click(vp):
    begin(vp, "CENTER_ARC")
    vp.tool_panel.lock_from_typing("Sweep angle", -240)
    vp._commit_sketch_point((20, 0))
    assert vp.dyn_live["Sweep angle"] == -240
    preview_end = vp.sketch_current_uv
    vp._commit_sketch_point(preview_end)
    assert vp.doc.active_sketch.entities[-1].p_end == pytest.approx(preview_end)


def test_unchanged_snap_hint_does_not_relayout_panel(vp, monkeypatch):
    from omacad.model.sketch_snap import SnapResult
    from omacad.ui.sketch_guidance import update_tool_hint
    begin(vp, "LINE")
    vp.active_snap = SnapResult(uv=(10, 0), snap_type="ORTHO_H")
    fits = []
    monkeypatch.setattr(vp.tool_panel, "_fit_hint", lambda: fits.append(True))
    update_tool_hint(vp)
    assert len(fits) == 1
    update_tool_hint(vp)
    assert len(fits) == 1
    vp.active_snap = None
    update_tool_hint(vp)
    assert len(fits) == 2
    assert "Snap:" not in vp.tool_panel.hint.text()


def test_open_end_buttons_cycle_both_directions_without_edits(vp):
    sk = vp.doc.active_sketch
    sk.add_line((0, 0), (10, 0))
    sk.add_line((10, 0), (10, 5))
    before = sk.to_dict()
    vp.sketch_palette.btn_gaps.click()
    assert vp._gap_index == 0
    vp.sketch_palette.btn_previous_gap.click()
    assert vp._gap_index == 1
    vp.sketch_palette.btn_gaps.click()
    assert vp._gap_index == 0
    assert sk.to_dict() == before


@pytest.mark.parametrize("angle", [0, 30, 75, 135])
def test_smallest_slot_width_is_accepted_at_any_angle(vp, angle):
    begin(vp, "SLOT")
    vp.tool_panel.spins["Centre distance"].setValue(20)
    vp.tool_panel.spins["Angle"].setValue(angle)
    vp._commit_sketch_point(vp.sketch_current_uv)
    vp.tool_panel.spins["Width"].setValue(0.02)
    vp._commit_sketch_point(vp.sketch_current_uv)
    assert vp.doc.active_sketch.entities[-1].radius == pytest.approx(0.01)


def test_switching_tools_in_visible_panel_keeps_fields_visible_and_separated(vp):
    from PySide6.QtWidgets import QFormLayout, QVBoxLayout, QWidget
    from omacad.ui.sketch_guidance import update_tool_hint
    host = QWidget()
    host.resize(200, 900)
    layout = QVBoxLayout(host)
    layout.addWidget(vp.sketch_palette)
    vp.sketch_palette.show()
    host.show()  # QT_QPA_PLATFORM=offscreen, no OpenGL window is needed for layout
    try:
        for tool in ("CENTER_ARC", "ELLIPSE", "SLOT", "LINE"):
            begin(vp, tool)
            update_tool_hint(vp)
            for _ in range(3):
                QApplication.processEvents()
            panel = vp.tool_panel
            last_bottom = panel.hint.geometry().bottom()
            for row, name in enumerate(panel.spins, 1):
                if not panel.form.isRowVisible(row):
                    continue
                label = panel.form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget()
                spin = panel.spins[name]
                assert spin.isVisible(), (tool, name)
                assert spin.height() >= spin.minimumSizeHint().height()
                assert label.geometry().top() > last_bottom
                assert spin.parentWidget().geometry().top() > label.geometry().bottom()
                last_bottom = spin.parentWidget().geometry().bottom()
    finally:
        vp.sketch_palette.setParent(vp)
        host.close()
        host.deleteLater()
