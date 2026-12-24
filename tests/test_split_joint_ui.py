"""The Split Body panel with pins, loose pins and a dovetail: preview, status, remembered values, editing."""
import pytest

from omacad.ui.dialogs.boolean_dlg import SplitBodyDialog
from tests.test_press_pull_and_solid_bar_ui import window     # noqa: F401


def open_panel(window):
    doc = window.doc
    body = next(iter(doc.bodies.values()))
    box = body.manifold.bounding_box()
    plane = doc.add_construction_plane(doc.origin_planes["XY"], (box[2] + box[5]) / 2)
    window.prompt_split_body(body.body_id, plane)
    return window.inspector.current_tool_dlg, body.body_id


def choose(dlg, kind):
    dlg.cmb_joint.setCurrentIndex(dlg.cmb_joint.findData(kind))


def test_the_panel_previews_and_makes_the_joint(window):
    dlg, body_id = open_panel(window)
    vp = window.viewport
    assert dlg.joint is None and not vp.display_override and not dlg.spin_pin_count.isEnabled()
    choose(dlg, "pins")
    dlg.spin_pin_diameter.setValue(4)
    dlg.spin_joint_depth.setValue(4)
    assert "2 pins Ø4 mm" in dlg.lbl_status.text() and dlg.btn_ok.isEnabled()
    assert set(vp.display_override) == {body_id}
    assert dlg.spin_pin_count.isEnabled() and not dlg.spin_joint_width.isEnabled()
    choose(dlg, "loose")
    assert "loose" in dlg.lbl_status.text() and not dlg.cmb_joint_on.isEnabled()
    dlg.accept()
    assert not vp.display_override and len(window.doc.bodies) == 3
    dlg = SplitBodyDialog(window.doc, window)
    assert dlg.cmb_joint.currentData() == "loose" and dlg.spin_pin_diameter.value() == 4        # remembered


def test_group_titles_are_not_cut_off(window):
    from PySide6.QtWidgets import QApplication, QGroupBox
    dlg, _ = open_panel(window)
    QApplication.processEvents()
    for box in dlg.findChildren(QGroupBox):
        assert box.fontMetrics().horizontalAdvance(box.title()) + 24 < box.width(), box.title()
    dlg.reject()


def test_no_room_blocks_ok_and_says_why(window):
    dlg, _ = open_panel(window)
    choose(dlg, "pins")
    dlg.spin_pin_diameter.setValue(50)
    assert not dlg.btn_ok.isEnabled() and "No room" in dlg.lbl_status.text() and not window.viewport.display_override
    dlg.spin_pin_diameter.setValue(3)
    dlg.spin_joint_depth.setValue(3)
    dlg.spin_pin_count.setValue(20)
    assert dlg.btn_ok.isEnabled()
    choose(dlg, "")
    assert dlg.btn_ok.isEnabled() and dlg.joint is None
    dlg.reject()


def test_one_kind_of_joint_at_a_time(window):
    dlg, _ = open_panel(window)
    dlg.chk_lip.setChecked(True)
    choose(dlg, "dovetail")
    assert not dlg.chk_lip.isChecked() and dlg.joint["style"] == "dovetail"
    dlg.chk_lip.setChecked(True)
    assert dlg.joint_values() is None and dlg.joint is None
    dlg.reject()


@pytest.mark.parametrize("half, on", [(0, "back"), (1, "front")])
def test_the_half_is_kept_when_the_step_is_edited(window, monkeypatch, half, on):
    dlg, body_id = open_panel(window)
    choose(dlg, "pins")
    dlg.spin_pin_diameter.setValue(4)
    dlg.spin_joint_depth.setValue(4)
    dlg.cmb_joint_on.setCurrentIndex(half)
    assert dlg.joint["on"] == on
    dlg.accept()
    doc = window.doc
    index = next(i for i, f in enumerate(doc.timeline.features) if f.feature_type == "split_body")
    seen = []

    def edit(panel):
        seen.append((panel.cmb_joint.currentData(), panel.cmb_joint_on.currentIndex(), panel.spin_pin_diameter.value(),
                     panel.grp_lip.isVisibleTo(panel)))
        panel.spin_pin_count.setValue(1)
        return True
    monkeypatch.setattr(SplitBodyDialog, "exec", edit)
    from omacad.ui import feature_edit
    assert feature_edit.edit_feature(window, doc, index)
    assert seen == [("pins", half, 4.0, False)]
    steps = [f for f in doc.timeline.features if f.feature_type == "split_body"]
    assert [len(f.joint["spots"]) for f in steps] == [1, 1]
