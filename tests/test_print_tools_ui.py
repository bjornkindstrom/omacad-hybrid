"""Print Check panel, Open in Slicer, sketch as DXF and X-Ray in the window."""
import zipfile

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from omacad import slicers
from omacad.ui import print_tools
from omacad.ui.main_window import MainWindow
from omacad.ui.settings import get_settings


@pytest.fixture
def win(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    from omacad import hybrid_paths
    monkeypatch.setattr(hybrid_paths, "DATA_DIR", tmp_path / "data")
    w = MainWindow()
    yield w
    w.close()


def panel(win):
    return win.inspector.current_tool_dlg


def test_panel_lists_marks_and_cleans_up(win):
    win.doc.add_box(20, 20, 10)
    win.doc.add_box(20, 20, 10, translation=[15, 0, 0])
    before = win.doc.snapshot()
    win.resize(1400, 900)
    win.show()
    win.ribbon._emit_command("print_check")
    dlg = panel(win)
    assert [i.kind for i in dlg.issues] == ["overlap"] and dlg.list.count() == 2
    assert win.viewport.preview_mesh is not None
    QApplication.processEvents()
    for button in (dlg.btn_check, dlg.btn_slicer, dlg.btn_close):
        assert button.width() >= button.minimumSizeHint().width(), button.text()
    dlg.spn_z.setValue(5)
    dlg.btn_check.click()
    assert sorted(i.kind for i in dlg.issues) == ["overlap", "size", "size"]
    dlg.list.setCurrentRow(1)                       # a finding without faces to colour
    assert win.viewport.preview_mesh is None
    dlg.list.setCurrentRow(0)
    assert win.viewport.preview_mesh is not None
    dlg.btn_close.click()
    assert win.viewport.preview_mesh is None and panel(win) is None
    assert get_settings().get("print_check")["bed"][2] == 5     # remembered for next time
    assert win.doc.snapshot() == before


def test_only_the_selected_body_is_checked_and_helpers_never(win):
    win.doc.add_box(20, 20, 10)
    win.doc.add_box(20, 20, 10, translation=[15, 0, 0])
    ids = list(win.doc.bodies)
    assert len(ids) == 2
    win.doc.set_body_construction(ids[1], True)
    assert [x.body_id for x in print_tools.bodies_to_print(win.doc)] == [ids[0]]
    win.doc.set_body_construction(ids[1], False)
    win.doc.select_body(ids[1])
    assert [x.body_id for x in print_tools.bodies_to_print(win.doc)] == [ids[1]]


def test_open_in_slicer_writes_a_3mf_and_starts_the_chosen_one(win, monkeypatch):
    win.doc.add_box(20, 20, 10)
    started = []
    monkeypatch.setattr(slicers, "find_slicers", lambda: {"Bambu Studio": ["bambu"], "OrcaSlicer": ["orca"]})
    monkeypatch.setattr(slicers, "open_file", lambda command, path: started.append((command, path)))
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a: ("OrcaSlicer", True)))
    win.ribbon._emit_command("open_slicer")
    (command, path), = started
    assert command == ["orca"] and get_settings().get("slicer") == "OrcaSlicer"
    assert "3D/3dmodel.model" in zipfile.ZipFile(path).namelist()


def coloured_pair(win):
    """A body with an attached part, both coloured. Returns the main body's id."""
    main, part = win.doc.add_box(20, 20, 2), win.doc.add_box(5, 5, 2)
    win.doc.print_parts[part.body_id] = main.body_id
    win.doc.body_colors.update({main.body_id: [1, 1, 1, 1], part.body_id: [0.83, 0.66, 0.22, 1]})
    return main.body_id


def kind_of(path):
    """(has colours, has Bambu's list of filament numbers)"""
    with zipfile.ZipFile(path) as zf:
        return b"displaycolor" in zf.read("3D/3dmodel.model"), "Metadata/model_settings.config" in zf.namelist()


@pytest.mark.parametrize("slicer, kind", [("Bambu Studio", (True, False)), ("PrusaSlicer", (True, False)),
                                          ("OrcaSlicer", (False, True))])
def test_each_slicer_gets_the_colours_in_the_way_it_reads_them(win, monkeypatch, slicer, kind):
    coloured_pair(win)
    started = []
    monkeypatch.setattr(slicers, "find_slicers", lambda: {slicer: ["it"]})
    monkeypatch.setattr(slicers, "open_file", lambda command, path: started.append(path))
    win.ribbon._emit_command("open_slicer")
    assert kind_of(started[0]) == kind


@pytest.mark.parametrize("chosen, kind", [(0, (True, False)), (1, (False, True))])
def test_the_file_type_in_the_save_dialog_decides_colours_or_filament_numbers(win, tmp_path, monkeypatch, chosen, kind):
    main = coloured_pair(win)
    path = tmp_path / "pair.3mf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda _w, _title, _name, filters: (str(path), filters.split(";;")[chosen])))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a: None))
    win.on_export_all_3mf()
    assert kind_of(path) == kind
    path.unlink()
    win.export_bodies_3mf([main])
    assert kind_of(path) == kind


def test_a_sketch_is_saved_as_dxf(win, tmp_path, monkeypatch):
    sketch = win.doc.start_sketch()
    sketch.add_circle((0, 0), 12)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a: (str(tmp_path / "ring"), "")))
    win.browser.export_sketch_dxf.emit(sketch.sketch_id)
    assert "CIRCLE" in (tmp_path / "ring.dxf").read_text()


def test_xray_draws_surfaces_and_edges(win):
    win.set_display_style("xray")
    assert not win.viewport.wireframe_only and win.viewport.show_edges and win._style_actions["xray"].isChecked()
