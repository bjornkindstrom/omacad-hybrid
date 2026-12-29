"""Game Insert: every finger notch is wide enough for a finger, and the tokens lie so that there is room for it."""
import manifold3d as m3d
import pytest

from omacad.model.game_insert import design, pack, solids, tokens
from omacad.model.game_insert import plan as P


def pile(shape, w, h=None, n=20, **more):
    return {**P.new_cell("stack", name=f"{shape} {w:g}", shape=shape, w=float(w), h=float(h or w), t=2.0, count=n), **more}


def arranged(*cells, **values):
    plan = {**P.default_plan(), "box": [290.0, 290.0, 65.0], "top": 0.0, "tokens": "one", **values}
    P.new_tray(plan, "Tokens", list(cells))
    tokens.lay_out(plan)
    assert pack.arrange(plan, 300) is None
    a = next(a for a in P.settle(plan) if a.tray["cells"])
    size = tuple(a.place[k] for k in "wdh")
    return plan, a.tray, size, P.wells(plan, a.tray, *size), next(p for p in solids.build(plan) if p.place == a.index and not p.is_lid).solid


def gap(solid, plan, well, side, size, z):
    """Width of the opening in the tray's outer wall in front of the well, at height z."""
    w, d, _ = size
    across = side in ("left", "right")
    at, lo, long = plan["wall"] / 2, well.y if across else well.x, well.depth if across else well.width
    at = at if side in ("front", "left") else (w if across else d) - at
    line = m3d.CrossSection.square([0.02, long] if across else [long, 0.02]).translate([at, lo] if across else [lo, at])
    free = (line - solid.slice(z)).decompose()                      # apart from what is outside the tray's round corners
    sizes = [(x1 - x0, y1 - y0) for x0, y0, x1, y1 in (part.bounds() for part in free if not part.is_empty())]
    return max((s[across] for s in sizes if s[across] > 1.0), default=0.0)


SMALL = [("round", 12), ("round", 16), ("square", 18), ("hex", 20), ("square", 20), ("rect", 10, 20)]
LARGE = [("round", 24), ("round", 25), ("square", 26), ("hex", 24), ("rect", 15, 30), ("rect", 30, 15), ("rect", 12, 45), ("square", 60)]


@pytest.mark.parametrize("lids", ("slide", "press"))
@pytest.mark.parametrize("sizes", [*SMALL, *LARGE])
def test_the_notch_in_the_wall_takes_a_finger(sizes, lids):
    cell = pile(*sizes)
    assert P.on_edge(cell) == (sizes in SMALL)
    plan, tray, size, wells, solid = arranged(cell, lids=lids)
    rest = P.base(plan, tray)
    for well in wells:
        for side in design.reach(plan, tray, well, *size[:2]):
            assert side is not None
            high = rest + min(P.content_size(cell)[:2]) - 1.0 if P.on_edge(cell) else rest + well.h * 0.6
            assert P.FINGER - 0.05 <= gap(solid, plan, well, side, size, high)
            if P.on_edge(cell):                                     # the wall still holds the lower part of the tokens
                assert gap(solid, plan, well, side, size, rest + min(P.content_size(cell)[:2]) * 0.35) == pytest.approx(0.0, abs=0.01)
            else:                                                   # and no token gets out through the notch
                across = P.pile_size(plan, well)[side in ("left", "right")] - P.play_of(cell)
                assert gap(solid, plan, well, side, size, high) <= across - 2 * P.LIP + 0.05
    assert len([p for p in solid.decompose() if p.volume() > 0.01]) == 1
    assert not [c.text for c in P.checks(plan) if c.level != "note" and "finger" in c.text]


@pytest.mark.parametrize("cells", ([pile(*s) for s in SMALL], [pile(*s) for s in SMALL[:3] + LARGE[:5]]))
def test_mixed_kinds_all_have_room_for_a_finger(cells):
    plan, tray, size, wells, solid = arranged(*cells)
    assert {w.cell for w in wells} == set(range(len(cells)))
    for well in wells:
        for side in design.reach(plan, tray, well, *size[:2]):
            assert side and design.opening_at(plan, tray["cells"][well.cell], well, side) >= P.FINGER - 0.01
    assert not [c.text for c in P.checks(plan) if c.level == "error"]


def test_long_tokens_may_be_taken_from_the_end_of_the_tray():
    bars, squares = pile("rect", 20, 70, n=6), pile("square", 25, n=36)
    plan, tray, size, wells, _ = arranged(bars, squares, tokens="own", box=[268.0, 268.0, 40.0])
    at = next(w for w in wells if not w.cell)
    side, = design.reach(plan, tray, at, *size[:2])
    assert side in ("left", "right") and P.pile_size(plan, at) == (21.0, 71.0) and max(size[:2]) < 100


def test_a_row_on_edge_holds_all_tokens():
    for n, piles in ((3, 1), (20, 1), (100, 3)):
        plan, tray, size, wells, _ = arranged(pile("round", 16, n=n))
        assert len(wells) == piles
        assert all(w.width >= max(-(-n // piles) * 2.0, P.FINGER + 2 * P.LIP) and w.depth >= 17.0 - 1e-6 for w in wells)


def test_own_choice_is_kept_and_a_narrow_notch_is_told():
    flat = pile("square", 20, standing=False)
    assert not P.on_edge(flat) and P.on_edge(pile("square", 40, standing=True))
    plan, *_ = arranged(flat)
    assert [c.level for c in P.checks(plan) if "only 16 mm wide" in c.text] == ["warning"]
    plan, tray, size, wells, _ = arranged(pile("rect", 15, 30, turn=False))
    assert P.pile_size(plan, wells[0]) == (16.0, 31.0)


def test_tokens_on_edge_are_drawn_inside_their_compartment():
    pytest.importorskip("PySide6")
    from omacad.ui.insert_planner import box_view
    cells = [pile("round", 16), pile("rect", 10, 20, n=9), pile("round", 30)]
    plan, tray, size, wells, _ = arranged(*cells)
    shown = box_view.contents(plan, P.settle(plan))
    assert len(shown) == len(wells)
    a = next(a for a in P.settle(plan) if a.tray["cells"])
    for block, _color, _i in shown:
        x0, y0, z0, x1, y1, z1 = block.bounding_box()
        assert x0 > a.x0 and y0 > a.y0 and x1 < a.x1 and y1 < a.y1 and z1 < a.z + size[2]
