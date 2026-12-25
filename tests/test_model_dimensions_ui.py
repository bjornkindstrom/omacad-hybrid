"""Sizes shown on the selected body or face, and typed there (View > Model Dimensions)."""
import os

import numpy as np
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from omacad.model import model_dimensions as md
from omacad.model.document import Document
from omacad.ui.inline_value import InlineValueBox
from omacad.ui.settings import get_settings
from tests.test_box_select_ui import click
from tests.test_press_pull_and_solid_bar_ui import window     # noqa: F401

needs_gl = pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") == "offscreen", reason="needs OpenGL")
SLANTED = dict(plane_origin=[5, -3, 8], plane_normal=[1, 2, 2], translation=[1, 2, 3])
MAKERS = {
    "box": (lambda d, **k: d.add_box(30, 20, 10, **k), {"length": 30, "width": 20, "height": 10}),
    "cylinder": (lambda d, **k: d.add_cylinder(8, 25, **k), {"radius": 8, "height": 25}),
    "cone": (lambda d, **k: d.add_cone(9, 4, 12, **k), {"radius": 9, "top_radius": 4, "height": 12}),
    "prism": (lambda d, **k: d.add_prism(20, 15, **k), {"across_flats": 20, "height": 15}),
    "sphere": (lambda d, **k: d.add_sphere(7, **k), {"radius": 7}),
}


def sizes(dims):
    return {d.key: d.value for d in dims}


def draw(vp):
    """Paint the dimensions without OpenGL."""
    image = QImage(vp.width(), vp.height(), QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    vp._label_rects = []
    vp.draw_dimensions(painter)
    vp.draw_model_dimensions(painter)
    painter.end()
    return {d.key: rect for rect, d in vp.model_badges}


def type_value(monkeypatch, vp, value, expr=None):
    monkeypatch.setattr(vp, "prompt_dimension_value", lambda *a, **k: (value, expr))


def on_surface(body, points, tol):
    corners = np.asarray(body.manifold.to_mesh().vert_properties)[:, :3]
    return all(np.linalg.norm(corners - p, axis=1).min() < tol for p in points)


@pytest.mark.parametrize("center", ["bottom_center", "center", "corner"])
@pytest.mark.parametrize("place", [{}, SLANTED])
@pytest.mark.parametrize("kind", MAKERS)
def test_dimensions_lie_on_the_body_also_after_a_move(kind, place, center):
    doc = Document()
    make, expected = MAKERS[kind]
    make(doc, center=center, **place)
    body_id, = doc.bodies
    for moved in (False, True):
        if moved:
            doc.move_body(body_id, dx=12, dy=-4, rx=30, rz=50)
        dims, sketch = md.dimensions_for(doc, body_id)
        assert sizes(dims) == pytest.approx(expected) and sketch is None
        for dim in dims:
            length = np.linalg.norm(dim.places[:, 1] - dim.places[:, 0], axis=1)
            assert length == pytest.approx(dim.value, abs=1e-4), dim.key
            if dim.key in ("length", "width", "height") and kind == "box":
                assert on_surface(doc.bodies[body_id], dim.places.reshape(-1, 3), 1e-3)
            elif kind == "cylinder" or kind == "cone" and dim.key != "height":
                assert on_surface(doc.bodies[body_id], dim.places[:, 1], 0.7), dim.key


def bored_plate():
    """A 40 x 30 x 10 extrusion with a cut circle, a counterbored blind hole and a through hole."""
    doc = Document()
    sk = doc.start_sketch("XY")
    sk.add_rect((0, 0), (40, 30))                            # comes with a width and a height
    doc.finish_sketch()
    doc.extrude_profile(sk.sketch_id, 0, 10.0)
    body_id, = doc.bodies
    return doc, body_id, sk


def wall(centre, radius, z0, z1):
    a = np.linspace(0, 6, 20)
    ring = np.column_stack([centre[0] + radius * np.cos(a), centre[1] + radius * np.sin(a)])
    return np.vstack([np.column_stack([ring, np.full(20, z)]) for z in (z0, z1)])


def test_an_extrusion_shows_its_height_and_its_sketch():
    doc, body_id, sk = bored_plate()
    dims, (sketch, plane) = md.dimensions_for(doc, body_id)
    assert sizes(dims) == {"distance": 10} and sketch is doc.sketches[sk.sketch_id]
    doc.move_body(body_id, dx=5, dz=7)
    _, (_, plane) = md.dimensions_for(doc, body_id)
    assert plane.uv_to_world(1, 1) == pytest.approx([6, 1, 7])


def test_a_face_shows_the_step_that_made_it():
    doc, body_id, _ = bored_plate()
    doc.add_hole([{"origin": [10, 10, 10], "normal": [0, 0, 1]}], hole_type="counterbore", diameter=4, depth=8,
                 cb_diameter=8, cb_depth=3)
    doc.add_hole([{"origin": [30, 10, 10], "normal": [0, 0, 1]}], diameter=5, through=True)

    def shown(corners):
        return sizes(md.dimensions_for(doc, body_id, corners)[0])
    assert shown(wall((10, 10), 2, 2, 7)) == {"diameter": 4, "depth": 8}
    assert shown(wall((10, 10), 4, 7, 10)) == {"cb_diameter": 8, "cb_depth": 3}
    assert shown(wall((30, 10), 2.5, 0, 10)) == {"diameter": 5}
    assert shown([(0, 0, 0), (40, 0, 0), (40, 0, 10)]) == {"distance": 10}
    for f in doc.bodies[body_id].faces:                      # every real face leads somewhere
        assert md.dimensions_for(doc, body_id, f.tris)[0]


def test_a_busy_sketch_keeps_its_dimensions_to_itself(monkeypatch):
    doc, body_id, _ = bored_plate()
    monkeypatch.setattr(md, "MAX_SKETCH_DIMS", 0)
    assert md.dimensions_for(doc, body_id)[1] is None


def test_a_downward_extrusion_reads_positive_and_stays_downward():
    doc, body_id, _ = bored_plate()
    fid = next(f.feature_id for f in doc.timeline.features if f.feature_type == "extrude")
    doc.edit_feature_dimension(fid, "distance", "-10")
    for value, expr, shown in ((12.0, None, 12), (6.0, "2*3", 6)):
        dim, = md.dimensions_for(doc, body_id)[0]
        doc.edit_feature_dimension(fid, "distance", dim.new_text(value, expr))
        dim, = md.dimensions_for(doc, body_id)[0]
        assert dim.value == shown and dim.expr == expr
        assert doc.bodies[body_id].manifold.bounding_box()[2] == pytest.approx(-shown)
    assert dim.new_text(6.0, "2*3") is None


def test_an_untouched_value_is_not_rounded():
    doc = Document()
    doc.add_cylinder(8.12345, 5)
    dim = md.dimensions_for(doc, next(iter(doc.bodies)))[0][0]
    assert dim.new_text(8.12, None) is None and dim.new_text(8.13, None) == "8.13"


def test_boxes_show_for_one_selected_body_only(window):
    vp, doc = window.viewport, window.doc
    assert draw(vp) == {}
    body_id, = doc.bodies
    doc.select_body(body_id)
    rects = list(draw(vp).values())
    assert len(rects) == 3 and not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[:i])
    window.command_actions["model_dimensions"].trigger()
    assert draw(vp) == {} and get_settings().get("model_dimensions") is False
    window.command_actions["model_dimensions"].trigger()
    window.ribbon._emit_command("shell")
    assert draw(vp) == {}                                    # a tool shows sizes of its own


def test_a_size_is_not_said_twice(window):
    vp, doc = window.viewport, window.doc
    body_id, = doc.bodies
    assert vp.model_sizes() == set()
    doc.select_body(body_id)
    assert vp.model_sizes() == {60, 40, 20}                  # so the outer sizes (body_dims) are left out
    doc.add_cylinder(8, 25)
    doc.select_body(list(doc.bodies)[-1])
    assert vp.model_sizes() == {16, 25}


def test_typing_changes_the_body_in_one_undo_step_and_keeps_it_selected(window, monkeypatch):
    vp, doc = window.viewport, window.doc
    body_id, = doc.bodies
    face = max(doc.bodies[body_id].faces, key=lambda f: f.normal[2])
    vp.select_face(body_id, face)
    at = draw(vp)["height"].center()
    undo = len(doc.undo_stack)
    type_value(monkeypatch, vp, 35.0)
    click(vp, at.x(), at.y())
    box = doc.bodies[body_id].manifold.bounding_box()
    assert box[5] - box[2] == pytest.approx(35) and len(doc.undo_stack) == undo + 1
    assert set(draw(vp)) == {"length", "width", "height"}
    type_value(monkeypatch, vp, 35.0)
    at = draw(vp)["height"].center()
    click(vp, at.x(), at.y())
    assert len(doc.undo_stack) == undo + 1                   # the same value again is no change


def test_a_bad_value_is_told_and_changes_nothing(window, monkeypatch):
    vp, doc = window.viewport, window.doc
    doc.select_body(next(iter(doc.bodies)))
    draw(vp)
    before, said = doc.snapshot(), []
    vp.status_message.connect(said.append)
    type_value(monkeypatch, vp, 1.0, "no_such_name")
    vp.edit_model_dimension((vp.model_badges[0][1].feature_id, "length"))
    assert doc.snapshot() == before and said


def test_a_sketch_dimension_is_typed_on_the_model(window, monkeypatch):
    vp, doc = window.viewport, window.doc
    sk = doc.start_sketch("XY")
    sk.add_rect((100, 0), (140, 30))
    doc.finish_sketch()
    doc.extrude_profile(sk.sketch_id, 0, 10.0)
    body_id = list(doc.bodies)[-1]
    doc.select_body(body_id)
    vp.zoom_fit()
    vp.camera_ease.stop()
    assert set(draw(vp)) == {"distance"} and len(vp.dim_badges) == 2
    at = next(b for b in vp.dim_badges.values() if b[3] == 40)[0].center()
    type_value(monkeypatch, vp, 50.0)
    click(vp, at.x(), at.y())
    box = doc.bodies[body_id].manifold.bounding_box()
    assert box[3] - box[0] == pytest.approx(50) and doc.selected_body_ids == [body_id]


@needs_gl
def test_the_real_box_beside_the_pointer(window):
    vp, doc = window.viewport, window.doc
    body_id, = doc.bodies
    doc.select_body(body_id)
    vp.grabFramebuffer()
    at = next(rect for rect, d in vp.model_badges if d.key == "length").center()

    def type_it():
        box = vp.findChild(InlineValueBox)
        box.spin.lineEdit().setText("30*3")
        box.committed.emit()
    QTimer.singleShot(200, type_it)
    click(vp, at.x(), at.y())
    QApplication.processEvents()
    feature = doc.timeline.features[0]
    assert feature.length == 90 and feature.exprs == {"length": "30*3"}
