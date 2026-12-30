"""Several kinds of tokens in the same pile: which one lies at the bottom, how high it gets, and the hole each kind gets (report
20261230-135210)."""
import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.game_insert import design, fit_test, pack, solids, tokens
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner, box_view, guide

OWN = [[-0.5, -0.5], [0.0, -0.37], [0.5, -0.5], [0.36, 0.0], [0.5, 0.5], [0.0, 0.36], [-0.5, 0.5], [-0.36, 0.0]]


def pile(name, shape, w, count, t=2.0, **values):
    usual = {k: values.pop(k) for k in ("h", "piles") if k in values}
    return {**P.new_cell("stack", name=name, shape=shape, w=w, count=count, t=t, **usual), **values}


def one_tray(*cells, **values):
    plan = P.single_plan()
    plan.update(values)
    P.new_tray(plan, "Tokens", list(cells))
    return plan


def stacked(*cells, **values):
    """The kinds in one pile, the first at the bottom."""
    plan = one_tray(*cells, **values)
    for under, cell in zip(cells, cells[1:]):
        tokens.put_on(plan, cell, under)
    tokens.lay_out(plan)
    assert pack.arrange(plan) is None
    return plan


def names(plan):
    return [[c["name"] for c in P.layers(cell)] for t in plan["trays"] for cell in t["cells"]]


def test_the_order_in_a_pile_is_chosen():
    a, b, c = pile("A", "round", 30, 5, id="first", mark="Coins", piles=2), pile("B", "round", 40, 5, standing=True), pile("C", "hex", 30, 5)
    plan = one_tray(a, b, c)
    tray = plan["trays"][0]
    tokens.put_on(plan, b, a)
    assert names(plan) == [["A", "B"], ["C"]] and "standing" not in b
    tokens.put_on(plan, c, a)                                   # between them
    assert names(plan) == [["A", "C", "B"]]
    tokens.put_lowest(tray, b)
    assert names(plan) == [["B", "A", "C"]]
    assert (b["id"], b["mark"], b["piles"]) == ("first", "Coins", 2) and a["piles"] == 0 and not {"id", "mark"} & set(a)   # the compartment is the same
    tokens.put_on(plan, b, a)
    assert names(plan) == [["A", "B", "C"]]
    tokens.put_down(plan, tray, a)
    assert names(plan) == [["B", "C"], ["A"]] and "over" not in a
    tokens.take_off(tray, b)
    assert names(plan) == [["C"], ["A"]] and "over" not in c


def test_a_kind_from_another_tray_takes_its_tray_away():
    plan = one_tray(pile("A", "round", 30, 5))
    P.new_tray(plan, "B", [pile("B", "round", 40, 5)])
    a, b = (t["cells"][0] for t in plan["trays"])
    tokens.put_on(plan, a, b)
    assert names(plan) == [["B", "A"]] and [t["name"] for t in plan["trays"]] == ["B"]


def test_a_pile_is_as_high_as_all_that_lies_in_it():
    plan = stacked(pile("A", "round", 30, 10, piles=2), pile("B", "round", 40, 5, t=3.0))
    cell, place = plan["trays"][0]["cells"][0], plan["places"][0]
    assert P.pile_height(cell, 2) == 5 * 2.0 + 3 * 3.0
    assert place["h"] == pytest.approx(P.height_for(plan, plan["trays"][0], 19.0 + P.HEAD), abs=0.06)
    assert P.per_pile(cell, 19.0) == [5, 3] and P.content_size(cell)[:2] == (40, 40)
    low = stacked(pile("A", "round", 30, 10), pile("B", "round", 40, 5, t=3.0), box=[290.0, 290.0, 30.5])
    ws = P.wells(low, low["trays"][0], *(low["places"][0][k] for k in "wdh"))
    assert sum(w.rows for w in ws) == 2                         # as many piles as the height asks for


def test_long_tokens_lie_the_same_way():
    cell = {**pile("A", "rect", 60, 5, h=25.0), "over": [pile("B", "rect", 30, 5, h=70.0)]}
    assert P.layer_rooms(cell) == [(61, 26), (71, 31)] and P.content_size(cell)[:2] == (70, 30)
    assert [r[1:] for r in P.layers_in(cell, 31, 71)] == [(26, 61), (31, 71)]
    assert P.grip(cell) == (60, 25)


def test_each_kind_has_a_hole_of_its_own_size():
    """The small ones at the bottom are held, and the large ones rest on the step above them."""
    plan = stacked(pile("Small", "round", 30, 5, piles=1), pile("Large", "round", 50, 5), light=False)
    tray, place = plan["trays"][0], plan["places"][0]
    tray["cells"][0]["reach"] = "none"
    base = P.base(plan, tray)
    solid = next(p.solid for p in solids.build(plan) if not p.is_lid)
    middle = [(a + b) / 2 for a, b in zip(solid.bounding_box()[:2], solid.bounding_box()[3:5])]
    free = lambda z, r: (solid.slice(z).translate([-v for v in middle]) ^ circle(r)).area() < 1e-3
    assert free(base + 9.9, 15.45) and not free(base + 9.9, 15.6)       # 0.5 mm of play around
    assert free(base + 10.1, 25.45) and not free(base + 10.1, 25.6)
    assert len(solid.decompose()) == 1


def circle(r):
    import manifold3d as m3d
    return m3d.CrossSection.circle(r, 128)


PAIRS = {"small under large": (("round", 30, 8), ("square", 50, 6)), "large under small": (("square", 50, 6), ("round", 30, 8)),
         "same size": (("square", 40, 6), ("square", 40, 5)), "three": (("hex", 28, 9), ("round", 40, 8), ("rect", 60, 7)),
         "own shape": (("own", 56, 18), ("square", 56, 4)), "own on top": (("square", 40, 4), ("own", 56, 18))}


@pytest.mark.parametrize("kinds", PAIRS.values(), ids=PAIRS)
@pytest.mark.parametrize("values", ({}, {"lids": "press"}, {"marks": True, "compact": False}))
def test_they_fit_and_every_one_is_shown(kinds, values):
    cells = [pile(f"K{i}", s, w, n, **({"outline": OWN} if s == "own" else {"h": 45.0})) for i, (s, w, n) in enumerate(kinds)]
    plan = stacked(*cells, **values)
    placed = P.settle(plan)
    assert [c.text for c in P.checks(plan, placed) if c.level != "note"] == []
    parts = [solids.in_box(p) for p in solids.build(plan, placed)]
    assert all(len(p.decompose()) == 1 for p in parts)
    shown = box_view.contents(plan, placed)
    for i, (one, (_, _, count)) in enumerate(zip(cells, kinds)):
        mine = [s for s, color, _ in shown if color == box_view.TOKENS[i]]
        high = sum(s.bounding_box()[5] - s.bounding_box()[2] for s in mine)
        assert high == pytest.approx(count * one["t"], abs=0.4 * len(mine) + 0.01)
    for s, _, _ in shown:
        assert max((s ^ p).volume() for p in parts) < 1e-3


def test_what_is_loose_on_top_is_said():
    loose = stacked(pile("Large", "round", 50, 5), pile("Small", "round", 30, 5))
    assert any("Small can slide 20 mm on top of Large" in c.text for c in P.checks(loose))
    assert not any("slide" in c.text for c in P.checks(stacked(pile("Small", "round", 30, 5), pile("Large", "round", 50, 5))))


def test_the_notch_is_no_wider_than_the_narrowest_allows():
    plan = stacked(pile("Small", "round", 24, 5), pile("Large", "round", 50, 5))
    tray, place = plan["trays"][0], plan["places"][0]
    well = P.wells(plan, tray, *(place[k] for k in "wdh"))[0]
    assert design.opening_at(plan, tray["cells"][0], well, "front") == P.opening(25.0) < P.opening(51.0)


def test_shared_between_two_compartments_and_test_print():
    plan = stacked(pile("A", "round", 30, 10), pile("B", "round", 40, 1))
    tray = plan["trays"][0]
    alone = fit_test.ring(pile("A", "round", 30, 10)).volume()
    assert fit_test.ring(tray["cells"][0]).volume() == pytest.approx(alone)
    design.split(plan, tray, design.key_of(tray, 0))
    assert [[c["count"] for c in P.layers(cell)] for cell in tray["cells"]] == [[5, 1], [5]]
    design._scale(tray["cells"][0], 2)
    assert [c["count"] for c in P.layers(tray["cells"][0])] == [10, 2]


@pytest.fixture
def planner(tmp_path):
    QApplication.instance() or QApplication([])
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    yield w
    w.timer.stop()
    w.deleteLater()


def test_it_is_chosen_in_the_guide(planner):
    planner.tools_page.btn_single.click()
    page = planner.page
    f = page.fields["stack"]
    page.add("stack")
    assert f["under"].isHidden() and page.btn_lowest.isHidden()     # nothing to lie on
    page.add("stack")
    page._store()
    first, second = (c for _, c in page.entries())
    assert not f["under"].isHidden() and f["under"].currentText() == "Nothing"
    f["under"].setCurrentIndex(1)
    page._under_chosen(1)
    planner.refresh()
    assert planner.plan["trays"][0]["cells"] == [first] and first["over"] == [second] and page.cell is second
    assert page.lst.currentItem().text().endswith(f"on top of {first['name']}") and f["under"].currentText() == first["name"]
    assert not page.btn_lowest.isHidden()
    page.btn_lowest.click()
    planner.refresh()
    assert planner.plan["trays"][0]["cells"] == [second] and second["over"] == [first] and page.btn_lowest.isHidden()
    f["count"].setValue(7)
    page.lst.setCurrentRow(1)
    assert page.cell is first and second["count"] == 7
    f["count"].setValue(3)
    planner.refresh()
    assert first["count"] == 3 and planner.lbl_status.text().startswith("✅")
    page._under_chosen(0)
    assert planner.plan["trays"][0]["cells"] == [second, first] and "over" not in second
    page._under_chosen(1)
    page.remove()
    assert planner.plan["trays"][0]["cells"] == [second]
