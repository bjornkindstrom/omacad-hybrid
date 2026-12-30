"""Cards that lean back or stand behind loose dividers, and a draw pile beside a discard pile."""
import math

import manifold3d as m3d
import numpy as np
import pytest

from omacad.model.game_insert import cardfile, design, marks, pack, solids
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import box_view

NAMES = ["Attack", "Skill", "Power", "Curse"]


def one_tray(way, cards=None, single=True, **values):
    plan = P.single_plan() if single else P.default_plan()
    if single:
        plan["box"] = [250.0, 250.0, 110.0]
    plan.update(values)
    cell = P.new_cell("cards", count=60)
    cell.update(way=way, dividers=4, names=list(NAMES))
    cell.update(cards or {})
    P.new_tray(plan, "Deck", [cell], lid=False)
    return plan


def of(plan):
    """(the tray, dividers, letters, blocks of cards), all where they are in the box."""
    placed = P.settle(plan)
    parts = solids.build(plan, placed)
    tray = solids.in_box(next(p for p in parts if p.pose is None and not p.is_lid))
    return (tray, [solids.in_box(p) for p in parts if p.pose and not p.rides], [solids.in_box(p) for p in parts if p.rides],
            [s for s, _c, _i in box_view.contents(plan, placed)])


def common(a, b):
    return (a ^ b).volume()


CASES = [("lean", {}, {}), ("lean", {"lean": 30.0}, {}), ("lean", {}, {"box": [250.0, 250.0, 64.0]}), ("lean", {"w": 44.0, "h": 68.0}, {}),
         ("lean", {"piles": 2, "count": 100}, {}), ("lean", {"dividers": 0, "names": []}, {}), ("lean", {}, {"lids": "press"}),
         ("box", {}, {}), ("box", {"count": 150, "dividers": 6}, {}), ("box", {"w": 44.0, "h": 68.0, "piles": 2}, {})]


@pytest.mark.parametrize("lid", (False, True))
@pytest.mark.parametrize("way, cards, values", CASES)
def test_cards_and_dividers_have_room_and_come_out(way, cards, values, lid):
    plan = one_tray(way, cards, **values)
    plan["trays"][0]["lid"] = lid
    assert pack.arrange(plan) is None
    assert not [c.text for c in P.checks(plan) if c.level != "note"]
    tray, dividers, letters, blocks = of(plan)
    cell = plan["trays"][0]["cells"][0]
    assert len(tray.decompose()) == 1 and len(dividers) == len(cardfile.names(cell))
    assert len(letters) == sum(bool(n) for n in cardfile.names(cell))
    place = plan["places"][0]
    wells = P.wells(plan, plan["trays"][0], place["w"], place["d"], place["h"])
    row = cardfile.row_of(plan, plan["trays"][0], wells[0], place["h"])
    s, c = math.sin(row.lean), math.cos(row.lean)
    for divider in dividers:
        for up in (0.0, 5.0, 30.0, 70.0):                   # out the way it leans, past the rails of a lid too
            move = [s * up, 0, c * up] if row.along == "x" else [0, s * up, c * up]
            assert common(divider.translate(move), tray) < 0.02
        assert common(divider.translate([1.5, 0, 0] if row.along == "x" else [0, 1.5, 0]), tray) > 1.0     # its groove holds it
        assert divider.bounding_box()[5] <= P.settle(plan)[0].z + place["h"] - (P.SEAT if lid and plan["lids"] == "slide" else 0) + 0.01
        assert all(common(divider, b) < 0.02 for b in blocks)
    assert all(common(b, tray) < 0.6 for b in blocks)
    thick = P.content_size(cell)[2]
    volume = cell["count"] * thick * cardfile.LOOSE * row.wide * row.tall
    assert sum(b.volume() for b in blocks) == pytest.approx(volume, rel=0.02)


@pytest.mark.parametrize("way", ("lean", "box"))
def test_nothing_hangs_flatter_than_45_degrees(way):
    plan = one_tray(way, box=[250.0, 250.0, 64.0] if way == "lean" else [250.0, 250.0, 90.0])
    assert pack.arrange(plan) is None
    tray = of(plan)[0].simplify(0.01)
    mesh = tray.to_mesh()
    v, t = np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts)
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    area = np.linalg.norm(n, axis=1)
    down = -n[:, 2] / np.maximum(area, 1e-12)
    above = v[t][:, :, 2].min(axis=1) > 0.05
    assert area[(down > math.sin(math.radians(46.0))) & above].sum() / 2 < 1.0


def test_the_lean_follows_the_height():
    cell = P.new_cell("cards", sleeve=next(iter(P.SLEEVES)))
    cell.update(way="lean", dividers=1)
    tall = max(P.content_size(cell)[:2])
    at = lambda inside: next(math.degrees(r.lean) for r in cardfile.rows(cell, inside) if r.tall == tall)
    exact = cardfile.height_at(tall, math.radians(30.0))
    assert exact == pytest.approx((tall + 8.0) * math.cos(math.radians(30)) + 0.6 + 1.0)
    assert at(exact) == pytest.approx(30.0, abs=0.01) and at(200.0) == pytest.approx(15.0)
    assert all(r.tall < tall for r in cardfile.rows(cell, cardfile.height_at(tall, math.radians(45.0)) - 1))    # on their long side then
    cell["lean"] = 20.0
    assert at(200.0) == pytest.approx(20.0) and not any(r.tall == tall for r in cardfile.rows(cell, exact))


def test_every_divider_says_its_name_the_right_way_round():
    plan = one_tray("lean")
    pack.arrange(plan)
    parts = [p for p in solids.build(plan) if p.rides]
    assert [p.name for p in parts] == [f"Deck divider {n} letters" for n in NAMES]
    for part, name in zip(parts, NAMES):
        pose = np.array(part.pose)
        assert np.linalg.det(pose[:3, :3]) == pytest.approx(1.0)
        flat = part.solid.slice(0.2).mirror([1, 0])         # as it is seen from the front
        want = solids._text(name, (100.0, 5.6))
        x0, y0, x1, y1 = flat.bounds()
        a0, b0, a1, b1 = want.bounds()
        k = (x1 - x0) / (a1 - a0)
        same = want.scale([k, k])
        a0, b0, *_ = same.bounds()
        assert (flat.translate([-x0, -y0]) ^ same.translate([-a0, -b0])).area() > 0.97 * flat.area()


def test_dividers_come_with_their_letters_on_a_plate_of_their_own():
    plan = one_tray("lean")
    pack.arrange(plan)
    parts = solids.build(plan)
    plates = solids.on_plates(parts)
    assert sum(len(p) for p in plates) == len(parts) and all(p.pose for p, _ in plates[-1]) and len(plates[-1]) == 8


@pytest.mark.parametrize("sloped", (False, True))
@pytest.mark.parametrize("w, h", ((63.0, 88.0), (70.0, 70.0), (44.0, 68.0)))
def test_draw_and_discard_pile(sloped, w, h):
    plan = one_tray("two", {"sloped": sloped, "w": w, "h": h})
    assert pack.arrange(plan) is None and not [c.text for c in P.checks(plan) if c.level != "note"]
    tray, dividers, _letters, blocks = of(plan)
    assert not dividers and len(blocks) == 2 and len(tray.decompose()) == 1
    assert all(common(b, tray) < 0.6 for b in blocks)
    cell = plan["trays"][0]["cells"][0]
    a, b, t = P.content_size(cell)
    assert blocks[0].volume() == pytest.approx(a * b * t * 60, rel=1e-3)
    wide, deep, high = cardfile.two(cell)
    turn = math.radians(8.0) if sloped else 0.0
    assert (wide, deep, high) == pytest.approx((a + 1, b * math.cos(turn) + 60 * t * math.sin(turn) + 1, 60 * t * math.cos(turn) + b * math.sin(turn) + 1))
    place = plan["places"][0]
    assert len(P.wells(plan, plan["trays"][0], place["w"], place["d"], place["h"])) == 2


@pytest.mark.parametrize("way", ("lean", "two"))
def test_they_go_in_a_game_with_other_trays_and_in_designed_trays(way):
    plan = one_tray(way, {"sloped": True}, single=False)
    P.new_tray(plan, "Coins", [P.new_cell("loose")])
    plan.update(fill=[], box=[290.0, 290.0, 90.0])
    assert pack.arrange(plan) is None and not [c.text for c in P.checks(plan) if c.level in ("error", "warning")]
    tray = plan["trays"][0]
    tray["cells"].append(P.new_cell("loose", name="Dice"))
    design.start(tray)
    assert pack.arrange(plan) is None and not [c.text for c in P.checks(plan) if c.level == "error"]
    placed = P.settle(plan)
    parts = solids.build(plan, placed)
    own = solids.in_box(next(p for p in parts if p.name == "Deck"))
    for solid, _color, index in box_view.contents(plan, placed)[:2]:
        assert index != 0 or common(solid, own) < 0.6


def test_cards_that_are_too_high_say_what_helps():
    plan = one_tray("box", box=[250.0, 250.0, 70.0])
    assert "cards leaning back, or cards laid flat" in pack.arrange(plan)


@pytest.fixture
def planner(tmp_path):
    from PySide6.QtWidgets import QApplication

    from omacad.model.document import Document
    from omacad.ui.insert_planner import InsertPlanner
    QApplication.instance() or QApplication([])
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    w.replace_plan(P.default_plan())
    w.plan.update(box=[290.0, 290.0, 90.0])
    w.go(w.pages.index(w.trays_page))
    yield w
    w.timer.stop()
    w.deleteLater()


def test_the_way_cards_are_kept_is_chosen_in_the_guide(planner):
    page = planner.trays_page
    page.btn_new.click()
    page.add("cards")
    f, form = page.fields["cards"], page.forms["cards"].layout()
    cell = page.entry[1]
    seen = lambda: [k for k in ("dividers", "names", "lean", "sloped", "standing", "piles") if form.isRowVisible(f[k])]

    def choose(way):
        f["way"].setCurrentIndex(f["way"].findData(way))
        f["way"].activated.emit(f["way"].currentIndex())
        planner.refresh()

    assert seen() == [] and "way" not in cell
    choose("lean")
    assert seen() == ["dividers", "names"] and (cell["way"], cell["dividers"], cell["names"]) == ("lean", 3, [])
    f["names"].setText("Attack, Skill,")
    f["names"].textEdited.emit(f["names"].text())
    planner.refresh()
    assert cell["names"] == ["Attack", "Skill", ""] and f["names"].text() == "Attack, Skill,"
    assert sum(bool(p.pose) and not p.rides for p in planner.parts) == 3 and sum(p.rides for p in planner.parts) == 2
    page.load()                                             # opened again: nothing is lost, also when something else is changed
    assert f["dividers"].value() == 3
    f["count"].setValue(70)
    assert (cell["count"], cell["dividers"], cell["names"]) == (70, 3, ["Attack", "Skill", ""])
    f["dividers"].setValue(1)
    assert cell["names"] == ["Attack"] and cell["dividers"] == 1
    planner.set_advanced(True) if hasattr(planner, "set_advanced") else planner.btn_advanced.click()
    assert seen() == ["dividers", "names", "lean", "piles"]
    f["lean"].setValue(30)
    assert cell["lean"] == 30.0
    choose("two")
    assert seen() == ["sloped"] and not {"dividers", "names", "lean"} & set(cell)
    f["sloped"].setChecked(True)
    assert cell["sloped"] is True
    planner.refresh()
    assert planner.parts and not [c for c in planner.found if c.level == "error"]
    choose(None)
    assert "way" not in cell and seen() == ["standing", "piles"]
