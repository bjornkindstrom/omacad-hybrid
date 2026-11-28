"""Tests for sketch reference dimensions, geometry diagnostics, and the inspector relations/diagnostics widgets."""
import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.sketch_diagnostics import scan_sketch
from omacad.model.sketch_entities import SketchArc
from omacad.ui.side_panel import InspectorPanel
from omacad.ui.sketch_inspector import SketchDiagnosticsWidget, SketchRelationsWidget


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class _StubViewport:
    def __init__(self):
        self.selected_entities = set()
        self.highlighted = ()
        self.highlighted_dim = None
        self.zoomed = None
        self.messages = []

        class _Sig:
            def __init__(self, target):
                self._target = target

            def emit(self, msg):
                self._target.append(msg)

        self.status_message = _Sig(self.messages)

    def highlight_sketch_entities(self, entity_ids=(), dim_id=None):
        self.highlighted = tuple(entity_ids or ())
        self.highlighted_dim = dim_id

    def zoom_to_sketch_entities(self, entity_ids=(), points=()):
        self.zoomed = (tuple(entity_ids or ()), tuple(points or ()))


def _make_sketch_doc():
    doc = Document()
    sk = doc.start_sketch()
    l1 = sk.add_line((0.0, 0.0), (20.0, 0.0))
    l2 = sk.add_line((20.0, 0.0), (20.0, 10.0))
    return doc, sk, l1, l2


def test_reference_dimension_tracks_geometry_without_constraining_solver():
    doc, sk, l1, l2 = _make_sketch_doc()
    assert doc.add_constraints(sk.sketch_id, [("HORIZONTAL", [l1.entity_id], [])])
    assert doc.add_reference_dimension(sk.sketch_id, "LENGTH", l1.entity_id)

    ref_dim = next(d for d in sk.dimensions if d.is_reference)
    assert ref_dim.value == pytest.approx(20.0)
    assert not doc.update_dimension(sk.sketch_id, ref_dim.dim_id, 50.0)
    assert ref_dim.value == pytest.approx(20.0)

    driving_dim = next(d for d in sk.dimensions if not d.is_reference and d.target_entity_id == l1.entity_id)
    assert doc.update_dimension(sk.sketch_id, driving_dim.dim_id, 32.0)
    assert ref_dim.value == pytest.approx(32.0)

    # Toggle driving -> reference -> driving and undo
    assert doc.set_dimension_reference(sk.sketch_id, driving_dim.dim_id, True)
    assert driving_dim.is_reference
    assert doc.undo()
    assert not next(d for d in sk.dimensions if d.dim_id == driving_dim.dim_id).is_reference

    # Serialization preserves is_reference and drops expr on reference dims
    raw = sk.to_dict()
    restored = type(sk).from_dict(raw)
    assert sum(1 for d in restored.dimensions if d.is_reference) == 1


def test_scan_sketch_finds_duplicates_overlaps_short_and_degenerate():
    doc = Document()
    sk = doc.start_sketch()
    sk.add_line((0.0, 0.0), (10.0, 0.0))
    sk.add_line((0.0, 0.0), (10.0, 0.0))        # duplicate line
    sk.add_line((4.0, 0.0), (15.0, 0.0))        # overlapping collinear line
    sk.add_line((15.0, 0.0), (20.0, 0.0))       # endpoint contact only -> not overlap
    sk.add_line((0.0, 5.0), (0.005, 5.0))       # short line
    sk.add_circle((30.0, 0.0), 5.0)
    sk.add_circle((30.0, 0.0), 5.0)             # duplicate circle
    c_con = sk.add_circle((30.0, 0.0), 5.0)
    c_con.is_construction = True
    sk.entities.append(SketchArc("A_deg", (0.0, 0.0), (0.0, 0.0), (0.0, 0.0)))

    issues = scan_sketch(sk, tolerance=0.01, include_construction=False)
    kinds = [i.kind for i in issues]
    assert "duplicate" in kinds
    assert "overlap" in kinds
    assert "short" in kinds
    assert "degenerate" in kinds
    assert not any(c_con.entity_id in i.entity_ids for i in issues)

    issues_with_con = scan_sketch(sk, tolerance=0.01, include_construction=True)
    assert any(c_con.entity_id in i.entity_ids for i in issues_with_con)

    with pytest.raises(ValueError):
        scan_sketch(sk, tolerance=0.0)


def test_relations_widget_filters_highlights_toggles_and_deletes(app):
    doc, sk, l1, l2 = _make_sketch_doc()
    # Remove l2's auto-dimension so the test has 2 constraints + 1 dimension on l1
    sk.dimensions = [d for d in sk.dimensions if d.target_entity_id == l1.entity_id]
    assert doc.add_constraints(sk.sketch_id, [
        ("HORIZONTAL", [l1.entity_id], []),
        ("VERTICAL", [l2.entity_id], []),
    ])

    vp = _StubViewport()
    vp.selected_entities = {l2.entity_id}
    w = SketchRelationsWidget(doc, sk, viewport=vp, selected_entities=vp.selected_entities)
    assert w.list_widget.count() == 3

    # Filter to selected geometry (l2 -> only VERTICAL)
    idx = w.scope_combo.findData("selected")
    w.scope_combo.setCurrentIndex(idx)
    assert w.list_widget.count() == 1
    assert "Vertical" in w.list_widget.item(0).text()

    # Back to all, filter to dimensions
    w.scope_combo.setCurrentIndex(w.scope_combo.findData("all"))
    w.type_combo.setCurrentIndex(w.type_combo.findData("dimensions"))
    assert w.list_widget.count() == 1
    w.list_widget.setCurrentRow(0)
    assert vp.highlighted == (l1.entity_id,)
    assert vp.highlighted_dim is not None

    w._zoom_selected()
    assert vp.zoomed[0] == (l1.entity_id,)

    # Toggle to reference, then delete with undo
    w._toggle_reference_selected()
    assert sk.dimensions[0].is_reference
    w._delete_selected()
    assert len(sk.dimensions) == 0
    assert doc.undo()
    assert len(sk.dimensions) == 1


def test_diagnostics_widget_and_inspector_integration(app):
    doc = Document()
    sk = doc.start_sketch()
    l1 = sk.add_line((0.0, 0.0), (10.0, 0.0))
    l2 = sk.add_line((0.0, 0.0), (10.0, 0.0))

    vp = _StubViewport()
    diag = SketchDiagnosticsWidget(doc, sk, viewport=vp)
    diag.btn_toggle.setChecked(True)
    assert diag.issues_list.count() == 1
    diag.issues_list.setCurrentRow(0)
    assert set(vp.highlighted) == {l1.entity_id, l2.entity_id}

    diag._remove_issue_entity()
    assert len(sk.entities) == 1
    assert doc.undo()
    assert len(sk.entities) == 2

    panel = InspectorPanel(doc)
    assert panel.findChild(SketchRelationsWidget) is not None
    assert panel.findChild(SketchDiagnosticsWidget) is not None
