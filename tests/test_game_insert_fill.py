"""The room that is left in the box is filled with empty trays."""
import copy
import random

import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.game_insert import fill, pack, solids
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner


def random_plan(seed):
    rng = random.Random(seed)
    plan = P.default_plan()
    plan.update(box=[rng.choice((200.0, 268.0, 290.0)), rng.choice((180.0, 268.0, 290.0)), rng.choice((50.0, 70.0))], top=rng.choice((0.0, 12.0)),
                compact=rng.random() < 0.6, lids=rng.choice(("slide", "press")))
    for i in range(rng.randint(1, 4)):
        kind = rng.choice(("cards", "stack", "loose", "pieces"))
        P.new_tray(plan, f"T{i}", [P.new_cell(kind, name=f"T{i}")], per_player=rng.random() < 0.2)
    return plan


@pytest.mark.parametrize("seed", range(24))
def test_it_is_filled_without_anything_going_wrong(seed):
    plain = random_plan(seed)
    full = copy.deepcopy(plain)
    full["fill"] = []
    assert pack.arrange(plain) is None and pack.arrange(full) is None
    extra = [a for a in P.settle(full) if "fill" in a.tray]
    assert [a.tray["fill"] for a in extra] == list(range(len(extra))) and len(full["fill"]) >= len(extra)
    count = lambda plan, level: sum(c.level == level for c in P.checks(plan))
    assert count(full, "error") == 0 and count(full, "warning") <= count(plain, "warning")
    where = lambda plan: [(p["tray"], p["copy"], p["x"], p["y"], p["w"], p["d"], p["h"]) for p in plan["places"] if not trays(plan)[p["tray"]]["spacer"] and "fill" not in trays(plan)[p["tray"]]]
    trays = lambda plan: {t["id"]: t for t in plan["trays"]}
    assert where(full) == where(plain)                              # the others stand where they stood
    for a in extra:
        assert min(a.place["w"], a.place["d"]) >= fill.LEAST - 0.02 and a.top <= P.usable(full)[2] and P.fits_bed(full, a.place["w"], a.place["d"])
    if full["compact"]:
        assert extra
    left = [r for r in fill._rects(full, P.settle(full), 0.0, fill.LEAST) if P.usable(full)[2] > 20]
    assert not left                                                 # no room on the floor for one more
    built = solids.build(full)
    assert all(p.solid.volume() > 0 and len(p.solid.decompose()) == 1 for p in built)


def test_choices_stay_when_the_others_change_or_do_not_fit():
    plan = P.el_dorado()
    plan["fill"] = [{"name": "Coins", "lid": True, "parts": 3}]
    assert pack.arrange(plan) is None
    first = next(t for t in plan["trays"] if t.get("fill") == 0)
    assert (first["name"], first["lid"], len(first["cells"])) == ("Coins", True, 3)
    plan["top"] = 60.0                                              # nothing fits
    assert pack.arrange(plan) and not any("fill" in t for t in plan["trays"]) and plan["fill"][0]["name"] == "Coins"
    plan["top"] = 28.0
    assert pack.arrange(plan) is None and any(t["name"] == "Coins" and t["lid"] for t in plan["trays"])
    plan["fill"] = None
    assert pack.arrange(plan) is None and not any("fill" in t for t in plan["trays"]) and any(t["spacer"] for t in plan["trays"])


@pytest.fixture
def planner(tmp_path):
    QApplication.instance() or QApplication([])
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    w.replace_plan(P.el_dorado())
    w.go(w.pages.index(w.trays_page))
    yield w
    w.timer.stop()
    w.deleteLater()


def test_the_button_fills_and_the_trays_can_be_chosen(planner):
    page = planner.trays_page
    page.btn_fill.click()
    extra = [t for t in page.trays() if "fill" in t]
    assert len(extra) >= 3 and "empty" in page.lst_trays.item(3).text() and page.btn_fill.text() == "Do not fill the rest"
    page.lst_trays.setCurrentRow(3)
    assert not page.btn_drop.isEnabled()
    page.btn_edit.click()
    assert not page.fill_box.isHidden() and page.entry is None and page.spn_parts.maximum() >= 3
    page.spn_parts.setValue(2)
    page.chk_extra_lid.setChecked(True)
    page.txt_extra.setText("Coins")
    page.txt_extra.textEdited.emit("Coins")
    planner.refresh()
    assert planner.plan["fill"][0] == {"name": "Coins", "lid": True, "parts": 2}
    page.load()
    tray = page.tray()
    assert tray["name"] == "Coins" and tray["lid"] and len(tray["cells"]) == 2 and len(planner.parts) > 0
    page.add("cards")                                               # now it holds something, and is a tray like the others
    planner.refresh()
    assert page.fill_box.isHidden() and page.tray()["name"] == "Cards" and "fill" not in page.tray() and page.entry[1]["kind"] == "cards"
    assert any("fill" in t for t in planner.plan["trays"]) and not [c for c in planner.found if c.level == "error"]
    planner.next()
    page.btn_fill.click()
    assert not any("fill" in t for t in planner.plan["trays"])
    planner.undo()
    assert any("fill" in t for t in planner.plan["trays"]) and page.btn_fill.text() == "Do not fill the rest"


def test_trays_moved_by_hand_stay_and_the_rest_is_filled(planner):
    planner.moved_by_hand()
    where = [dict(p) for p in planner.plan["places"] if p["tray"] in ("t1", "t2", "t3")]
    planner.trays_page.btn_fill.click()
    assert not planner.auto and [p for p in planner.plan["places"] if p["tray"] in ("t1", "t2", "t3")] == where
    assert any("fill" in t for t in planner.plan["trays"]) and not [c for c in planner.found if c.level == "error"]
