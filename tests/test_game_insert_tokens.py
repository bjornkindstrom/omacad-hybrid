"""Tokens of different shapes: how much room they need, holes of their own shape, one tray for all of them or one for each."""
import copy
import json
import math

import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.game_insert import design, pack, rescue, solids, tokens
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner, box_view, guide


def plan_with(*cells, **values):
    plan = P.default_plan()
    plan.update(box=[300.0, 300.0, 70.0], top=10.0, **values)
    for i, c in enumerate(cells):
        c["name"] = f"Kind {i}"
        P.new_tray(plan, c["name"], [c])
    return plan


def pile(shape, w, count=20, t=2.0, **values):
    usual = {k: values.pop(k) for k in ("h", "piles") if k in values}
    return {**P.new_cell("stack", shape=shape, w=w, count=count, t=t, **usual), **values}


def arranged(plan):
    tokens.lay_out(plan)
    assert pack.arrange(plan) is None
    placed = P.settle(plan)
    assert [c.text for c in P.checks(plan, placed) if c.level != "note"] == []
    return placed


def mixed():
    return [pile("round", 25, 30), pile("hex", 32, 24), pile("square", 20), pile("rect", 22, 12, h=45.0), P.new_cell("loose", dl=0.5)]


def test_one_measure_is_enough_for_all_but_rectangles():
    assert P.content_size(pile("round", 24, h=99.0))[:2] == (24, 24)
    assert P.content_size(pile("square", 24, h=99.0))[:2] == (24, 24)
    assert P.content_size(pile("hex", 24, h=99.0))[:2] == (24, pytest.approx(48 / math.sqrt(3)))
    old = {"kind": "stack", "name": "Old", "count": 5, "w": 24.0, "h": 30.0, "t": 2.0, "piles": 0}
    assert P.content_size(old)[:2] == (24.0, 30.0) and tokens.shape_of(old) == "rect"      # from before there were shapes


@pytest.mark.parametrize("w, d", ((30.0, 40.0), (40.0, 30.0)))
def test_outlines_have_the_measured_size(w, d):
    x, y = zip(*tokens.outline("hex", w, d))
    across, points = (x, y) if w < d else (y, x)
    assert max(across) - min(across) == pytest.approx(30) and max(points) - min(points) == pytest.approx(60 / math.sqrt(3))
    assert all(math.hypot(*p) == pytest.approx(15) for p in tokens.outline("round", w, d))


@pytest.mark.parametrize("shape, area", (("round", math.pi / 4 * 31 ** 2), ("hex", math.sqrt(3) / 2 * 31 ** 2)))
def test_the_hole_has_the_shape_of_the_token(shape, area):
    plan = plan_with(pile(shape, 30, 6, piles=1, reach="none"), light=False)
    design.start(plan["trays"][0])
    a = arranged(plan)[0]
    cut = solids.build(plan)[0].solid.slice(P.base(plan, a.tray) + 5)
    outer = m3d_filled(cut)
    holes = sorted((-c.area() for c in (outer - cut).decompose()), key=abs)
    assert abs(holes[-1]) == pytest.approx(area, rel=0.01)          # 0.5 mm of play all around


def m3d_filled(section):
    import manifold3d as m3d
    return m3d.CrossSection([max(section.to_polygons(), key=lambda ring: abs(m3d.CrossSection([ring]).area()))])


@pytest.mark.parametrize("values", ({}, {"compact": False}, {"lids": "press"}, {"chamfer": 1.0}))
def test_all_kinds_in_one_printable_tray(values):
    plan = plan_with(*mixed(), **values)
    tokens.gather(plan)
    placed = arranged(plan)
    tray = next(a for a in placed if a.tray["cells"])
    assert [t["name"] for t in plan["trays"] if t["cells"]] == ["Tokens"] and len(tray.tray["cells"]) == 5
    w, d, h = (tray.place[k] for k in "wdh")
    for well in P.wells(plan, tray.tray, w, d, h):
        assert not well.fixed or None not in design.reach(plan, tray.tray, well, w, d)        # all can be taken out
    parts = [(p, solids.in_box(p)) for p in solids.build(plan, placed)]
    assert all(len(s.decompose()) == 1 for _, s in parts)
    held = [s for s, color, _ in box_view.contents(plan, placed) if color in box_view.TOKENS]
    area = {"round": math.pi / 4 * 25 ** 2, "hex": math.sqrt(3) / 2 * 32 ** 2}
    drawn = sum(s.slice(s.bounding_box()[2] + 0.5).area() * round((s.bounding_box()[5] - s.bounding_box()[2]) / 2) for s in held)
    assert drawn == pytest.approx(30 * area["round"] + 24 * area["hex"] + 20 * 400 + 12 * 22 * 45, rel=0.003)     # every one is shown
    assert max((s ^ body).volume() for s in held for _, body in parts) < 1e-3


def test_a_raised_round_pile_lies_on_a_shelf():
    plan = plan_with(pile("round", 30, 5, piles=1, raised=True), P.new_cell("cards", count=90), compact=False)
    first, second = plan["trays"]
    first["cells"] += second["cells"]
    plan["trays"] = [first]
    a = arranged(plan)[0]
    well = P.wells(plan, a.tray, *(a.place[k] for k in "wdh"))[0]
    assert P.lift(plan, a.tray, a.place["h"], well) > 5
    body = solids.in_box(solids.build(plan)[0])
    block = next(s for s, color, _ in box_view.contents(plan, [a]) if color in box_view.TOKENS)
    assert (block ^ body).volume() < 1e-3 and (block.translate([0, 0, -0.5]) ^ body).volume() > 50


def test_a_tray_for_each_kind_and_back():
    plan = plan_with(*mixed())
    P.new_tray(plan, "Market", [P.new_cell("cards"), pile("round", 20)])
    P.new_tray(plan, "Own", [pile("hex", 20)], per_player=True)
    tokens.gather(plan)
    assert [len(t["cells"]) for t in plan["trays"]] == [5, 2, 1]                # shared with cards, and each player's own: left alone
    tokens.lay_out(plan)
    assert plan["trays"][0]["layout"] == plan["trays"][0]["made"]
    assert tokens.apart(plan) and sorted(len(t["cells"]) for t in plan["trays"]) == [1, 1, 1, 1, 1, 1, 2]
    assert not any("layout" in t for t in plan["trays"] if t["name"] != "Market")
    assert {t["name"] for t in plan["trays"]} >= {f"Kind {i}" for i in range(5)}


def test_the_layout_follows_the_contents_until_it_is_changed_by_hand():
    plan = plan_with(*mixed()[:3])
    tokens.gather(plan)
    arranged(plan)
    tray = plan["trays"][0]
    again = json.loads(json.dumps(plan))
    tokens.lay_out(again)
    assert again == plan                                            # the same contents give the same tray
    a, b = tray["cells"][:2]
    design.dock(plan, tray, a["id"], tray, b["id"], "swap")
    by_hand = copy.deepcopy(tray["layout"])
    tray["cells"][0]["count"] = 60
    tokens.lay_out(plan)
    assert tray["layout"] == by_hand and "made" not in tray


def test_too_many_for_one_tray_offers_a_tray_for_each():
    plan = plan_with(*(pile("round", 60 + i, 60) for i in range(4)))
    plan["box"] = [300.0, 300.0, 60.0]
    tokens.gather(plan)
    tokens.lay_out(plan)
    if pack.arrange(plan) is None:
        pytest.fail("these should not go in one tray")
    way = next(w for w in rescue.ways(plan) if w.text == "A tray for each kind of token")
    assert sum(bool(t["cells"]) for t in way.plan["trays"]) == 4


@pytest.fixture
def planner(tmp_path):
    QApplication.instance() or QApplication([])
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    w.go(next(i for i, p in enumerate(w.pages) if isinstance(p, guide.TokensPage)))
    yield w
    w.timer.stop()
    w.deleteLater()


def test_the_page_builds_the_tray_kind_by_kind(planner):
    page = planner.page
    f = page.fields["stack"]
    order = list(tokens.SHAPES)
    for n, (shape, label) in enumerate((("round", "Diameter:"), ("hex", "Flat to flat:"), ("rect", "Width:")), 1):
        page.add("stack")
        f["shape"].button(order.index(shape)).click()
        f["w"].setValue(20 + n)
        planner.refresh()
        assert page.picture.name == f"stack_{shape}" and page.stack_form.labelForField(f["w"]).text() == label
        assert f["h"].isHidden() == (shape != "rect")
        used = [t for t in planner.plan["trays"] if t["cells"]]
        assert len(used) == 1 and [c["shape"] for c in used[0]["cells"]] == ["round", "hex", "rect"][:n]
        assert planner.chk_only.isChecked() and planner.map.place()["tray"] == used[0]["id"]      # it is what one sees
        colors = {tuple(c[:3]) for c in planner.view.doc.body_colors.values()}
        assert sum(any(c == pytest.approx(t) for t in box_view.TOKENS) for c in colors) == n
    page.cmb_together.setCurrentIndex(page.cmb_together.findData("each"))
    page.together_chosen()
    planner.refresh()
    for row in range(3):
        page.lst.setCurrentRow(row)
        assert planner.map.place()["tray"] == page.entry[0]["id"] and len(page.entry[0]["cells"]) == 1
    planner.undo()
    assert planner.plan["tokens"] == "one" and page.cmb_together.currentData() == "one"


def test_a_draft_from_before_keeps_its_trays(tmp_path):
    QApplication.instance() or QApplication([])
    plan = plan_with(P.new_cell("loose"), P.new_cell("stack"))
    del plan["tokens"]
    del plan["trays"][1]["cells"][0]["shape"]
    (tmp_path / "draft.json").write_text(json.dumps(plan))
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    assert w.plan["tokens"] == "own" and sum(bool(t["cells"]) for t in w.plan["trays"]) == 2
    w.timer.stop()
    w.deleteLater()
