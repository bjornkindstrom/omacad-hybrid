"""Trays designed by hand: compartments in any order, never too small, printable; and ways out when it does not fit."""
import copy
import math

import numpy as np
import pytest

from omacad.model.game_insert import design as D
from omacad.model.game_insert import pack, rescue, solids
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner.box_view import contents


@pytest.fixture(params=("small slide", "full slide", "small press", "full press"))
def dorado(request):
    plan = {**P.el_dorado(), "compact": request.param.startswith("small"), "lids": request.param.split()[1]}
    assert pack.arrange(plan) is None
    return plan


def tray(plan, name):
    return next(t for t in plan["trays"] if t["name"] == name)


def key(plan, name):
    return next((t, D.key_of(t, i)) for t in plan["trays"] for i, c in enumerate(t["cells"]) if c["name"] == name)


def sound(plan):
    """No errors, whole bodies, no supports, and the piles lie free of the plastic."""
    assert [c.text for c in P.checks(plan) if c.level == "error"] == []
    parts = solids.build(plan)
    for part, after in zip(parts, parts[1:] + [None]):
        if part.rides:
            continue
        assert len(part.solid.decompose()) == 1, part.name
        printed = part.solid + after.solid if after is not None and after.rides else part.solid      # letters fill the strip
        mesh = printed.to_mesh64()
        t = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=int)]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        area = np.linalg.norm(n, axis=1)
        ok = area > 1e-6
        steep = (n[ok, 2] / area[ok] < -math.sin(math.radians(45.5))) & (t[ok][:, :, 2].max(axis=1) > 0.01)
        assert area[ok][steep].sum() / 2 < 1.0, part.name
    stand = {p.place: solids.in_box(p) for p in parts if not p.is_lid and p.pose is None}
    fixed = {a.index for a in P.settle(plan) if a.tray["cells"] and all(c["kind"] in ("cards", "stack") for c in a.tray["cells"])}
    for block, _color, place in contents(plan, P.settle(plan)):
        if place in fixed:
            assert (block ^ stand[place]).volume() < 0.01       # in a tight tray a card's corner may touch the round foot, 0.1 mm
    return parts


def test_a_design_of_its_own_starts_out_the_same(dorado):
    board = next(p for p in dorado["places"] if p["tray"] == tray(dorado, "Board")["id"])
    size = (board["w"], board["d"], board["h"])
    t = tray(dorado, "Board")
    before = P.wells(dorado, t, *size)
    D.start(t)
    after = P.wells(dorado, t, *size)
    assert [(w.cell, round(w.y, 1), w.rows) for w in after] == [(w.cell, round(w.y, 1), w.rows) for w in before]
    D.reset(t)
    assert "layout" not in t and P.wells(dorado, t, *size) == before


@pytest.mark.parametrize("side", D.SIDES)
def test_dock_in_another_tray(dorado, side):
    src, k = key(dorado, "Blockades")
    dst, target = key(dorado, "Expedition cards")
    now, k = D.dock(dorado, src, k, dst, target, side)
    assert now is tray(dorado, "Market") and now["lid"] and [c["name"] for c in now["cells"]] == ["Expedition cards", "Blockades"]
    assert now["layout"]["dir"] == ("x" if side in ("left", "right") else "y")
    assert (now["layout"]["parts"][0]["cell"] == k) == (side in ("left", "front"))
    assert pack.arrange(dorado) is None
    sound(dorado)


def test_counts_follow_between_one_player_and_all(dorado):
    src, k = key(dorado, "Starting cards")
    dst, target = key(dorado, "Expedition cards")
    now, k = D.dock(dorado, src, k, dst, target, "right")
    assert now["cells"][-1]["count"] == 32
    D.dock(dorado, now, k, tray(dorado, "Player"), key(dorado, "Explorers")[1], "left")
    assert next(c for c in tray(dorado, "Player")["cells"] if c["name"] == "Starting cards")["count"] == 8


def test_change_places_and_an_emptied_tray_goes_away(dorado):
    t = tray(dorado, "Player")
    (_, a), (_, b) = key(dorado, "Starting cards"), key(dorado, "Explorers")
    D.dock(dorado, t, a, t, b, "swap")
    names = {c["id"]: c["name"] for c in t["cells"]}
    assert [names[p["cell"]] for p in t["layout"]["parts"]] == ["Explorers", "Starting cards"]
    src, k = key(dorado, "Expedition cards")
    D.dock(dorado, src, k, t, None)
    assert "Market" not in [x["name"] for x in dorado["trays"]] and len(t["cells"]) == 3
    new, _ = D.dock(dorado, t, t["cells"][0]["id"], None)
    assert new is not t and new["per_player"]


def test_a_wall_stops_at_the_contents(dorado):
    t, size = tray(dorado, "Player"), (130.0, 60.0, 36.5)
    D.start(t)
    assert not D.move_wall(dorado, t, size, (), 0, 85.0)
    assert D.rooms(dorado, t, *size).walls[0].x0 == pytest.approx(85.0, abs=0.05)
    for to in (5.0, 125.0):
        assert D.move_wall(dorado, t, size, (), 0, to)
        got = D.rooms(dorado, t, *size)
        assert got is not None and got.wells[0].width >= got.wells[0].w - 0.05 and got.wells[1].width >= 27.9


def test_split_and_empty_compartments(dorado):
    t, k = key(dorado, "Cave tokens")
    new = D.split(dorado, t, k, "back")
    assert sorted(c["count"] for c in t["cells"]) == [6, 18, 18]
    empty = D.add_empty(dorado, t, new, "right")
    assert pack.arrange(dorado) is None
    sound(dorado)
    D.remove(dorado, t, empty)
    assert [c["name"] for c in t["cells"]] == ["Cave tokens", "Blockades", "Cave tokens 2"]
    m = tray(dorado, "Market")
    D.add_empty(dorado, m, D.key_of(m, 0))
    assert not any("no lid" in c.text for c in P.checks(dorado))        # nothing in it to fall out


@pytest.mark.parametrize("side", D.SIDES + ("none",))
def test_the_notch_is_where_it_was_asked_for(side):
    plan = P.default_plan()
    plan.update(box=[82.0, 106.0, 35.0], top=0.0)
    t = P.new_tray(plan, "Deck", [P.new_cell("cards", count=40)])
    D.start(t)
    t["cells"][0].update(reach=side, turn=False)
    plan["places"] = [pack._place("t1", 0, 0, 1, 1, 80, 104, 34, False)]
    solid = sound(plan)[0].solid
    wall = {"front": (40, 0.4), "back": (40, 103.6), "left": (0.4, 52), "right": (79.6, 52)}
    for name, (x, y) in wall.items():
        probe = P_box(x - 0.2, y - 0.2, 15, x + 0.2, y + 0.2, 16)
        assert ((solid ^ probe).volume() < 1e-9) == (name == side), name


def P_box(*v):
    return solids._box(*v)


def test_what_the_guide_changes_the_design_follows(dorado):
    t = tray(dorado, "Board")
    D.start(t)
    t["layout"] = {"dir": "y", "parts": t["layout"]["parts"]}
    gone = t["cells"].pop(0)
    assert D.tree(t) == {"cell": t["cells"][0]["id"]}
    t["cells"].append(P.new_cell("loose", dl=0.2))
    assert len(D.tree(t)["parts"]) == 2 and gone["id"] not in str(D.tree(t))
    assert pack.arrange(dorado) is None
    sound(dorado)


def test_least_size_and_letters_on_the_lid(dorado):
    t = tray(dorado, "Board")
    weight = solids.grams([p for p in solids.build(dorado) if p.is_lid and p.name.startswith("Board")])
    t["least"], t["label"] = [120.0, 0.0, 0.0], "Åsnor 8"
    assert pack.arrange(dorado) is None
    assert all(p["w"] >= 119.9 for p in dorado["places"] if p["tray"] == t["id"])
    lid = next(p for p in sound(dorado) if p.name == "Board lid")
    t["label"] = ""
    plain = next(p for p in solids.build(dorado) if p.name == "Board lid")
    more = lid.solid.volume() - plain.solid.volume()            # raised, or cut into a lid that a tray stands on
    assert (more < -20 if dorado["lids"] == "slide" else more > 20) and weight > 0
    assert lid.solid.bounding_box() == plain.solid.bounding_box()       # the letters stay inside, under the tray above


def test_trays_placed_by_hand_grow_and_stay(dorado):
    places = copy.deepcopy(dorado["places"])
    src, k = key(dorado, "Blockades")
    D.dock(dorado, src, k, None)
    D.fit_places(dorado)
    assert not P.arrange_needed(dorado)
    assert dorado["places"][:len(places)] == places
    m = next(p for p in dorado["places"] if p["tray"] == tray(dorado, "Market")["id"])
    tray(dorado, "Market")["cells"][0]["count"] = 70
    D.fit_places(dorado)
    assert P.wells(dorado, tray(dorado, "Market"), m["w"], m["d"], m["h"]) is not None


def test_a_full_box_gets_ways_that_do_fit(dorado):
    dorado["top"] = 44.0
    before = copy.deepcopy(dorado)
    assert pack.arrange(dorado)
    found = rescue.ways(dorado)
    assert found and dorado == before
    for way in found:
        assert not P.arrange_needed(way.plan)
        sound(way.plan)
    shared = next(w for w in found if w.text.startswith("Shared trays and no lids"))
    assert next(c for t in shared.plan["trays"] for c in t["cells"] if c["name"] == "Starting cards")["count"] == 32
    dorado["top"] = 48.0
    assert rescue.ways(dorado) == [] and rescue.no_way(dorado).startswith("Explorers are 16 mm high")


def test_bags_take_room_on_top_and_no_tray(dorado):
    t, room = tray(dorado, "Board"), P.usable(dorado)[2]
    t["bag"] = True
    assert P.usable(dorado)[2] < room - 1
    assert pack.arrange(dorado) is None
    assert not any(p.name.startswith("Board") for p in sound(dorado))


def test_an_impossible_box_is_said(dorado):
    tray(dorado, "Market")["cells"][0]["count"] = 5000
    assert rescue.ways(dorado) == [] and rescue.bulk(dorado) > 1
    assert "no insert can hold" in rescue.no_way(dorado)


@pytest.mark.parametrize("seed", range(10))
def test_any_mix_of_changes_is_printable(seed):
    import random
    rng = random.Random(seed)
    plan = P.el_dorado()
    plan["box"], plan["top"] = [300.0, 300.0, 90.0], 10.0
    P.new_tray(plan, "Coins", [P.new_cell("loose", dl=0.8)])
    for _ in range(6):
        t = rng.choice(plan["trays"])
        k = D.key_of(t, rng.randrange(len(t["cells"])))
        act = rng.random()
        if act < 0.55:
            to = rng.choice(plan["trays"])
            D.dock(plan, t, k, to, D.key_of(to, rng.randrange(len(to["cells"]))), rng.choice(D.SIDES + ("swap",)))
        elif act < 0.7:
            D.split(plan, t, k, rng.choice(D.SIDES))
        elif act < 0.8:
            D.add_empty(plan, t, k, rng.choice(D.SIDES))
        else:
            D.start(t)
            cell = rng.choice(t["cells"])
            cell["reach"] = rng.choice(D.SIDES + ("none", "auto"))
            cell["raised"], cell["hole"] = rng.choice((None, True, False)), rng.choice((None, True, False))
    said = pack.arrange(plan)
    if said:
        assert "fit" in said
        return
    sound(plan)


def test_labels_sit_in_the_sides(dorado):
    player, market = tray(dorado, "Player"), tray(dorado, "Market")
    player["tag"], market["cells"][0]["tag"] = "Spelare #", "Expedition"
    for t in (player, market):
        D.start(t)
    assert pack.arrange(dorado) is None
    assert not [c.text for c in P.checks(dorado) if "label" in c.text]
    parts = sound(dorado)
    strips = [p for p in parts if p.pose and not p.rides]
    assert sorted(p.name.split(" label ")[1] for p in strips) == ["Expedition"] + [f"Spelare {i}" for i in (1, 2, 3, 4)]
    stand = [(p, solids.in_box(p)) for p in parts]
    for p, solid in stand:
        for q, other in stand:
            if p.pose and q is not p:
                assert (solid ^ other).volume() < 1e-3, (p.name, q.name)        # it goes in without force
    placed = {a.index: a for a in P.settle(dorado)}
    for p, solid in stand:
        if p.pose and not p.rides:
            own = next(s for q, s in stand if q.place == p.place and q.pose is None and not q.is_lid)
            x0, y0, z0, x1, y1, z1 = solid.bounding_box()
            flat = x1 - x0 > y1 - y0                                            # held: outwards, sideways and down
            for move in ((0, 1, 0), (0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, -1)):
                assert (solid.translate(list(move)) ^ own).volume() > 0.5, (p.name, move, flat)
            assert (solid.translate([0, 0, 40]) ^ own).volume() < 1e-6 and placed[p.place].z <= z0


def test_letters_read_from_outside():
    """Seen from in front of the tray, the text's first letter is to the left."""
    plan = P.default_plan()
    plan.update(box=[122.0, 82.0, 40.0], top=0.0)
    t = P.new_tray(plan, "Deck", [P.new_cell("loose", dl=0.5)], lid=False)
    t["tag"], t["tag_side"] = "I.....", "front"
    D.start(t)
    plan["places"] = [pack._place("t1", 0, 0, 1, 1, 120, 80, 39, False)]
    letters = solids.in_box(next(p for p in solids.build(plan) if p.rides))
    x0, y0, z0, x1, y1, z1 = letters.bounding_box()
    tall = letters.trim_by_plane([0, 0, 1], (z0 + z1) / 2).bounding_box()       # only the I reaches up there
    assert tall[3] < (x0 + x1) / 2 and y0 < plan["wall"] + 1.2 and y1 - y0 == pytest.approx(solids.INLAY)


def test_labels_print_flat_on_a_plate_of_their_own(dorado):
    tray(dorado, "Player")["tag"] = "Player #"
    D.start(tray(dorado, "Player"))
    assert pack.arrange(dorado) is None
    plates = solids.on_plates(solids.build(dorado))
    assert all(p.pose for p, _ in plates[-1]) and not any(p.pose for plate in plates[:-1] for p, _ in plate)
    for (a, plate), (b, letters) in zip(plates[-1][::2], plates[-1][1::2]):
        assert b.rides and not a.rides
        p, q = plate.bounding_box(), letters.bounding_box()
        assert p[0] < q[0] and p[1] < q[1] and q[3] < p[3] and q[4] < p[4] and abs(p[2]) < 1e-9 and abs(q[2]) < 1e-9
        assert (plate ^ letters).volume() < 1e-6


def test_a_label_without_a_free_side_is_said(dorado):
    t = tray(dorado, "Board")
    D.start(t)
    ids = [c["id"] for c in t["cells"]]
    for _ in range(2):
        ids.append(D.add_empty(dorado, t, ids[-1], "right"))
    t["layout"] = {"dir": "x", "parts": [{"cell": ids[1]}, {"dir": "y", "parts": [{"cell": ids[2]}, {"cell": ids[0]}, {"cell": ids[3]}]},
                                         ]}
    t["cells"][0]["tag"], t["cells"][0]["tag_side"] = "Caves", "left"
    assert D.tags(t)[0].side == "right"                         # left is inside the tray
    t["cells"][0]["reach"] = "right"
    assert D.tags(t)[0].side is None
    assert pack.arrange(dorado) is None
    assert any("Caves" in c.text and "label" in c.text for c in P.checks(dorado))
