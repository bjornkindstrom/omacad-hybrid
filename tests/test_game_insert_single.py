"""One tray by itself, without measuring a game's box; texts that can be read; and what is said about the air Omacad adds."""
import json

import pytest
from PySide6.QtGui import QFont, QFontMetricsF
from PySide6.QtWidgets import QApplication, QLabel

from omacad.model.document import Document
from omacad.model.game_insert import pack, rescue, solids
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner, fit_text, guide


@pytest.fixture
def planner(tmp_path):
    QApplication.instance() or QApplication([])
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    yield w
    w.timer.stop()
    w.deleteLater()


def alone(*cells, high=60.5):
    plan = P.single_plan()
    plan["box"][2] = high
    P.new_tray(plan, "Tray", list(cells))
    return plan


def test_a_tray_by_itself_is_as_small_as_it_can_be():
    plan = alone(P.new_cell("cards", count=50, w=63.0, h=88.0, sleeve="None"))
    assert pack.arrange(plan) is None
    assert len(plan["trays"]) == len(plan["places"]) == 1            # no frames around it
    place = plan["places"][0]
    a, b, _t = P.content_size(plan["trays"][0]["cells"][0])
    around = P._around(plan) + P.CARD_PLAY                          # the walls, and the air that is added to the exact size
    assert sorted((place["w"], place["d"])) == pytest.approx(sorted((a + around, b + around)), abs=0.11)
    assert P.checks(plan) == [] and len(solids.build(plan)) == 1


def test_a_low_limit_gives_more_piles_and_too_low_is_said():
    cards = lambda: P.new_cell("cards", count=100, w=63.0, h=88.0, sleeve="None")
    free, low = alone(cards()), alone(cards(), high=20.5)
    assert pack.arrange(free) is None and pack.arrange(low) is None
    assert low["places"][0]["h"] <= 20.0 < free["places"][0]["h"]
    standing = {**cards(), "standing": True}
    plan = alone(standing, high=40.5)
    said = pack.arrange(plan)
    assert "too much" in said and "box" not in said
    ways = rescue.ways(plan)
    assert ways and all("bag" not in w.text and "whole" not in w.text and w.plan["single"] for w in ways)
    assert "box" not in rescue.no_way(plan)


def test_a_quick_tray_is_made_in_three_steps(planner, tmp_path):
    planner.plan["box"][0] = 222.0
    planner.refresh()
    planner.tools_page.btn_single.click()
    page = planner.page
    assert page is planner.single_page and [planner.pages[i] for i in planner.steps()] == [planner.tools_page, page, planner.finish]
    assert planner.below.isHidden() and planner.cmb_size.isHidden() and planner.btn_next.text() == "Next →"
    page.add("cards")
    page.fields["cards"]["name"].setText("Dragons")
    page._store()
    for kind in ("stack", "loose", "pieces"):
        page.add(kind)
    planner.refresh()
    assert len(planner.plan["trays"]) == 1 and [c["kind"] for c in planner.plan["trays"][0]["cells"]] == ["cards", "stack", "loose", "pieces"]
    assert planner.lbl_status.text().startswith("✅ Ready to print") and not planner.found
    assert page.tray_box.isHidden() and page.chk_each.isHidden() and page.make_box.isHidden()
    planner.show_advanced(True)
    assert page.tray_box.isHidden() and page.make_box.isHidden() and planner.chk_boards.isHidden() and planner.designer in [planner.pages[i] for i in planner.steps()]
    planner.show_advanced(False)
    planner.next()
    assert planner.page is planner.finish and planner.finish.btn_export.isEnabled()
    assert len(planner.export_to(tmp_path)) >= 1
    kept = json.dumps(planner.plan)
    planner.go(0)
    planner.tools_page.btn_game.click()                             # the game is as it was left, and so is the tray
    assert not planner.single and planner.plan["box"][0] == 222.0 and isinstance(planner.page, guide.BoxPage)
    assert not planner.below.isHidden()
    planner.go(0)
    planner.tools_page.btn_single.click()
    assert json.dumps(planner.plan) == kept
    planner.put_in_model("box")
    assert planner.doc.game_insert_plan(planner.group_id)["single"]
    edit = InsertPlanner(planner.doc, None, planner.group_id)
    assert edit.single and edit.page is edit.finish
    edit.go(0)
    assert edit.tools_page.choice.isHidden()                        # it does not turn into a game
    edit.deleteLater()
    again = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    assert not again.single and again.plan["box"][0] == 222.0
    again.choose_single(True)
    assert again.single and not again.plan["trays"]                 # the last one is in the model
    again.deleteLater()


def test_the_height_that_is_typed_is_the_height_outside(planner):
    planner.choose_single(True)
    page = planner.page
    page.add("cards")
    page.fields["cards"]["count"].setValue(100)
    assert page.most[2].value() == 60.0 and page.most[0].isHidden()
    page.most[2].setValue(25.0)
    planner.refresh()
    assert planner.plan["box"][2] == 25.5 and planner.problem is None and max(a.place["h"] for a in planner.placed) <= 25.0


def test_every_page_with_sizes_says_that_the_air_is_added(planner):
    for page in planner.pages:
        text = " ".join(label.text() for label in page.findChildren(QLabel))
        if isinstance(page, (guide.BoxPage, guide.BoardsPage, guide.ContentsPage)):
            assert "Type the exact size" in text and "Omacad" in page.air
    assert "0.5 mm" in guide.CardsPage.air and "15 %" in guide.TokensPage.air       # what the plan really adds
    assert "Type exactly what you measure" in " ".join(label.text() for label in planner.tools_page.findChildren(QLabel))


@pytest.mark.parametrize("size", [(200, 60), (60, 200), (70, 34), (30, 90), (24, 60), (60, 20), (45, 45)])
def test_names_on_trays_never_stick_out(size):
    QApplication.instance() or QApplication([])
    font = QFont()
    font.setPixelSize(14)
    for name in ("Coins", "Expedition cards", "Averyveryverylongname"):
        lines, used, turned = fit_text.layout(font, size, name, "104 × 85 × 19")
        fm = QFontMetricsF(used)
        wide, high = (size[1], size[0]) if turned else size
        assert lines and max(fm.horizontalAdvance(t) for t in lines) <= wide and fm.height() * len(lines) <= high
        assert used.pixelSize() >= fit_text.SMALLEST
    assert fit_text.layout(font, (200, 60), "Coins", "70 × 85 × 28")[0] == ["Coins", "70 × 85 × 28"]
    assert fit_text.layout(font, (6, 6), "Coins")[0] == []
