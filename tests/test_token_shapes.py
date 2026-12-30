"""A token's own shape is given a name and saved, and used again for another token."""
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from omacad.model.document import Document
from omacad.model.game_insert.recipes import Shapes
from omacad.ui.insert_planner import InsertPlanner, outline_dialog
from omacad.ui.insert_planner.outline_dialog import OutlineDialog

BOOT = [[-0.5, -0.6], [0.5, -0.6], [0.5, -0.2], [0.0, -0.1], [0.0, 0.6], [-0.5, 0.6]]
KITE = [[0.0, -0.7], [0.5, 0.2], [0.0, 0.7], [-0.5, 0.2]]


@pytest.fixture
def shapes(tmp_path):
    QApplication.instance() or QApplication([])
    return Shapes(tmp_path / "shapes")


def window(shapes, outline=BOOT, width=30.0, play=0.7, **values):
    return OutlineDialog(outline, width, play, shapes=shapes, **values)


def near(a, b):
    return len(a) == len(b) and all(p == pytest.approx(q, abs=2e-3) for p, q in zip(sorted(map(tuple, a)), sorted(map(tuple, b))))


def test_a_shape_is_named_saved_and_opened_for_another_token(shapes):
    dlg = window(shapes)
    assert dlg.saved.isHidden() and not dlg.btn_save.isEnabled()        # no name yet
    dlg.txt_shape.setText("Boot")
    dlg.btn_save.click()
    assert shapes.names() == ["Boot"] and dlg.btn_save.text() == "Replace" and "Saved" in dlg.lbl.text()
    kept = dlg.outline(), dlg.handles()
    other = window(shapes, KITE, 50.0, 0.3)
    mine = other.outline()
    assert not other.saved.isHidden() and other.cmb_shapes.currentText() == "Boot"
    other.quarter = 1
    other.btn_open.click()
    assert near(other.outline(), kept[0]) and other.handles()["corners"] == kept[1]["corners"]
    assert (other.width_mm(), other.play(), other.txt_shape.text()) == (30.0, 0.7, "Boot")
    other.btn_undo.click()
    assert other.quarter == 1 and (other.width_mm(), other.play()) == (50.0, 0.3)
    other.quarter = 0
    other.refresh()
    assert near(other.outline(), mine)
    for d in (dlg, other):
        d.deleteLater()


def test_symmetry_is_kept(shapes):
    dlg = window(shapes, KITE, handles={"points": KITE, "corners": [True, None, True, None], "mirror": "x"})
    dlg.txt_shape.setText("Kite")
    dlg.save_shape()
    other = window(shapes, None)
    other.open_shape()
    assert other.canvas.mirror.mode == "x" and near(other.outline(), dlg.outline())
    for d in (dlg, other):
        d.deleteLater()


def test_enter_in_the_name_saves_and_does_not_close(shapes):
    dlg = window(shapes)
    dlg.show()
    dlg.activateWindow()
    dlg.txt_shape.setFocus()
    QApplication.processEvents()
    QTest.keyClicks(dlg.txt_shape, "Boot")
    QTest.keyClick(dlg.txt_shape, Qt.Key.Key_Return)
    assert shapes.names() == ["Boot"] and dlg.isVisible()
    for w in (dlg.txt_shape, dlg.btn_save, dlg.cmb_shapes, dlg.btn_open, dlg.btn_remove):
        assert w.isVisible() and w.width() >= w.minimumSizeHint().width(), w
    dlg.deleteLater()


def test_removing_asks_first(shapes, monkeypatch):
    dlg = window(shapes)
    dlg.txt_shape.setText("Boot")
    dlg.save_shape()
    for answer, left in ((QMessageBox.StandardButton.No, ["Boot"]), (QMessageBox.StandardButton.Yes, [])):
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, answer=answer, **k: answer))
        dlg.btn_remove.click()
        assert shapes.names() == left
    assert dlg.saved.isHidden() and dlg.outline()                       # the token keeps it
    dlg.deleteLater()


@pytest.mark.parametrize("odd", ({}, {"outline": [], "w": 30, "play": 0.5}, {"outline": BOOT, "w": 0, "play": 0.0},
                                 {"outline": BOOT, "w": 30, "play": 0.5, "handles": {"points": BOOT, "corners": [True]}}))
def test_a_damaged_file_changes_nothing(shapes, monkeypatch, odd):
    said = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: said.append(a[2])))
    shapes.save("Odd", odd)
    dlg = window(shapes)
    before = dlg.outline()
    dlg.open_shape()
    assert len(said) == 1 and dlg.outline() == before and not dlg.canvas.past
    dlg.deleteLater()


def test_from_the_guide(shapes, tmp_path, monkeypatch):
    planner = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    planner.shapes.save("Boot", {"outline": BOOT, "handles": None, "w": 33.0, "play": 0.4})
    planner.start_page.btn_single.click()
    page = planner.page
    page.add("stack")

    def opened(dlg):
        dlg.open_shape()
        return True
    monkeypatch.setattr(outline_dialog.OutlineDialog, "exec", opened)
    assert page.edit_outline()
    cell = page.cell
    assert (cell["shape"], cell["w"], cell["play"]) == ("own", 33.0, 0.4) and near(cell["outline"], BOOT)
    json.dumps(planner.plan)
    planner.timer.stop()
    planner.deleteLater()
