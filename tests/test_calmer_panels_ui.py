"""Panels that show only what matters: fields of the chosen joint, step sizes in the tree, measures of the selection."""
import math

import manifold3d as m3d
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QLabel

from omacad.model import print_estimate
from tests.test_press_pull_and_solid_bar_ui import window     # noqa: F401
from tests.test_split_joint_ui import choose, open_panel


def shown(window):
    return [x.text() for x in window.inspector.info_container.findChildren(QLabel) if not x.isHidden() and x.text()]


def test_print_estimate():
    thin = m3d.Manifold.cube((100, 100, 1))                        # all skin
    assert print_estimate.printed_volume(thin.volume(), thin.surface_area()) == pytest.approx(10000)
    cube = m3d.Manifold.cube((100, 100, 100))
    skin = 60000 * 0.85
    assert print_estimate.printed_volume(1e6, cube.surface_area()) == pytest.approx(skin + (1e6 - skin) * 0.15)
    assert print_estimate.grams(1000) == pytest.approx(1.24)
    assert print_estimate.metres(math.pi * 0.875 ** 2 * 1000) == pytest.approx(1.0)


def test_the_split_panel_is_short_until_a_joint_is_chosen(window):
    dlg, _ = open_panel(window)
    QApplication.processEvents()
    low = dlg.sizeHint().height()
    assert not dlg.spin_joint_depth.isVisible() and not dlg.spin_lip_height.isVisible()
    choose(dlg, "dovetail")
    QApplication.processEvents()
    assert dlg.spin_joint_width.isVisible() and dlg.chk_joint_turn.isVisible() and not dlg.spin_pin_diameter.isVisible()
    assert dlg.sizeHint().height() > low + 60
    choose(dlg, "loose")
    assert dlg.spin_pin_diameter.isVisible() and not dlg.cmb_joint_on.isVisible() and not dlg.spin_joint_width.isVisible()
    choose(dlg, "dovetail")
    labels = [x.text() for x in dlg.findChildren(QLabel) if x.isVisible()]
    assert "Width:" in labels and "Diameter:" not in labels                      # a field comes back with its label
    choose(dlg, "loose")
    dlg.chk_lip.setChecked(True)
    labels = [x.text() for x in dlg.findChildren(QLabel) if x.isVisible()]
    assert all(f._form_label.text() in labels for f in (dlg.spin_lip_height, dlg.spin_lip_width, dlg.cmb_lip_style))
    assert dlg.spin_lip_height.isVisible() and not dlg.spin_joint_depth.isVisible()
    QApplication.processEvents()
    for spin in (dlg.spin_lip_height, dlg.spin_lip_clearance):
        assert spin.height() >= spin.minimumSizeHint().height()                  # shown again at full height
    dlg.reject()


def test_the_tree_tells_a_steps_size_and_the_name_only_once(window):
    from omacad.ui.object_browser import FEATURE_ROLE, HINT_ROLE
    window.browser.refresh_tree()
    rows = [item for item, _ in window.browser._walk()]
    step = next(r for r in rows if r.data(0, FEATURE_ROLE))
    f = window.doc.timeline.features[0]
    assert step.data(0, HINT_ROLE) == f"{f.length:g} × {f.width:g} × {f.height:g} mm"
    assert step.text(0).endswith(f.name)                                         # renaming starts from the name alone
    body = next(r for r in rows if (r.data(0, 256) or ("",))[0] == "body")
    assert body.text(0).split()[-1] == "Body"
    window.browser.tree.viewport().grab()                                        # the hint is painted without trouble


def test_the_inspector_measures_what_is_selected(window):
    vp, doc = window.viewport, window.doc
    body = next(iter(doc.bodies.values()))
    doc.select_body(None)
    text = shown(window)
    assert "Print:" in text and "Sketches:" not in text
    edge = next(e for e in body.edges if e.kind == "line")
    vp.selected_edges = [edge]
    vp.edges_selection_changed.emit()
    assert "Length:" in shown(window)
    vp.selected_edges = [e for e in body.edges if e.kind == "line"]
    vp.edges_selection_changed.emit()
    lo, hi = body.manifold.bounding_box()[:3], body.manifold.bounding_box()[3:]
    assert f"{4 * sum(b - a for a, b in zip(lo, hi)):g} mm" in shown(window)
    vp.clear_edge_selection()
    top = next(f for f in body.faces if f.normal[2] > 0.9)
    vp.select_face(body.body_id, top)
    assert f"{top.area:,.1f} mm²".replace(",", " ") in shown(window) and "Height (Z):" in shown(window)
    vp.clear_face_selection()
    assert "Steps:" in shown(window)


def test_a_hole_shows_its_diameter_and_several_bodies_their_sum(window):
    from omacad.model.similar import curved_surfaces
    vp, doc = window.viewport, window.doc
    pin = doc.add_cylinder(4, 10)
    pin_id = pin.body_id
    tris = curved_surfaces(doc.bodies[pin_id])[0][1]
    vp.selected_faces = [(pin_id, tris)]
    vp._faces_changed()
    assert "8 mm" in shown(window) and "10 mm" in shown(window)
    vp.clear_face_selection()
    for body_id in doc.bodies:
        doc.select_body(body_id, multi=True)
    total = sum(b.manifold.volume() for b in doc.bodies.values())
    assert f"{total:,.1f} mm³".replace(",", " ") in shown(window)


def test_the_green_check_has_no_corners(window):
    from omacad.ui.apply_button import _make_button
    button = _make_button(window.viewport)
    picture = QImage(button.size(), QImage.Format.Format_ARGB32)
    picture.fill(0)
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget
    button.render(picture, QPoint(), renderFlags=QWidget.RenderFlag(0))
    assert picture.pixelColor(1, 1).alpha() == 0 and picture.pixelColor(18, 6).green() > 120
    button.deleteLater()


def test_other_panels_hide_what_does_not_apply(window):
    from omacad.ui.dialogs.joint_dlg import JointDialog
    from omacad.ui.dialogs.lid_dlg import LidDialog
    from omacad.ui.dialogs.primitives_dlg import BoxDialog, CylinderDialog
    doc, inspector = window.doc, window.inspector

    def labels(dlg):
        QApplication.processEvents()
        return [x.text() for x in dlg.findChildren(QLabel) if x.isVisible()]

    lid = LidDialog(doc, window)
    inspector.dock_tool(lid)
    assert not {"Grip size", "Grip length", "Chamfer size / fillet radius"} & set(labels(lid))
    lid.grip.setCurrentIndex(lid.grip.findData("bead"))
    assert "Grip size" in labels(lid) and "Grip length" not in labels(lid) and lid.groove.isVisible()
    lid.edge_kind.setCurrentIndex(1)
    lid.grip.setCurrentIndex(lid.grip.findData("ribs"))
    assert {"Grip size", "Grip length", "Grips per side", "Chamfer size / fillet radius"} <= set(labels(lid))
    lid.reject()

    joint = JointDialog(doc, window)
    inspector.dock_tool(joint)
    assert "Min limit:" in labels(joint)
    joint.chk_limits.setChecked(False)
    assert "Min limit:" not in labels(joint) and not joint.spn_max.isVisible()
    joint.chk_limits.setChecked(True)
    assert {"Min limit:", "Max limit:"} <= set(labels(joint))
    joint.reject()

    for kind in (BoxDialog, CylinderDialog):
        dlg = kind(window)
        inspector.dock_tool(dlg)
        dlg.spn_wall.setValue(0)
        assert "Inner Edge:" not in labels(dlg) and not dlg.spn_inner_round.isVisible()
        dlg.spn_wall.setValue(2)
        assert "Inner Edge:" in labels(dlg) and dlg.cmb_inner_kind.isVisible() and dlg.spn_inner_round.isVisible()
        dlg.cmb_placement.setCurrentIndex(dlg.cmb_placement.findData("bottom_origin"))
        assert "Target Face:" not in labels(dlg)
        dlg.cmb_placement.setCurrentIndex(dlg.cmb_placement.findData("on_face"))
        assert "Target Face:" in labels(dlg) and dlg.btn_face.isVisible()
        dlg.reject()


def test_the_inspector_tells_a_bodys_colour(window):
    body_id = next(iter(window.doc.bodies))
    window.doc.set_body_color(body_id, [1.0, 0.0, 0.0, 1.0])
    window.doc.select_body(body_id)
    assert any("#FF0000" in t for t in shown(window))
