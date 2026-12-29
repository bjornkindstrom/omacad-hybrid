"""The game insert guide: what is typed ends up in the box beside it, trays can be moved by hand, and nothing is lost."""
import json

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner, guide
from omacad.ui.insert_planner.pictures import PICTURES, TOOLS, Picture


@pytest.fixture
def planner(tmp_path):
    QApplication.instance() or QApplication([])
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    yield w
    w.timer.stop()
    w.deleteLater()


def page_of(planner, kind):
    index = next(i for i, p in enumerate(planner.pages) if isinstance(p, kind))
    planner.go(index)
    return planner.pages[index]


def test_measured_things_become_trays(planner):
    page = page_of(planner, guide.BoxPage)
    for spin, v in zip(page.spn, (250, 180, 60)):
        spin.setValue(v)
    assert planner.plan["box"] == [250, 180, 60]
    cards = page_of(planner, guide.CardsPage)
    cards.add("cards")
    f = cards.fields["cards"]
    f["count"].setValue(40)
    f["size"].setCurrentIndex(0)
    cards._size_chosen()
    f["sleeve"].setCurrentText("Premium")
    tokens = page_of(planner, guide.TokensPage)
    tokens.add("loose")
    f = tokens.fields["loose"]
    f["unit"].setCurrentText("ml")
    tokens._unit_chosen()
    f["dl"].setValue(75)
    planner.refresh()
    cells = [c for t in planner.plan["trays"] for c in t["cells"]]
    assert (cells[0]["w"], cells[0]["h"], cells[0]["count"], cells[0]["sleeve"]) == (44.0, 68.0, 40, "Premium")
    assert cells[1]["dl"] == pytest.approx(0.75)
    assert planner.placed and not planner.found
    assert len(planner.view.doc.bodies) > len(planner.parts)        # the box, the trays and their contents
    assert "Everything fits" in planner.lbl_status.text()


def test_picture_follows_the_field(planner):
    planner.replace_plan(P.el_dorado())
    page = page_of(planner, guide.CardsPage)
    spin = page.fields["cards"]["pile50"]
    QApplication.sendEvent(spin, QFocusEvent(QEvent.Type.FocusIn))
    assert (page.picture.name, page.picture.active) == ("cards", "pile50")
    assert page.picture.values["count"] == 8


def test_every_picture_draws(planner):
    for name in PICTURES:
        pic = Picture(name)
        pic.resize(380, 210)
        blank = pic.grab().toImage()
        assert len({blank.pixel(x, y) for x in range(0, 380, 7) for y in range(0, 210, 7)}) > 3, name
    for name in TOOLS:
        assert not Picture(name, tool=True).grab().isNull()
    assert {t[0] for t in guide.TOOLS} == set(TOOLS)


def test_contents_can_share_a_tray_and_part_again(planner):
    planner.replace_plan(P.el_dorado())
    page = page_of(planner, guide.TokensPage)
    page.lst.setCurrentRow(1)                                       # the blockades, in one tray with the caves
    assert page.entry[1]["name"] == "Blockades"
    sizes = lambda: [len(t["cells"]) for t in planner.plan["trays"] if not t["spacer"]]
    page.cmb_tray.setCurrentIndex(0)
    page.move_to_tray()
    planner.refresh()
    assert sizes() == [2, 1, 1, 1] and page.entry[1]["name"] == "Blockades"
    page.cmb_tray.setCurrentIndex(page.cmb_tray.findData("t2"))     # with the market
    page.move_to_tray()
    planner.refresh()
    assert sizes() == [2, 2, 1] and page.entry[1]["name"] == "Blockades"


def test_dragging_moves_a_tray_and_stops_the_automatic(planner):
    planner.replace_plan(P.el_dorado())
    m = planner.map
    m.resize(500, 500)
    a = next(a for a in planner.placed if a.label == "Market")
    before = dict(a.place)
    start = m.rect(a).center().toPoint()
    QTest.mousePress(m, Qt.MouseButton.LeftButton, pos=start)
    m.drag_to("", before, 0.0, 40.0, 0.0)
    QTest.mouseRelease(m, Qt.MouseButton.LeftButton, pos=start + QPoint(0, -20))
    assert planner.plan["places"][a.index]["y"] == pytest.approx(before["y"] + 40)
    assert not planner.auto and not planner.chk_auto.isChecked()
    assert any("overlap" in c.text for c in planner.found)
    planner.undo()
    assert planner.plan["places"][a.index]["y"] == before["y"]
    assert planner.auto and not planner.found
    planner.redo()
    assert planner.plan["places"][a.index]["y"] == pytest.approx(before["y"] + 40)


def test_edges_snap_with_the_gap(planner):
    planner.replace_plan(P.el_dorado())
    m = planner.map
    a = next(a for a in planner.placed if a.label == "Market")
    m.set_current(a.index)
    before = dict(a.place)
    m.drag_to("", before, 2.0, 1.5, 5.0)
    assert (a.place["x"], a.place["y"]) == (before["x"], before["y"])


def test_what_was_typed_is_there_next_time(planner, tmp_path):
    planner.replace_plan(P.el_dorado())
    page_of(planner, guide.BoardsPage).spn_top.setValue(20)
    planner.reject()                                                # closed at once, before the pause is over
    again = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    assert again.plan["top"] == 20 and again.plan["name"] == "The Quest for El Dorado"
    (tmp_path / "draft.json").write_text('{"trays": 7')
    assert InsertPlanner(Document(), draft=tmp_path / "draft.json").plan == {**P.default_plan(), "auto": True}


def test_into_the_model_and_changed_there(planner):
    planner.replace_plan(P.el_dorado())
    planner.put_in_model("box")
    doc = planner.doc
    gid, count = planner.group_id, len(doc.bodies)
    edit = InsertPlanner(doc, None, gid)
    assert edit.draft is None and json.dumps(edit.plan) == json.dumps(doc.game_insert_plan(gid))
    edit.plan["trays"][0]["lid"] = False
    edit.put_in_model("box")
    assert len(doc.object_groups) == 1 and len(doc.bodies) == count - 4


def test_export_names_work_on_windows(planner, tmp_path):
    planner.replace_plan(P.el_dorado())
    planner.plan["name"] = 'Catan: 5/6 players?'
    files = planner.export_to(tmp_path)
    assert files and all(p.name.startswith("Catan 5 6 players plate") for p in tmp_path.glob("*.3mf"))


def test_no_text_is_cut_off(planner):
    planner.replace_plan(P.el_dorado())
    planner.show()
    from PySide6.QtWidgets import QCheckBox, QComboBox, QPushButton
    for i, page in enumerate(planner.pages):
        planner.go(i)
        QApplication.processEvents()
        for w in page.findChildren(QPushButton) + page.findChildren(QCheckBox) + page.findChildren(QComboBox):
            if w.isVisible():
                assert w.width() + 1 >= min(w.minimumSizeHint().width(), 400), (page.title, w)
        assert page.width() <= planner.stack.currentWidget().viewport().width() + 1, page.title
