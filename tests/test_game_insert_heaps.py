"""Game Insert: the edge at the bottom of a loose heap's compartment."""
import math

import numpy as np
import pytest

from omacad.model.game_insert import heaps, marks, pack, solids, tokens
from omacad.model.game_insert import plan as P

STYLES = ({}, {"chamfer": 1.0}, {"lids": "press"})


def heap_tray(cell=None, others=(), **values):
    plan = {**P.default_plan(), "box": [300.0, 300.0, 70.0], "top": 0.0, **values}
    P.new_tray(plan, "Tokens", [{**P.new_cell("loose", name="Cubes", dl=1.5), **(cell or {})}, *others])
    tokens.lay_out(plan)
    assert pack.arrange(plan, 300) is None
    a = next(a for a in P.settle(plan) if a.tray["cells"])
    size = tuple(a.place[k] for k in "wdh")
    well = next(x for x in P.wells(plan, a.tray, *size) if not x.fixed)
    part = next(p for p in solids.build(plan) if p.place == a.index and not p.is_lid)
    return plan, a.tray, size, well, part.solid


def inside_edges(solid, well, along):
    """The edges (from, to) as (across, z) of a cut through the middle of the compartment, where they face its room."""
    turn = [[0, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, 0]] if along == "x" else [[-1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0]]
    at = well.x + well.width / 2 if along == "x" else well.y + well.depth / 2
    out = []
    for ring in solid.transform(np.array(turn, float)).slice(at).to_polygons():
        out += [(p, q) for p, q in zip(ring, np.roll(ring, -1, axis=0))]
    return out


@pytest.mark.parametrize("values", STYLES)
@pytest.mark.parametrize("cell", ({}, {"bottom": "round", "slope": 12.0, "around": True}, {"bottom": "chamfer", "slope": 10.0},
                                  {"bottom": "chamfer", "slope": 15.0, "around": True}))
def test_the_edge_runs_into_the_wall_without_a_ledge(values, cell):
    plan, tray, size, well, solid = heap_tray(cell, **values)
    floor = P.slab(plan, tray)
    found = heaps.slopes(plan, tray, well, *size)
    assert [s.side for s in found] == (list(heaps.SIDES) if cell.get("around") else ["front" if values.get("lids") == "press" else "right"])
    top = floor + max(s.size for s in found) + 1.0
    for along in "xy":
        for p, q in inside_edges(solid, well, along):               # nothing level to stand on above the floor
            if floor + 0.4 < min(p[1], q[1]) and max(p[1], q[1]) < top and q[0] < p[0]:
                assert abs(q[1] - p[1]) >= 0.05 * abs(q[0] - p[0]) or abs(q[0] - p[0]) < 0.3, (p, q)


def test_a_chamfer_has_the_size_that_was_chosen():
    plan, tray, size, well, solid = heap_tray({"bottom": "chamfer", "slope": 12.0})
    one, = heaps.slopes(plan, tray, well, *size)
    assert (one.side, one.shape, one.size, one.face) == ("right", "chamfer", 12.0, size[0] - plan["wall"])
    floor, middle = P.slab(plan, tray), well.y + well.depth / 2
    for up in (5.0, 8.0, 11.5):
        cut = solid.slice(floor + up)
        xs = np.concatenate([r for r in (cut ^ type(cut).square([30, 0.2]).translate([size[0] - 30, middle])).to_polygons()])[:, 0]
        assert xs.min() == pytest.approx(size[0] - plan["wall"] - 12.0 + up, abs=0.01)


def test_the_edge_is_where_no_rail_of_the_lid_hangs_over_it():
    side = lambda cell={}, others=(), **values: [s.side for s in heaps.slopes(*(lambda p, t, size, w, _s: (p, t, w, *size))(
        *heap_tray(cell, others, **values)))]
    for cell in ({}, {"bottom": "round"}, {"bottom": "chamfer"}):
        assert side(cell) == ["right"] and side(cell, lids="press") == ["front"]
        assert side({**cell, "reach": "back"}) == ["back"]                     # as was asked for
    piles = [P.new_cell("stack", name=f"Kind {i}", shape="round", w=25.0, count=20) for i in range(2)]
    assert side({}, piles)[0] in ("left", "right")


@pytest.mark.parametrize("values", STYLES)
@pytest.mark.parametrize("cell", ({"bottom": "chamfer", "slope": 20.0}, {"bottom": "chamfer", "slope": 20.0, "around": True},
                                  {"bottom": "round", "slope": 25.0, "around": True}, {"bottom": "chamfer", "slope": 40.0, "around": True}))
def test_the_heap_still_fits_beside_its_edges(values, cell):
    pile = P.new_cell("stack", name="Gold", shape="round", w=25.0, count=20)
    for others in ((), (pile,)):
        plan, tray, size, well, solid = heap_tray(cell, others, **values)
        floor, top = P.slab(plan, tray), P.slab(plan, tray) + P.headroom(plan, tray, size[2]) - P.HEAD
        room = solids._box(well.x, well.y, floor, well.x + well.width, well.y + well.depth, top) - solid
        assert max(p.volume() for p in room.decompose()) > 1.5e5   # what the jug said, without the hollows in the edges
        assert len([p for p in solid.decompose() if p.volume() > 0]) == 1
        assert not [c.text for c in P.checks(plan) if c.level == "error"]


def test_a_large_edge_is_hollow_behind_its_skin():
    plan, tray, size, well, solid = heap_tray({"bottom": "chamfer", "slope": 16.0})
    hollow, = [p for p in solid.decompose() if p.volume() < 0]
    side = 16.0 - P.SKIN * math.sqrt(2)
    whole = side ** 2 / 2 * well.depth
    assert 0.8 * whole < -hollow.volume() <= whole + 0.01              # the slope above the foot takes a little of it
    x0, y0, z0, x1, y1, z1 = hollow.bounding_box()
    assert x1 <= size[0] - plan["wall"] + 1e-6 and z0 >= P.slab(plan, tray) - 1e-6      # neither the wall nor the floor gets thinner
    assert x0 >= size[0] - plan["wall"] - side - 1e-6 and y0 >= well.y - 1e-6 and y1 <= well.y + well.depth + 1e-6
    small = heap_tray({"bottom": "chamfer", "slope": 4.0})[-1]
    assert all(p.volume() > 0 for p in small.decompose())


def test_least_length_is_where_the_heap_just_fits():
    cell = {**P.new_cell("loose", dl=2.0), "bottom": "chamfer", "slope": 15.0}
    for around in (False, True):
        cell["around"] = around
        lengths = [P.along(cell, 40.0, across) for across in range(40, 200, 5)]
        assert lengths == sorted(lengths, reverse=True)
        for across, long in zip(range(40, 200, 5), lengths):
            assert across * long * (40.0 - P.HEAD) - P.slope_loss(cell, across, long, 40.0) == pytest.approx(P.heap_volume(cell))
    assert P.along({**cell, "slope": 40.0}, 40.0, 5.0) == math.inf
    assert P.along(P.new_cell("loose", dl=2.0), 40.0, 50.0) == pytest.approx(P.heap_volume(cell) / 39.0 / 50.0)


def test_straight_has_no_edge_and_text_keeps_clear():
    plan, tray, size, well, _ = heap_tray({"bottom": "plain"})
    assert heaps.slopes(plan, tray, well, *size) == []
    plan, tray, size, well, _ = heap_tray({"bottom": "chamfer", "slope": 10.0, "around": True, "mark": "CUBES"})
    named, left = marks.find(plan, tray, *size, P.wells(plan, tray, *size))
    assert len(named) == 1 and not left
    x0, y0, x1, y1 = next(iter(named.values())).letters.bounds()
    wall = plan["wall"] + 10.0
    assert x0 > wall and y0 > wall and x1 < size[0] - wall and y1 < size[1] - wall
