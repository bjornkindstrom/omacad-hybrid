"""One tray at a time, and going on with an insert that is there already."""
import json

import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner


def window(tmp_path, doc=None, gid=None):
    return InsertPlanner(doc or Document(), None, gid, draft=tmp_path / "draft.json")


@pytest.fixture
def planner(tmp_path):
    QApplication.instance() or QApplication([])
    w = window(tmp_path)
    yield w
    w.timer.stop()
    w.deleteLater()


def kinds(planner):
    return [k[:2] for k in planner.kept()]


def test_trays_are_made_one_at_a_time(planner):
    planner.start_page.btn_game.click()
    assert planner.page is planner.box_page
    planner.next()
    page = planner.page
    assert page is planner.trays_page and not page.overview.isHidden() and page.editor.isHidden() and page.btn_edit.isHidden()
    page.btn_new.click()
    assert page.overview.isHidden() and not page.editor.isHidden() and planner.btn_next.text() == "✓ Done" and not page.lbl_skip.isHidden()
    page.add("cards")
    page.add("stack")                                               # in the same tray
    assert [len(t["cells"]) for t in page.trays()] == [2] and not page.name_row.isHidden()
    page.txt_tray.setText("Market")
    page._store()
    page.btn_next_tray.click()
    assert page.open_id == "" and page.lst.count() == 0
    page.add("loose")
    planner.refresh()
    assert [t["name"] for t in page.trays()] == ["Market", "Tokens 2"]
    planner.next()                                                  # Done
    assert planner.page is page and not page.overview.isHidden() and page.lst_trays.count() == 2 and page.lst_trays.currentRow() == 1
    assert "50 × Cards" in page.lst_trays.item(0).text() and planner.btn_next.text() == "Next →"
    planner.clicked(next(a.index for a in planner.placed if a.tray["name"] == "Market"))
    assert page.chosen()["name"] == "Market"
    page.btn_edit.click()
    assert page.tray()["name"] == "Market" and page.lst.count() == 2
    planner.back()
    page.btn_drop.click()
    planner.refresh()
    assert [t["name"] for t in page.trays()] == ["Tokens 2"]
    planner.undo()
    assert [t["name"] for t in page.trays()] == ["Market", "Tokens 2"]


def test_a_new_tray_that_stays_empty_is_no_tray(planner):
    planner.go(planner.pages.index(planner.trays_page))
    page = planner.page
    page.btn_new.click()
    planner.next()
    assert not planner.plan["trays"] and page.open_id is None
    page.btn_new.click()
    page.add("pieces")
    page.remove()                                                   # the last thing in it: the page stays open, to add something else
    assert not planner.plan["trays"] and page.open_id == "" and not page.editor.isHidden()
    page.add("cards")
    planner.undo()
    planner.undo()
    assert page.open_id is None and not page.overview.isHidden()    # the tray is not there any more


def test_contents_move_to_another_tray_and_the_page_follows(planner):
    planner.replace_plan(P.el_dorado())
    planner.go(planner.pages.index(planner.trays_page))
    page = planner.page
    page.open("t3")
    page.cmb_tray.setCurrentIndex(page.cmb_tray.findData("t2"))
    page.move_to_tray()
    assert page.open_id == "t2" and page.entry[1]["name"] == "Cave tokens"


def test_an_insert_in_the_model_is_changed_from_the_first_page(planner, tmp_path):
    planner.start("example")
    planner.put_in_model("box")
    doc, gid = planner.doc, planner.group_id
    again = window(tmp_path, doc)                                   # opened from the ribbon, not from the tree
    assert kinds(again)[0] == ("model", gid) and ("draft", "game") not in kinds(again)      # the draft is the same insert
    assert again.start_page.chosen()[:2] == ("model", gid)
    again.next()
    assert again.group_id == gid and again.page is again.trays_page
    page = again.page
    page.open("t2")
    page.fields["cards"]["count"].setValue(70)
    before = len(doc.bodies)
    again.put_in_model("box")
    assert doc.game_insert_plan(gid)["trays"][1]["cells"][0]["count"] == 70 and len(doc.bodies) == before
    assert len([g for g in doc.object_groups if doc.is_game_insert_group(g["id"])]) == 1      # changed, not one more
    again.deleteLater()


def test_what_was_being_made_is_never_lost(planner, tmp_path):
    planner.start("game")
    planner.plan["box"][0] = 222.0
    planner.plan["name"] = "Azul"
    planner.refresh()
    planner.start("example")                                        # it takes the draft's place
    assert planner.games.names() == ["Azul"] and "Azul" in planner.lbl_status.text()
    assert not planner._undo
    planner.go_on(("saved game", "Azul"))
    assert planner.plan["box"][0] == 222.0 and set(planner.games.names()) == {"Azul", "The Quest for El Dorado"}
    planner.start("game")
    assert len(planner.games.names()) == 2                          # it was saved already
    planner.go_on(("saved game", "Azul"))
    planner.plan["box"][0] = 230.0
    planner.refresh()
    planner.start("tray")                                           # a tray has a draft of its own
    assert len(planner.games.names()) == 2
    planner.go_on(("draft", "game"))
    assert planner.plan["box"][0] == 230.0
    planner.start("game")
    assert "Azul 2" in planner.games.names() and planner.games.load("Azul")["box"][0] == 222.0
    planner.start("game")
    assert len(planner.games.names()) == 3                          # an empty one is nothing to keep


def test_changes_to_an_insert_in_the_model_are_saved_when_another_is_opened(planner, tmp_path):
    planner.start("example")
    planner.put_in_model("box")
    edit = window(tmp_path, planner.doc, planner.group_id)
    assert edit.page is edit.trays_page
    edit.plan["trays"][1]["cells"][0]["count"] = 60
    edit.refresh()
    edit.start("tray")
    assert edit.group_id is None and edit.games.names() == ["The Quest for El Dorado"]
    assert edit.games.load("The Quest for El Dorado")["trays"][1]["cells"][0]["count"] == 60
    assert planner.doc.game_insert_plan(planner.group_id)["trays"][1]["cells"][0]["count"] == 54
    edit.deleteLater()


def test_a_whole_game_is_saved_by_name(planner):
    planner.start("example")
    planner.go(planner.pages.index(planner.finish))
    planner.finish.txt_recipe.setText("Dorado")
    planner.finish.btn_save.click()
    assert planner.games.names() == ["Dorado"] and not planner.recipes.names() and planner.finish.btn_save.text() == "Replace"
    assert json.loads(json.dumps(planner.games.load("Dorado")["trays"])) == planner.plan["trays"]


def test_changing_a_tray_in_the_model_leaves_the_draft_of_another(planner, tmp_path):
    planner.start("tray")
    planner.page.add("cards")
    planner.put_in_model("box")
    other = window(tmp_path)
    other.start("tray")
    other.page.add("stack")
    other.refresh()
    edit = window(tmp_path, planner.doc, planner.group_id)
    edit.put_in_model("box")
    assert ("draft", "tray") in kinds(other) and other._drafted(True)["trays"][0]["cells"][0]["kind"] == "stack"
    for w in (other, edit):
        w.deleteLater()
