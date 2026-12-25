"""Variants (S, M, L) of a design: the table, switching, saving and exporting all of them."""
import pytest
import trimesh
from PySide6.QtWidgets import QComboBox, QFileDialog, QMessageBox

from omacad.io.exporter import Exporter
from omacad.model import expr as exprlib
from omacad.model import variants as vm
from omacad.model.document import Document, Parameter
from omacad.model.variants import Variant
from omacad.ui.variants_dialog import VariantsDialog
from tests.test_press_pull_and_solid_bar_ui import window     # noqa: F401


def give_sizes(doc):
    """`doc` with a box of width x 20 x width/2 and the variants S, M and L (the box is M)."""
    doc.set_parameters([Parameter("width", "40"), Parameter("half", "width/2"), Parameter("other", "7")])
    doc.add_box(40, 20, 20)
    fid = doc.timeline.features[-1].feature_id
    doc.edit_feature_dimension(fid, "length", "width")
    doc.edit_feature_dimension(fid, "height", "half")
    assert doc.set_variants([Variant("S", {"width": "30"}), Variant("M", {"width": "40"}), Variant("L", {"width": "60"})]) == []
    return doc


@pytest.fixture
def doc():
    return give_sizes(Document())


def size(doc):
    box = list(doc.bodies.values())[-1].manifold.bounding_box()
    return [round(box[i + 3] - box[i], 3) for i in range(3)]


def test_switching_is_one_undo_step_and_the_active_one_is_seen_from_the_values(doc):
    assert doc.active_variant() == "M"
    undo = len(doc.undo_stack)
    assert doc.use_variant("L") == [] and size(doc) == [60, 20, 30] and doc.active_variant() == "L"
    assert len(doc.undo_stack) == undo + 1
    assert doc.use_variant("L") == [] and len(doc.undo_stack) == undo + 1        # already there
    doc.undo()
    assert size(doc) == [40, 20, 20] and doc.active_variant() == "M"
    doc.set_parameters([Parameter("width", "41"), Parameter("half", "width/2"), Parameter("other", "7")])
    assert doc.active_variant() is None
    assert doc.use_variant("XL")


def test_variants_are_saved_undone_and_old_files_have_none(doc, tmp_path):
    path = str(tmp_path / "a.omacad")
    Exporter.save_project(doc, path)
    assert Exporter.load_project(path).variants == doc.variants
    data = Exporter.document_to_dict(doc)
    del data["variants"]
    old = Document()
    Exporter.apply_dict(old, data)
    assert old.variants == [] and "variants" not in Exporter.document_to_dict(old)
    doc.set_variants([])
    doc.undo()
    assert [v.name for v in doc.variants] == ["S", "M", "L"]


@pytest.mark.parametrize("rows, word", [
    ([Variant(" ", {"width": "1"})], "name"),
    ([Variant("a/b", {"width": "1"}), Variant("A:B", {"width": "2"})], "twice"),
    ([Variant("S", {"gone": "1"})], "no parameter"),
    ([Variant("S", {"width": "1"}), Variant("M", {"other": "1"})], "same parameters"),
    ([Variant("S", {"width": "1+"})], "S:"),
    ([Variant("S", {"width": "half"})], "S:"),                                   # goes round in a circle
])
def test_bad_tables_are_refused_and_change_nothing(doc, rows, word):
    before = doc.snapshot()
    assert word in doc.set_variants(rows)[0]
    assert doc.snapshot() == before


def test_a_parameter_the_variants_use_cannot_be_removed(doc):
    for q in ("half", "width"):
        assert doc.set_parameters([p for p in doc.parameters if p.name != q])
    assert doc.set_parameters([p for p in doc.parameters if p.name != "other"]) == []
    fid = doc.timeline.features[-1].feature_id
    doc.edit_feature_dimension(fid, "length", "40")
    doc.edit_feature_dimension(fid, "height", "20")
    assert "Variants" in doc.set_parameters([])[0] and len(doc.parameters) == 2


def test_names():
    assert vm.next_name([]) == "S" and vm.next_name(["s", "M"]) == "L"
    assert vm.next_name(["S", "M", "L", "XL", "XXL"]) == "Variant 6"
    assert vm.variant_file("My: box", "a/b", "stl") == "My- box - a-b.stl"


@pytest.mark.parametrize("kind", ["stl", "3mf", "step"])
def test_export_writes_each_size_and_leaves_the_document_alone(doc, tmp_path, kind):
    before, variables, undo = doc.snapshot(), exprlib.get_variables(), len(doc.undo_stack)
    written, problems = vm.export_variants(doc, ["S", "L"], tmp_path, "Box", kind)
    assert [p.name for p in written] == [f"Box - S.{kind}", f"Box - L.{kind}"] and problems == []
    assert all(p.stat().st_size > 100 for p in written)
    if kind == "stl":
        assert [round(float(trimesh.load(p).extents[0]), 3) for p in written] == [30, 60]
    assert doc.snapshot() == before and exprlib.get_variables() == variables and len(doc.undo_stack) == undo


def test_only_visible_bodies_are_exported(doc, tmp_path):
    doc.add_box(5, 5, 5, translation=[200, 0, 0])
    list(doc.bodies.values())[-1].visible = False
    (path,), _ = vm.export_variants(doc, ["S"], tmp_path, "Box", "stl")
    assert round(float(trimesh.load(path).extents[0]), 3) == 30


@pytest.mark.parametrize("width", ["0", "-5"])
def test_a_variant_that_cannot_be_built_is_named_and_not_written(doc, tmp_path, width):
    doc.add_fillet([next(e for e in list(doc.bodies.values())[0].edges if e.kind == "line").ref()], 3.0)
    doc.set_variants([Variant("M", {"width": "40"}), Variant("tiny", {"width": width})])
    written, problems = vm.export_variants(doc, ["tiny", "M"], tmp_path, "Box", "stl")
    assert [p.name for p in written] == ["Box - M.stl"] and problems[0].startswith("tiny:")
    assert not (tmp_path / "Box - tiny.stl").exists()


def test_a_step_that_fails_only_in_the_variant_stops_it(doc, tmp_path, monkeypatch):
    fails = type(doc.timeline.features[-1])
    build = fails.build_solid

    def choosy(self):
        if self.length > 50:
            raise ValueError("too long")
        return build(self)
    monkeypatch.setattr(fails, "build_solid", choosy)
    written, problems = vm.export_variants(doc, ["S", "L"], tmp_path, "Box", "stl")
    assert [p.name for p in written] == ["Box - S.stl"] and "too long" in problems[0]


def test_the_table_adds_removes_and_chooses_columns(window):
    doc = window.doc
    doc.set_parameters([Parameter("width", "40"), Parameter("half", "width/2"), Parameter("other", "7")])
    dlg = VariantsDialog(doc, window)
    assert dlg.columns == ["width", "other"] and not dlg.btn_export.isEnabled()     # half follows width
    for _ in range(3):
        dlg.add_row()
    dlg.table.item(0, 1).setText("30")
    dlg.set_column("other", False)
    assert dlg.collect() == [Variant("S", {"width": "30"}), Variant("M", {"width": "40"}), Variant("L", {"width": "40"})]
    dlg.table.item(2, 1).setText("wrong name")
    assert not dlg.btn_ok.isEnabled() and dlg.lbl_problem.text()
    dlg.table.selectRow(2)
    dlg.remove_selected()
    dlg.set_column("other", True)
    dlg.cmb_show.setCurrentIndex(dlg.cmb_show.findData("S"))
    dlg.btn_ok.click()
    assert [v.name for v in doc.variants] == ["S", "M"] and doc.active_variant() == "S"
    assert doc.variants[0].values == {"width": "30", "other": "7"}


def test_without_parameters_the_table_says_what_to_do(window):
    dlg = VariantsDialog(window.doc, window)
    assert "Change Parameters" in dlg.lbl_problem.text() and not dlg.btn_add.isEnabled()


def test_export_from_the_table_asks_before_replacing(window, monkeypatch, tmp_path):
    doc = give_sizes(window.doc)
    asked = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No)
    (tmp_path / "Box - S.stl").write_text("mine")
    dlg = VariantsDialog(doc, window, "Box")
    dlg.cmb_kind.setCurrentIndex(dlg.cmb_kind.findData("stl"))
    dlg.export()
    assert "Box - S.stl" in asked[0] and (tmp_path / "Box - S.stl").read_text() == "mine"
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    dlg.export()
    assert sorted(p.name for p in tmp_path.glob("Box*")) == ["Box - L.stl", "Box - M.stl", "Box - S.stl"]


def test_the_panel_switches_and_tells_when_the_values_were_changed(window):
    doc = give_sizes(window.doc)

    def box():
        # earlier cards live until the event loop runs: the newest is last
        return window.inspector.info_container.findChildren(QComboBox)[-1]
    assert box().currentText() == "M"
    window.inspector.variant_chosen.emit("L")
    assert size(doc) == [60, 20, 30] and box().currentText() == "L"
    doc.set_parameters([Parameter("width", "41"), Parameter("half", "width/2"), Parameter("other", "7")])
    assert box().currentText() == "Changed"
