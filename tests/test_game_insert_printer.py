"""Game insert: names in the bottom of the compartments, and trays and lids that keep to the printer's build plate."""
import pytest

from omacad.model.game_insert import marks, pack, pieces, solids
from omacad.model.game_insert import plan as P

MINI = [180.0, 180.0, 180.0]


def single(w=120.0, d=80.0, h=25.0, cell=None, **values):
    plan = {**P.default_plan(), **values}
    tray = P.new_tray(plan, "Tray", [cell or P.new_cell("loose", name="Cubes")])
    plan["places"] = [dict(tray=tray["id"], copy=0, level=0, x=1.0, y=1.0, w=w, d=d, h=h, turned=False)]
    return plan


def whole(solid):
    return len([p for p in solid.decompose() if p.volume() > 0.01]) == 1


@pytest.mark.parametrize("values", ({}, {"lids": "press"}, {"chamfer": 1.0}))
def test_a_name_is_sunk_into_the_floor(values):
    plain, named = single(**values), single(**values, marks=True)
    named["floor"] = plain["floor"] = 1.4                       # thick enough for text already: only the letters differ
    a, b = (solids.build(p)[0].solid for p in (plain, named))
    tray, place = named["trays"][0], named["places"][0]
    found, left = marks.find(named, tray, 120.0, 80.0, 25.0, P.wells(named, tray, place["w"], place["d"], place["h"]))
    letters = found[0, 0].letters
    assert not left and (b - a).volume() < 1e-3
    assert (a - b).volume() == pytest.approx(letters.area() * marks.DEPTH, rel=0.01)
    assert whole(b) and (a - b).bounding_box()[2] == pytest.approx(1.0, abs=0.01)


def test_names_are_a_choice_for_all_or_one():
    plan = single()
    cell = plan["trays"][0]["cells"][0]
    assert P.mark_of(plan, cell) == "" and P.slab({**plan, "lids": "press"}, plan["trays"][0]) == plan["floor"]
    cell["mark"] = "Gold"
    assert P.mark_of(plan, cell) == "Gold"
    plan["marks"], cell["mark"] = True, "-"
    assert P.mark_of(plan, cell) == ""
    del cell["mark"]
    assert P.mark_of(plan, cell) == "Cubes" and P.slab({**plan, "lids": "press"}, plan["trays"][0]) == P.MARK_FLOOR
    cell["dl"] = 0.0                                            # a spare compartment has nothing to be named after
    assert P.mark_of(plan, cell) == ""


def test_the_floor_stays_under_a_name_and_a_name_without_room_is_said():
    plan = single(80.0, 100.0, 30.0, P.new_cell("cards", name="Market", count=30), marks=True)
    tray = plan["trays"][0]
    solid = solids.build(plan)[0].solid
    found, _ = marks.find(plan, tray, 80.0, 100.0, 30.0, P.wells(plan, tray, 80.0, 100.0, 30.0))
    under = found[0, 0].letters.extrude(0.5).translate([0, 0, 0.1])
    assert (under - solid).volume() < 1e-3                      # floor under every letter
    plain = {**plan, "marks": False}
    assert solids.build(plain)[0].solid.slice(0.3).area() < solid.slice(0.3).area()      # and still a hole beside it
    tray["cells"][0]["mark"] = "A very long name that never fits in there whatever one does " * 12
    assert any("No room for the name" in c.text and c.level == "note" for c in P.checks(plan))


@pytest.mark.parametrize("lids, size", (("slide", (300.0, 90.0, 25.0)), ("press", (300.0, 90.0, 25.0)), ("slide", (90.0, 400.0, 25.0)),
                                        ("slide", (300.0, 300.0, 30.0))))
def test_too_large_trays_and_lids_go_together_from_pieces(lids, size):
    plan = single(*size, lids=lids, bed=[256.0] * 3)
    parts, one = solids.build(plan), solids.build({**plan, "split": False})
    assert len(one) == 2 and len(parts) > 2 and any(p.is_lid for p in parts)
    for lid in (False, True):
        mine = [p.solid for p in parts if p.is_lid == lid]
        full = next(p.solid for p in one if p.is_lid == lid)
        assert len(mine) >= 2 and all(whole(s) for s in mine)
        for s in mine:
            x0, y0, _, x1, y1, _ = s.bounding_box()
            assert P.fits_bed(plan, x1 - x0, y1 - y0)
        assert sum(s.volume() for s in mine) == pytest.approx(full.volume(), rel=0.01)       # only the play is gone
        for i, a in enumerate(mine):
            assert (a - full).volume() < 1e-2 and all((a ^ b).volume() < 1e-2 for b in mine[i + 1:])
    assert [c.level for c in P.checks(plan) if c.cut] == ["warning"]
    assert any(c.level == "error" and "build plate" in c.text for c in P.checks({**plan, "split": False}))


def test_a_dovetail_holds_the_pieces():
    plan = single(300.0, 90.0, 25.0)
    lid = next(p.solid for p in solids.build({**plan, "split": False}) if p.is_lid)
    for solid in (lid, solids.build({**plan, "split": False})[0].solid):
        left, right = pieces.split(solid, (256.0, 256.0, 256.0))
        assert (left ^ right.translate([1.0, 0, 0])).volume() > 0.1     # pulled apart they meet


@pytest.mark.parametrize("bed", (MINI, [250.0, 210.0, 220.0], [200.0, 300.0, 200.0]))
def test_everything_keeps_to_the_printer(bed):
    plan = P.el_dorado()
    plan["bed"] = bed
    assert pack.arrange(plan, 1500) is None
    parts = solids.build(plan)
    assert not any("piece" in p.name for p in parts)            # small trays instead of glue
    for plate in solids.on_plates(parts, bed):
        boxes = [s.bounding_box() for _, s in plate]
        assert all(b[0] >= 0 and b[1] >= 0 and b[3] <= bed[0] and b[4] <= bed[1] for b in boxes)


def test_something_long_is_made_in_pieces_only_when_it_must():
    plan = P.default_plan()
    plan.update(bed=MINI, box=[290.0, 200.0, 60.0], top=0.0)
    P.new_tray(plan, "Rulers", [P.new_cell("stack", name="Rulers", w=40.0, h=200.0, count=4)])
    assert pack.arrange(plan, 600) is None
    assert any("piece" in p.name for p in solids.build(plan))
    whole_only = {**plan, "split": False}
    assert "printer (180 × 180 mm)" in pack.arrange(whole_only, 600)


def test_a_plan_from_before_is_for_the_usual_printer():
    plan = P.default_plan()
    assert P.bed(plan) == (256.0, 256.0, 256.0) and P.fits_bed(plan, 250, 250) and not P.fits_bed(plan, 250.1, 10)


def coins(**values):
    plan = {**P.default_plan(), "box": [300.0, 300.0, 60.0], "top": 0.0}
    P.new_tray(plan, "Coins", [{**P.new_cell("stack", name="Coins", shape="round", w=25.0, count=60, piles=4), **values}])
    assert pack.arrange(plan, 300) is None
    place = plan["places"][0]
    size = [place[k] for k in "wdh"]
    wells = P.wells(plan, plan["trays"][0], *size)
    return plan, plan["trays"][0], size, wells


def test_each_pile_has_a_text_of_its_own():
    plan, tray, size, wells = coins(marks=["1", "", "-", "10 gold pieces"], mark="Gold")
    found, left = marks.find(plan, tray, *size, wells)
    order = marks.order(plan, wells, 0)
    assert marks.holes(plan, tray, 0) == 4 and not left
    assert [found[at].text if at in found else None for at in order] == ["1", "Gold", None, "10 gold pieces"]
    middles = [((b := found[at].letters.bounds())[0] + b[2], b[1] + b[3]) for at in order if at in found]
    assert middles == sorted(middles, key=lambda m: (-round(m[1] / 25), m[0]))         # from the back left
    solid = solids.build(plan)[0].solid
    for mark in found.values():                                                         # sunk, with floor under it
        floor = P.slab(plan, tray)
        assert (mark.letters.extrude(0.3).translate([0, 0, floor - 0.35]) ^ solid).volume() < 1e-3
        assert (mark.letters.extrude(0.3).translate([0, 0, 0.1]) - solid).volume() < 1e-3
    only = single()
    only["trays"][0]["cells"][0]["marks"] = ["A"]
    assert P.marked(only, only["trays"][0]) and P.mark_of(only, only["trays"][0]["cells"][0]) == ""


def test_text_is_never_smaller_than_a_nozzle_of_0_4_prints():
    assert (marks.least("Gold 5"), marks.least("GOLD 5"), marks.least("25")) == (2.8, 2.4, 2.4)
    high = lambda text, area: marks._fit(text, area)[0].bounds()
    for text, low in (("H", 2.4), ("Hn", 2.8)):
        capital = marks._letters("H").bounds()[3] * 2 * low / 10
        assert marks._fit(text, (-20, -low * 0.4, 20, low * 0.4)) is None
        x0, y0, x1, y1 = high(text, (-20, -capital / 2 - 0.01, 20, capital / 2 + 0.01))
        assert low * 0.9 < y1 - y0 <= capital + 0.03
    assert marks._lines("a b c d") == ["a b c d", "a b c\nd", "a b\nc d", "a\nb\nc\nd"]
    assert marks._fit("Take one of these each time you are attacked", (-20, -10, 20, 10)) is not None     # in several lines


def test_more_text_finds_room_where_a_round_hole_is_wide():
    plan, tray, size, wells = coins(mark="10 gold pieces")
    found, left = marks.find(plan, tray, *size, wells)
    assert len(found) == 4 and not left


def test_a_very_long_text_is_turned_down_at_once():
    import time
    text = "A name with no end that somebody pasted by mistake " * 14
    assert len(marks._lines(text)) <= 2 * marks.LINES
    start = time.perf_counter()
    assert marks._fit(text, (-15, -15, 15, 15), ("round", 30.0, 30.0, 1.0)) is None
    assert time.perf_counter() - start < 5
