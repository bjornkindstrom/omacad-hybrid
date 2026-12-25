"""Scale: a body larger or smaller by a factor or to a size, as a step in the history."""
import math

import numpy as np
import pytest

from omacad.io.exporter import Exporter
from omacad.model import brep
from omacad.model.document import Document
from omacad.model.model_dimensions import dimensions_for


def _bounds(doc, bid):
    return pytest.approx(doc.bodies[bid].manifold.bounding_box(), abs=1e-4)


def _box(at=(5.0, 7.0, 3.0)):
    doc = Document()
    doc.add_box(10, 20, 30)
    bid = next(iter(doc.bodies))
    doc.move_body(bid, *(np.array(at) - doc.bodies[bid].manifold.bounding_box()[:3]))
    return doc, bid


@pytest.mark.parametrize("pivot, box", [("bottom", (0, -3, 3, 20, 37, 63)), ("center", (0, -3, -12, 20, 37, 48)),
                                        ("origin", (10, 14, 6, 30, 54, 66))])
def test_the_chosen_point_stays_in_place(pivot, box):
    doc, bid = _box()
    doc.scale_body(bid, 2.0, pivot=pivot)
    assert box == _bounds(doc, bid)
    assert doc.bodies[bid].manifold.volume() == pytest.approx(6000.0 * 8.0, rel=1e-6)


def test_per_direction_undo_edit_and_saved_file():
    doc, bid = _box((0.0, 0.0, 0.0))
    doc.scale_body(bid, 2.0, 1.0, 0.5, uniform=False)
    assert (-5, 0, 0, 15, 20, 15) == _bounds(doc, bid)
    doc.undo()
    assert (0, 0, 0, 10, 20, 30) == _bounds(doc, bid)
    doc.redo()
    index = len(doc.timeline.features) - 1
    assert doc.edit_feature(index, uniform=True, fx=3.0)
    assert doc.bodies[bid].manifold.volume() == pytest.approx(6000.0 * 27.0, rel=1e-6)
    again = Document()
    Exporter.apply_dict(again, Exporter.document_to_dict(doc))
    assert _bounds(again, bid) == tuple(doc.bodies[bid].manifold.bounding_box())


def test_formula_follows_and_an_impossible_scale_is_an_error():
    from omacad.model.document import Parameter
    doc, bid = _box()
    doc.set_parameters([Parameter("size", "2")])
    doc.scale_body(bid, 2.0, exprs={"fx": "size/2+1"})
    doc.set_parameters([Parameter("size", "4")])
    assert doc.bodies[bid].manifold.volume() == pytest.approx(6000.0 * 27.0, rel=1e-6)
    doc.set_parameters([Parameter("size", "-2")])
    assert doc.timeline.features[-1].error
    assert doc.bodies[bid].manifold.volume() == pytest.approx(6000.0, rel=1e-6)


def test_a_moved_copy_of_a_scaled_body_is_scaled_too():
    doc, bid = _box()
    doc.scale_body(bid, 2.0)
    doc.move_body(bid, dx=100.0, copy_body=True)
    assert [b.manifold.volume() for b in doc.bodies.values()] == pytest.approx([48000.0, 48000.0], rel=1e-6)


def test_steps_before_the_scale_are_shown_with_it_but_not_as_sizes():
    doc, bid = _box((0.0, 0.0, 0.0))
    box_step = doc.timeline.features[0].feature_id
    assert len(dimensions_for(doc, bid)[0]) == 3
    doc.scale_body(bid, 2.0, pivot="origin")
    assert dimensions_for(doc, bid)[0] == []                 # the box says 10, the model measures 20
    assert np.allclose(np.linalg.det(doc.placement_after(box_step)[:3, :3]), 8.0)


def test_a_pattern_of_a_step_before_the_scale_copies_it_scaled():
    doc = Document()
    doc.add_box(40, 10, 5)
    bid = next(iter(doc.bodies))
    doc.move_body(bid, *(-np.array(doc.bodies[bid].manifold.bounding_box()[:3])))
    sk = doc.start_sketch("XY")
    sk.add_rect((2.0, 2.0), (6.0, 6.0))
    sk.solve_profiles()
    doc.finish_sketch()
    doc.extrude_profile(sk.sketch_id, 0, 5.0, operation="cut")
    cut = doc.timeline.features[-1].feature_id
    assert doc.bodies[bid].manifold.volume() == pytest.approx(2000.0 - 80.0, rel=1e-6)
    doc.scale_body(bid, 2.0, pivot="origin")
    doc.add_pattern([cut], kind="linear", axis1="x", count1=3, spacing1=20.0)
    assert doc.bodies[bid].manifold.volume() == pytest.approx(8.0 * (2000.0 - 3 * 80.0), rel=1e-5)


@pytest.mark.skipif(not brep.available(), reason="OpenCascade is not installed")
def test_even_scale_keeps_an_exact_cylinder():
    shape = brep.transform(brep.cylinder(5.0, 10.0), np.diag([2.0, 2.0, 2.0, 1.0]))
    assert brep.volume(shape) == pytest.approx(math.pi * 100.0 * 20.0, rel=1e-9)
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    assert any(BRepAdaptor_Surface(f).GetType() == GeomAbs_Cylinder for f in brep._faces(shape))


def test_script_scale(tmp_path):
    from omacad.scripting.runner import run_script
    path = tmp_path / "s.py"
    path.write_text("NAME = \"Scaled\"\n\n\ndef run(ctx, p):\n    b = ctx.box(10, 20, 30)\n    ctx.scale(b, 2)\n    ctx.scale(b, (1, 1, 0.5))\n")
    doc = Document()
    run_script(doc, path)
    assert next(iter(doc.bodies.values())).manifold.volume() == pytest.approx(6000.0 * 4.0, rel=1e-6)


# ---- the panel ------------------------------------------------------------------------------------------------------
@pytest.fixture
def win():
    from PySide6.QtWidgets import QApplication
    from omacad.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow()
    w.viewport.paintGL = lambda: None
    w.viewport.initializeGL = lambda: None
    w.doc.add_box(37, 20, 30)
    yield w
    w.close()


def test_a_typed_size_gives_exactly_that_size(win):
    bid = next(iter(win.doc.bodies))
    win.ribbon.scale_clicked.emit()
    dlg = win.inspector.current_tool_dlg
    dlg.sizes[0].setValue(100.0)
    assert dlg.sizes[1].value() == pytest.approx(20.0 * 100.0 / 37.0, abs=1e-3)
    dlg.accept()
    bb = win.doc.bodies[bid].manifold.bounding_box()
    assert bb[3] - bb[0] == pytest.approx(100.0, abs=1e-6)
    assert win.doc.bodies[bid].visible and win.viewport.preview_mesh is None


def test_directions_on_their_own_cancel_and_edit(win, monkeypatch):
    from omacad.ui import feature_edit
    from omacad.ui.dialogs.scale_dlg import ScaleBodyDialog
    bid = next(iter(win.doc.bodies))
    win.prompt_scale_body()
    dlg = win.inspector.current_tool_dlg
    dlg.factors[0].set_expression("3/2")
    dlg.chk_uniform.setChecked(False)
    dlg.sizes[2].setValue(60.0)
    assert dlg.scale() == pytest.approx([1.5, 1.5, 2.0])
    dlg.reject()
    assert len(win.doc.timeline.features) == 1 and win.doc.bodies[bid].visible

    win.prompt_scale_body()
    dlg = win.inspector.current_tool_dlg
    dlg.factors[0].set_expression("3/2")
    dlg.accept()
    assert win.doc.timeline.features[-1].exprs == {"fx": "3/2"}

    def change(self):
        assert self.factors[0].expression() == "3/2" and self.sizes[0].value() == pytest.approx(55.5)
        self.chk_uniform.setChecked(False)
        self.factors[1].setValue(1.0)
        return 1
    monkeypatch.setattr(ScaleBodyDialog, "exec", change)
    feature_edit.edit_feature(win, win.doc, 1)
    bb = win.doc.bodies[bid].manifold.bounding_box()
    assert [bb[i + 3] - bb[i] for i in range(3)] == pytest.approx([55.5, 20.0, 45.0], abs=1e-4)
