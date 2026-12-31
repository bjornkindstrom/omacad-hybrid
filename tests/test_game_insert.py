"""Board game inserts: sizes, automatic arrangement, solids, and the group in the document."""
import copy
import json
import math

import manifold3d as m3d
import numpy as np
import pytest

from omacad.model.document import Document
from omacad.model.game_insert import pack, solids
from omacad.model.game_insert import plan as P
from omacad.model.game_insert.group import export_plates


def arranged(plan):
    assert pack.arrange(plan) is None
    return plan


@pytest.fixture(params=("slide", "press"))
def dorado(request):
    """Trays that fill the box, with both kinds of lids."""
    return arranged({**P.el_dorado(), "compact": False, "lids": request.param})


def two_layers():
    """Two trays of the same size on top of each other."""
    plan = P.default_plan()
    plan.update(box=[80.0, 60.0, 60.0], top=0.0, players=2)
    tray = P.new_tray(plan, "Cubes", [P.new_cell("loose", dl=0.3)], lid=False, per_player=True)
    plan["places"] = [pack._place(tray["id"], i, i, 1, 1, 78, 58, 30, False) for i in (0, 1)]
    return plan


def tray_solid(plan, index=0):
    return next(p.solid for p in solids.build(plan) if p.place == index and not p.is_lid)


def test_el_dorado_fits_and_lies_still(dorado):
    assert P.checks(dorado) == []
    assert not P.arrange_needed(dorado)
    assert len([p for p in dorado["places"] if p["tray"] == "t1"]) == 4         # one for each player
    assert solids.grams(solids.build(dorado)) < (305 if dorado["lids"] == "slide" else 275)


def test_same_plan_gives_the_same_arrangement(dorado):
    assert arranged({**P.el_dorado(), "compact": False, "lids": dorado["lids"]})["places"] == dorado["places"]


def test_parts_are_whole_and_only_lid_ribs_touch(dorado):
    parts = solids.build(dorado)
    inside = [solids.in_box(p) for p in parts]
    lx, ly, lz = P.usable(dorado)
    for part, solid in zip(parts, inside):
        x0, y0, z0, x1, y1, z1 = solid.bounding_box()
        assert len(solid.decompose()) == 1, part.name
        assert min(x0, y0) >= -1e-6 and z0 >= -1e-6 and x1 <= lx and y1 <= ly and z1 <= lz
    for i, a in enumerate(inside):
        for j in range(i):
            shared = (a ^ inside[j]).volume()
            own_lid = parts[i].place == parts[j].place
            assert (0 < shared < 5.0) if own_lid and dorado["lids"] == "press" else shared < 1e-3, (parts[i].name, parts[j].name)


def test_every_well_holds_its_pile(dorado):
    """The cards and tokens themselves, as blocks, do not touch the plastic."""
    for a in P.settle(dorado):
        for well in (P.wells(dorado, a.tray, a.place["w"], a.place["d"], a.place["h"]) or []) if a.tray["cells"] else []:
            if well.fixed:
                assert well.width >= well.w - 1e-6 and well.depth >= well.d - 1e-6
                assert well.h <= P.headroom(dorado, a.tray, a.place["h"]) + 1e-6
    from omacad.ui.insert_planner.box_view import contents
    parts = {p.place: solids.in_box(p) for p in solids.build(dorado) if not p.is_lid}
    for block, _color, place in contents(dorado, P.settle(dorado)):
        kinds = {c["kind"] for t in dorado["trays"] if t["id"] == dorado["places"][place]["tray"] for c in t["cells"]}
        if kinds <= {"cards", "stack"}:
            assert (block ^ parts[place]).volume() < 1e-6


def test_trays_are_one_ring_not_halves_on_a_thin_floor(dorado):
    for part in solids.build(dorado):
        tall = part.solid.bounding_box()[5]
        z = 0.1
        while z < tall - 8.0:
            wide = [c for c in part.solid.slice(z).decompose() if c.area() > 15.0]      # shelves start small
            assert len(wide) == 1, (part.name, z)
            z += 1.0


def test_a_low_pile_lies_high_and_is_carried(dorado):
    a = next(a for a in P.settle(dorado) if a.label == "Player 1")
    well = P.wells(dorado, a.tray, a.place["w"], a.place["d"], a.place["h"])[0]
    up = P.lift(dorado, a.tray, a.place["h"], well)
    assert up + well.h == pytest.approx(P.headroom(dorado, a.tray, a.place["h"]) - 0.2) and up > 15
    from omacad.ui.insert_planner.box_view import contents
    tray = next(solids.in_box(p) for p in solids.build(dorado) if p.name == "Player 1")
    pile = next(b for b, _c, place in contents(dorado, P.settle(dorado)) if place == a.index)
    assert (tray ^ pile).volume() < 1e-6 and (tray ^ pile.translate([0, 0, -0.5])).volume() > 5.0


def test_no_supports_needed(dorado):
    """No face looks down flatter than 45°, except on the plate itself."""
    for part in solids.build(dorado):
        mesh = part.solid.to_mesh64()
        v = np.asarray(mesh.vert_properties)[:, :3]
        t = v[np.asarray(mesh.tri_verts, dtype=int)]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        area = np.linalg.norm(n, axis=1)
        keep = area > 1e-6
        down = n[keep, 2] / area[keep] < -math.sin(math.radians(45.5))
        above = t[keep][:, :, 2].max(axis=1) > 0.01
        assert (area[keep][down & above].sum() / 2) < 1.0, part.name       # the ribs' own tips


def test_foot_goes_into_the_rim_below():
    plan = two_layers()
    low, high = P.settle(plan)
    assert high.z == pytest.approx(30 - P.sink()) and high.held and high.nested
    plan["box"][0] = 200.0                                         # room beside: the lower one slides, the upper follows it
    assert [c.places for c in P.checks(plan) if "slide" in c.text] == [(0,)]
    parts = [solids.in_box(p) for p in solids.build(plan)]
    assert (parts[0] ^ parts[1]).volume() < 1e-6
    # pushed further than the play it meets the rim: it cannot slide off
    assert (parts[0] ^ parts[1].translate([P.FIT + 0.2, 0, 0])).volume() > 1.0
    assert (parts[0] ^ parts[1].translate([0, 0, -0.05])).volume() > 0.05       # and it does rest on it


def sliding(size=(105.5, 51.7, 23.3), n=2):
    """Trays with sliding lids on top of each other: (plan, [tray, lid, tray, lid])."""
    plan = P.default_plan()
    plan.update(box=[size[0] + 2, size[1] + 2, 90.0], top=0.0, players=n)
    tray = P.new_tray(plan, "Player", [P.new_cell("loose", dl=0.2)], lid=True, per_player=True)
    plan["places"] = [pack._place(tray["id"], i, i, 1, 1, *size, False) for i in range(n)]
    return plan, [solids.in_box(p) for p in solids.build(plan)]


@pytest.mark.parametrize("size", [(105.5, 51.7, 23.3), (70.0, 90.0, 30.0), (34.0, 34.0, 14.0)])
def test_a_lid_slides_in_snaps_and_cannot_be_lifted(size):
    _plan, (tray, lid, *_rest) = sliding(size)
    hit = lambda x=0.0, y=0.0, z=0.0: (tray ^ lid.translate([x, y, z])).volume()
    assert hit() < 1e-3 and len(lid.decompose()) == len(tray.decompose()) == 1
    assert 0.1 < hit(x=1.2) < 6.0                       # only the bumps are in the way when it is pulled
    assert max(hit(x=v) for v in (4.0, size[0] / 2, size[0] - 3)) < 6.0     # and all the way out
    assert hit(x=-1.0) > 5.0 and hit(z=1.0) > 10.0 and hit(z=-0.3) > 10.0
    assert lid.bounding_box()[5] <= tray.bounding_box()[5]


def test_the_tongues_that_lock_a_lid_are_short_and_stiff():
    """The report: the lid came off by itself. A slit of 15 mm let the tongues bend at almost no force."""
    w, d, wall = 105.5, 51.7, P.default_plan()["wall"]
    lid = solids._slide_lid(w, d, wall)
    x, y = wall + solids.SLIDE_PLAY, wall + solids.SLIDE_PLAY + solids.BROAD
    filled = lambda x0, x1, y0, y1: (lid ^ solids._box(x0, y0, 0.1, x1, y1, 0.9)).volume() / ((x1 - x0) * (y1 - y0) * 0.8)
    assert filled(x + 6, x + 17.9, y + 0.05, y + 0.95) < 1e-6           # the slit ...
    assert filled(x + 19.1, x + 22, y + 0.05, y + 0.95) == pytest.approx(1.0)      # ... ends here
    assert filled(x + 6, x + 15.9, y + 1.05, y + 1.2) == pytest.approx(1.0)        # and is no wider


@pytest.mark.parametrize("size", [(33.3, 39.8, 27.5), (105.5, 51.7, 23.3), (70.0, 90.0, 30.0)])
def test_lids_are_thick_and_bite_in_both_joints(size):
    """The report (its tray is the first): a thicker lid, and more snap both in its tray and under the foot."""
    _plan, (tray, lid, high, _lid) = sliding(size)
    w, d, _h = size
    under = lid.bounding_box()[2]
    middle = lid ^ solids._box(w / 2 - 2, d / 2 - 2, 0, w / 2 + 2, d / 2 + 2, 99)
    assert middle.bounding_box()[5] - under == pytest.approx(P.LID_PLATE) and P.LID_PLATE >= 1.5
    side = lambda m: m ^ solids._box(0, 0, 0, w, d / 2, 99)        # one of the two tongues
    bite = side(tray ^ lid.translate([0.9, 0, 0])).bounding_box()
    assert bite[4] - bite[1] > 0.5 and bite[5] - bite[2] > 1.0      # how far the tongue bends, and how high the contact is
    foot = (lid ^ high.translate([0, 0, 0.6])).bounding_box()
    assert foot[0] < w / 2 < foot[3]                                # both ends hold
    end = (lid ^ high.translate([0, 0, 0.6]) ^ solids._box(0, 0, 0, w / 2, d, 99)).bounding_box()
    assert end[3] - end[0] > 0.4                                    # was 0.25 at most


def test_the_springs_in_a_lid_are_long_enough_not_to_break():
    for d in np.arange(30.0, 200.0, 0.7):
        half, bump = solids._spring(d, 1.6)
        assert (half == bump == 0.0) if d < 36.2 else (bump >= 2.0 - 1e-9 and half - bump == pytest.approx(solids.BEND))
        assert half <= d / 2 - 1.6 - 7.5 + 1e-9 or half == 0.0      # clear of the tongues' slits


def test_a_tray_is_never_rounded_down_below_its_contents():
    """42 tiles on edge need 23.107 mm; the tray became 23.10 and was "too small"."""
    plan = P.default_plan()
    tray = P.new_tray(plan, "Tiles", [P.new_cell("stack", count=42, w=20.57878, h=15.64378, t=2.52187)])
    shapes = pack._shapes(plan, tray, 16.7)
    assert shapes and all(P.wells(plan, tray, *size) for size in shapes)


def test_plans_with_the_old_thin_walls_get_thicker_ones():
    old = {**P.default_plan(), "version": 1, "wall": 0.8, "floor": 0.6}
    new = P.renew(dict(old))
    assert (new["wall"], new["floor"], new["version"]) == (1.6, 0.8, 3)
    assert P.renew({**old, "version": 2, "wall": 1.2, "floor": 0.8})["wall"] == 1.6
    assert P.renew({**old, "version": 2})["wall"] == 0.8                # chosen when 1.2 was the standard
    assert P.renew({**old, "auto": False})["wall"] == 0.8               # placed by hand: it would no longer fit together
    assert P.renew({**old, "wall": 1.0})["wall"] == 1.0
    assert P.renew({**new, "wall": 0.8, "floor": 0.6})["wall"] == 0.8   # chosen since


def test_trays_with_sliding_lids_click_together():
    plan, (low, lid, high, _lid) = sliding()
    a, b = P.settle(plan)
    assert b.z == pytest.approx(23.3 - P.SLIDE_NEST) and b.held and b.nested
    below = low + lid
    assert (below ^ high).volume() < 1e-3 and (below ^ high.translate([0, 0, -0.05])).volume() > 1.0
    assert (lid ^ high.translate([0, 0, 0.5])).volume() > 0.2           # the lid's springs hold the foot
    assert min((below ^ high.translate(v)).volume() for v in ([0.6, 0, 0], [-0.6, 0, 0], [0, 0.6, 0], [0, -0.6, 0])) > 1.0


def test_what_stands_on_what_with_sliding_lids():
    """An open tray stands on top of a sliding lid's edge; a tray with such a lid would wedge in an open one."""
    plan, _ = sliding()
    P.new_tray(plan, "Open", [P.new_cell("loose", dl=0.2)], lid=False)
    size, player = (105.5, 51.7, 23.3), plan["trays"][0]
    player["per_player"] = False
    plan["places"] = [pack._place("t1", 0, 0, 1, 1, *size, False), pack._place("t2", 0, 1, 1, 1, *size, False)]
    up = P.settle(plan)[1]
    assert up.z == pytest.approx(23.3) and up.held
    parts = [solids.in_box(p) for p in solids.build(plan)]
    assert (parts[-1] ^ (parts[0] + parts[1])).volume() < 1e-3
    plan["places"][0]["level"], plan["places"][1]["level"] = 1, 0
    assert any("steadily" in c.text for c in P.checks(plan))
    plan, _ = sliding((60.0, 60.0, 23.3))
    assert P.settle(plan)[1].nested
    plan["places"][1]["turned"] = True                              # its grooves are not where the lid's springs are
    assert any("steadily" in c.text for c in P.checks(plan))


def test_plans_from_before_keep_their_lids():
    plan = P.el_dorado()
    assert plan["lids"] == "slide"
    del plan["lids"]
    arranged(plan)
    lid = next(p for p in solids.build(plan) if p.is_lid)
    assert lid.solid.bounding_box()[5] == pytest.approx(P.lid_height(plan), abs=0.01)


def test_plain_tray_volume():
    """A spacer is a plain frame: its volume by hand."""
    plan = P.default_plan()
    P.new_tray(plan, "Spacer", [], lid=False, spacer=True)
    plan["places"] = [pack._place("t1", 0, 0, 1, 1, 100, 50, 12, False)]
    n = 6 * 4
    corner = lambda r: 4 * r * r - n / 2 * r * r * math.sin(2 * math.pi / n)
    wall, r = plan["wall"], P.RADIUS
    expected = (100 * 50 - corner(r)) - ((100 - 2 * wall) * (50 - 2 * wall) - corner(r - wall))
    assert tray_solid(plan).volume() == pytest.approx(expected * 12, rel=1e-9)


def test_a_tray_across_rims_stands_and_one_on_a_single_rim_rocks():
    plan = two_layers()
    plan.update(box=[140.0, 60.0, 90.0], players=4)
    tid = plan["trays"][0]["id"]
    plan["places"] = [pack._place(tid, i, 0, 1 + 40.5 * i, 1, 40, 58, 30, False) for i in range(3)]
    plan["places"].append(pack._place(tid, 3, 1, 20, 1, 80, 58, 30, False))
    top = P.settle(plan)[3]
    assert top.z == pytest.approx(30) and top.held              # over the joints at 41 and 82 mm
    plan["places"][3].update(x=25, w=33.0)                      # over one joint: it would rock
    assert not P.settle(plan)[3].held
    assert any("steadily" in c.text for c in P.checks(plan))


def test_checks_name_what_is_wrong(dorado):
    plan = copy.deepcopy(dorado)
    plan["places"][0]["x"] -= 20
    assert any(c.level == "error" and "outside" in c.text for c in P.checks(plan))
    plan = copy.deepcopy(dorado)
    plan["places"][1].update({k: plan["places"][0][k] for k in ("x", "y")})
    assert any("overlap" in c.text for c in P.checks(plan))
    plan = copy.deepcopy(dorado)
    plan["top"] += 5
    assert any("too high" in c.text for c in P.checks(plan))
    plan = copy.deepcopy(dorado)
    plan["trays"][1]["cells"][0]["count"] = 500
    assert any("too small" in c.text for c in P.checks(plan))
    plan = copy.deepcopy(dorado)
    plan["trays"][2]["lid"] = False
    assert any("no lid" in c.text for c in P.checks(plan))


def test_too_much_for_the_box_is_said_and_changes_nothing(dorado):
    before = copy.deepcopy(dorado)
    dorado["trays"][1]["cells"][0]["count"] = 5000
    said = pack.arrange(dorado)
    assert said and "fit" in said
    assert dorado["places"] == before["places"]


def test_measured_pile_beats_the_kind_of_sleeve():
    cell = P.new_cell("cards", sleeve="Premium")
    assert P.card_thickness(cell) == 0.6
    cell["pile50"] = 27.0
    assert P.card_thickness(cell) == pytest.approx(0.54)
    assert P.content_size(P.new_cell("cards", w=44.0, h=68.0, sleeve="Premium"))[:2] == (47.0, 72.0)


def test_heap_by_jug_or_by_box():
    assert P.heap_volume(P.new_cell("loose", dl=1.0)) == pytest.approx(1e5 * P.AIR)
    assert P.heap_volume(P.new_cell("loose", dl=1.0, heap=[50.0, 40.0, 10.0])) == pytest.approx(2e4 * P.AIR)


def test_no_floor_holes_above_an_open_heap():
    plan = P.default_plan()
    plan.update(box=[80.0, 104.0, 60.0], top=0.0)
    P.new_tray(plan, "Cubes", [P.new_cell("loose", dl=0.5)], lid=False)
    P.new_tray(plan, "Deck", [P.new_cell("cards", count=48)])
    plan["places"] = [pack._place("t1", 0, 0, 1, 1, 78, 102, 28, False), pack._place("t2", 0, 1, 1, 1, 78, 102, 28, False)]

    def floor_area(index):
        return tray_solid(plan, index).slice(0.3).area()
    closed = floor_area(1)
    plan["trays"][0]["lid"] = True
    assert floor_area(1) < closed - 1000


@pytest.mark.parametrize("share", (0, 1, 2, 3))             # 0: as small as they can be
@pytest.mark.parametrize("seed", range(12))
def test_other_games_arrange_without_errors(seed, share):
    import random
    rng = random.Random(seed)
    plan = P.default_plan()
    plan.update(box=[rng.uniform(220, 300), rng.uniform(220, 300), rng.uniform(60, 95)], top=rng.uniform(5, 15), compact=share == 0, share=max(1, share),
                players=rng.randint(2, 5))
    P.new_tray(plan, "Player", [P.new_cell("loose", dl=rng.uniform(0.2, 0.6))], per_player=True)
    P.new_tray(plan, "Deck", [P.new_cell("cards", count=rng.randint(20, 120))])
    P.new_tray(plan, "Small deck", [P.new_cell("cards", count=rng.randint(20, 60), w=44.0, h=68.0, sleeve="Premium")])
    P.new_tray(plan, "Coins", [P.new_cell("stack", count=rng.randint(10, 60)), P.new_cell("loose", dl=0.4)])
    P.new_tray(plan, "Upright", [P.new_cell("cards", count=40, w=44.0, h=68.0, standing=True)])
    P.new_tray(plan, "Tiles", [P.new_cell("stack", count=rng.randint(4, 50), w=rng.uniform(14, 45), h=rng.uniform(14, 60),
                                          t=rng.uniform(1.5, 3))])
    if share == 3 and seed in (0, 3, 4, 8, 9, 10):                # so much in it that thirds do not do
        assert "whole height" in pack.arrange(plan)
        return
    arranged(plan)
    assert [c.text for c in P.checks(plan) if c.level == "error"] == []
    inside = [(p, solids.in_box(p)) for p in solids.build(plan)]
    for i, (p, a) in enumerate(inside):
        assert len(a.decompose()) == 1, p.name
        for q, b in inside[:i]:
            assert (a ^ b).volume() < (5.0 if p.place == q.place else 1e-3), (p.name, q.name)


def test_document_group_undo_change_and_save(dorado, tmp_path):
    from omacad.io.exporter import Exporter
    doc = Document()
    gid = doc.put_game_insert(dorado)
    count = len(doc.bodies)
    assert doc.is_game_insert_group(gid) and doc.game_insert_plan(gid) == dorado
    assert len(doc.lids) == sum(p.is_lid for p in solids.build(dorado))
    assert doc.put_game_insert(dorado, "plates", gid) == gid
    assert len(doc.bodies) == count and len(doc.object_groups) == 1
    assert all(abs(b.manifold.bounding_box()[2]) < 1e-6 for b in doc.bodies.values())      # all lie on the plate
    doc.undo()
    assert doc.game_insert_layout(gid) == "box" and len(doc.bodies) == count
    again = Document()
    Exporter.apply_dict(again, json.loads(json.dumps(Exporter.document_to_dict(doc))))
    assert again.game_insert_plan(gid) == dorado
    doc.undo()
    assert not doc.bodies and not doc.object_groups


def test_plates_hold_all_parts_apart(dorado, tmp_path):
    parts = solids.build(dorado)
    plates = solids.on_plates(parts)
    assert sum(len(p) for p in plates) == len(parts)
    for plate in plates:
        for i, (_, a) in enumerate(plate):
            x0, y0, z0, x1, y1, _ = a.bounding_box()
            assert x0 >= 18 or y0 >= 28                     # the corner where the printer cuts the filament
            assert min(x0, y0) >= 4.9 and max(x1, y1) <= 251.1 and abs(z0) < 1e-9
            assert all((a ^ b).volume() < 1e-9 for _, b in plate[:i])
    files = export_plates(dorado, tmp_path, "Dorado")
    assert [f.rsplit("/", 1)[-1] for f in files] == [f"Dorado plate {i + 1}.3mf" for i in range(len(plates))]


def test_board_piles_lie_beside_each_other_when_they_can():
    from omacad.model.game_insert import boards
    plan = P.default_plan()
    pile = lambda name, w, d, h: {"name": name, "w": w, "d": d, "h": h}
    plan.update(box=[300.0, 200.0, 70.0], boards=[pile("Map", 0, 0, 12), pile("A", 190, 140, 9), pile("B", 150, 95, 7), pile("C", 98, 149, 4)])
    boards.measure(plan)
    lying = boards.lay_out(plan)
    assert plan["top"] == 25 == boards.height(plan)                         # two small ones share a layer with nothing over it
    for i, a in enumerate(lying):
        assert a.x + a.w <= 300.01 and a.y + a.d <= 200.01
        for b in lying[:i]:
            assert a.z >= b.z + b.h - 1e-6 or b.z >= a.z + a.h - 1e-6 or a.x >= b.x + b.w or b.x >= a.x + a.w \
                or a.y >= b.y + b.d or b.y >= a.y + a.d
    assert P.usable(plan)[2] == 45 and not boards.too_large(plan)
    plan["boards"].append(pile("Huge", 310, 100, 2))
    assert boards.too_large(plan) == ["Huge"] and any("larger than the box" in c.text for c in P.checks(plan))


def test_small_trays_leave_room_and_have_no_shelves(dorado):
    small = arranged({**P.el_dorado(), "lids": dorado["lids"]})
    assert not [c for c in P.checks(small) if c.level == "error"]
    assert solids.grams(solids.build(small)) < 0.82 * solids.grams(solids.build(dorado))
    placed = P.settle(small)
    for a in placed:
        big = next((b for b in P.settle(dorado) if b.label == a.label and not b.tray["spacer"]), None)
        if big is None or a.tray["spacer"]:
            continue
        assert a.place["h"] < big.place["h"] - 9
        for well in P.wells(small, a.tray, a.place["w"], a.place["d"], a.place["h"]):
            assert P.lift(small, a.tray, a.place["h"], well) == 0
    low = solids.build(small)
    small["trays"][0]["cells"][0]["raised"] = False              # said in so many words: the bodies are the same
    assert [p.solid.volume() for p in solids.build(small)] == [p.solid.volume() for p in low]
    w, d, h = P.free_room(small, placed)
    assert w * d > 268 * 268 * 0.27 and h == P.usable(small)[2]
    small["trays"][0]["cells"][0]["raised"] = True                  # still there for the one who asks
    player = next(a for a in placed if a.label == "Player 1")
    assert P.lift(small, player.tray, player.place["h"], P.wells(small, player.tray, *(player.place[k] for k in "wdh"))[0]) > 5


def test_free_room_is_the_largest_empty_block():
    plan = two_layers()
    plan["box"] = [200.0, 100.0, 60.0]
    assert P.free_room(plan, P.settle(plan)) == (121.0, 100.0, 60.0)


def test_a_small_pile_of_boards_lies_beside_the_trays():
    plan = P.el_dorado()
    pile = lambda name, w, d, h, **k: {"name": name, "w": w, "d": d, "h": h, **k}
    plan["boards"] = [pile("Map", 0, 0, 12), pile("Strips", 220, 70, 16)]
    arranged(plan)
    assert plan["top"] == 12 and plan["boards"][1]["down"] and "down" not in plan["boards"][0]
    assert not [c.text for c in P.checks(plan) if c.level == "error"]
    a = next(a for a in P.settle(plan) if a.tray.get("pile"))
    assert (a.place["w"], a.place["d"], a.place["h"]) == (220, 70, 16) and a.z == 0
    parts = solids.build(plan)
    assert not any(p.name == "Strips" for p in parts)                        # boards are not printed
    import manifold3d as m3d
    block = m3d.Manifold.cube([a.x1 - a.x0, a.y1 - a.y0, 16]).translate([a.x0, a.y0, a.z])
    assert all((block ^ solids.in_box(p)).volume() < 1e-6 for p in parts)
    again = json.loads(json.dumps(plan))
    arranged(plan)
    assert plan["places"] == again["places"] and plan["trays"] == again["trays"]      # the same once more
    plan["boards"][1]["lies"] = "top"
    arranged(plan)
    assert plan["top"] == 28 and not any(t.get("pile") for t in plan["trays"])
    plan["boards"][1].update(lies="beside", w=260, d=260, h=45)
    assert "fit" in pack.arrange(plan)


def test_a_changed_pile_goes_back_on_top_when_placed_by_hand():
    from omacad.model.game_insert import boards
    plan = P.el_dorado()
    plan["boards"] = [{"name": "Map", "w": 0, "d": 0, "h": 12}, {"name": "Strips", "w": 220, "d": 70, "h": 16}]
    arranged(plan)
    boards.measure(plan)
    assert plan["top"] == 12
    plan["boards"][1]["h"] = 20
    boards.measure(plan)
    assert plan["top"] == 32 and not any(t.get("pile") for t in plan["trays"]) and not P.arrange_needed(plan)


def test_two_piles_share_a_layer():
    from omacad.model.game_insert import boards
    plan = P.el_dorado()
    half = lambda name, h: {"name": name, "w": 134, "d": 268, "h": h}
    plan["boards"] = [half("Left", 14), half("Right", 12)]                  # together exactly as wide as the box
    arranged(plan)
    a, b = boards.lay_out(plan)
    assert plan["top"] == 14 and a.z == b.z == 0 and abs(a.x - b.x) == 134
    plan["boards"] = [{"name": n, "w": 120, "d": 80, "h": 15} for n in ("A", "B")]      # small ones: both beside the trays
    arranged(plan)
    assert plan["top"] == 0 and all(p["down"] for p in plan["boards"])
    assert not [c.text for c in P.checks(plan) if c.level == "error"]


@pytest.mark.parametrize("room, sizes", [((268, 150), [(200, 95, 14)]), ((268, 170), [(130, 120, 14), (125, 120, 12)])])
def test_card_trays_stand_on_low_boards_beside_tall_things(room, sizes):
    plan = P.default_plan()
    plan.update(box=[*map(float, room), 46.0], top=0.0, players=1, lids="press")
    P.new_tray(plan, "Giants", [P.new_cell("pieces", count=3, w=36.0, h=36.0, l=50.0)])
    for name in "AB":
        P.new_tray(plan, f"Deck {name}", [P.new_cell("cards", name=name, count=12, w=44.0, h=68.0)])
    P.new_tray(plan, "Cubes", [P.new_cell("loose", dl=0.8)])
    plan["boards"] = [{"name": f"Boards {i}", "w": w, "d": d, "h": h, "lies": "top"} for i, (w, d, h) in enumerate(sizes)]
    assert "fit" in pack.arrange(plan)                              # not when all boards must lie on top
    for pile in plan["boards"]:
        pile["lies"] = "auto"
    arranged(plan)
    assert not [c.text for c in P.checks(plan) if c.level == "error"]
    placed = P.settle(plan)
    piles = {a.index for a in placed if a.tray.get("pile")}
    assert any(piles & set(a.below) for a in placed if not a.tray["spacer"])
    bodies = [(p.place, solids.in_box(p)) for p in solids.build(plan)]
    import manifold3d as m3d
    bodies += [(a.index, m3d.Manifold.cube([a.x1 - a.x0, a.y1 - a.y0, a.place["h"]]).translate([a.x0, a.y0, a.z]))
               for a in placed if a.index in piles]
    for i, (p, a) in enumerate(bodies):
        for q, b in bodies[:i]:
            assert (a ^ b).volume() < (5.0 if p == q else 1e-3)


def decks_in_a_low_box(**cell):
    """Two 28 mm piles of boards in a 55 mm box: 26.5 mm is left for decks that are 23 mm high in one pile."""
    plan = P.default_plan()
    plan.update(box=[267.0, 267.0, 55.0], top=0.0, players=1)
    plan["boards"] = [{"name": n, "w": 179.0, "d": 127.0, "h": 28.0, "lies": "top"} for n in ("One", "Two")]
    for name in ("Red", "Blue"):
        P.new_tray(plan, name, [P.new_cell("cards", name=name, count=50, pile50=23.0, piles=1, **cell)], lid=True)
    return plan


@pytest.mark.parametrize("lids, high", [("press", "30.6 mm high, 4.1"), ("slide", "31.7 mm high, 5.2")])
def test_a_deck_that_is_too_high_says_by_how_much_and_what_helps(lids, high):
    from omacad.model.game_insert import rescue
    plan = {**decks_in_a_low_box(), "lids": lids}
    said = pack.arrange(plan)
    assert "2 trays do not fit" in said and "26.5 mm of height under the boards" in said
    assert f"Red, Blue: {high} mm too much. What helps: no lid, or more piles." in said
    for tray in plan["trays"]:
        tray["lid"] = False                                         # just what it said
    arranged(plan)
    assert not [c.text for c in P.checks(plan) if c.level == "error"]
    for a in P.settle(plan):
        if a.tray["cells"]:
            assert len(P.wells(plan, a.tray, a.place["w"], a.place["d"], a.place["h"])) == 1       # one pile
    standing = decks_in_a_low_box(standing=True)
    said = pack.arrange(standing)
    assert "What helps: no lid and cards laid flat, or cards laid flat and more piles." in said
    texts = [w.text for w in rescue.ways(standing)]
    assert "Cards laid flat, in more piles" in texts and any(t.startswith("Cards laid flat, and no lids") for t in texts)
    assert all(c["standing"] and c["piles"] == 1 for t in standing["trays"] for c in t["cells"])   # only tried on a copy


def test_a_card_larger_than_the_box_is_not_called_too_high():
    plan = P.default_plan()
    plan.update(box=[100.0, 100.0, 60.0], top=0.0)
    P.new_tray(plan, "Huge", [P.new_cell("cards", name="Huge", count=5, w=200.0, h=120.0)])
    assert "Huge: too long or too wide for the box." in pack.arrange(plan)


def test_no_thin_flaps_beside_a_notch_or_a_label():
    """Report 20261229-213346: the notch's wide top stopped 0.3 mm short of the inside of the lid's rail."""
    plan = P.el_dorado()
    next(t for t in plan["trays"] if t["name"] == "Player")["tag"] = "Player #"
    arranged(plan)
    trays = [p for p in solids.build(plan) if p.name.startswith(("Player", "Board")) and not p.is_lid and p.pose is None]
    assert len(trays) == 5
    for part in trays:
        h = part.solid.bounding_box()[5]
        for z in (h - 0.1, h - 0.5, h - P.SEAT - 0.1, h - P.SEAT - 0.3):
            cut = part.solid.slice(z)
            thick = cut.offset(-0.19, m3d.JoinType.Miter).offset(0.19, m3d.JoinType.Miter)
            assert max((c.area() for c in (cut - thick).decompose()), default=0.0) < 0.05, (part.name, z)


@pytest.mark.parametrize("chamfer", [0.0, 0.5, 1.0, 2.5])
def test_a_chamfer_instead_of_the_foot(chamfer):
    foot = arranged(P.el_dorado())
    plan = arranged({**P.el_dorado(), "chamfer": chamfer})
    assert [c.text for c in P.checks(plan) if c.level == "error"] == []
    test_parts_are_whole_and_only_lid_ribs_touch(plan)
    test_every_well_holds_its_pile(plan)
    test_no_supports_needed(plan)
    high = lambda p: max(a["h"] for a in p["places"] if a["tray"] == "t1")
    assert high(plan) < high(foot) - 1.0                            # the contents lie lower
    tray = next(p.solid for p in solids.build(plan) if p.name == "Player 1")
    x0, _, _, x1, _, _ = tray.bounding_box()
    a0, _, a1, _ = tray.slice(0.001).bounds()
    assert (a0 - x0, x1 - a1) == pytest.approx((chamfer, chamfer), abs=0.01)


def test_trays_with_a_chamfer_stand_flat_on_each_other():
    plan, _ = sliding()
    plan["chamfer"] = 1.0
    low, high = P.settle(plan)
    assert high.z == pytest.approx(low.top) and high.held and not high.nested
    parts = [solids.in_box(p) for p in solids.build(plan)]
    assert ((parts[0] + parts[1]) ^ (parts[2] + parts[3])).volume() < 1e-3


def test_the_holes_in_the_floor_have_the_size_asked_for():
    def floor_area(share):
        plan = arranged({**P.el_dorado(), **({} if share is None else {"open": share})})
        return next(p.solid for p in solids.build(plan) if p.name == "Market").slice(0.3).area()
    whole, before = floor_area(0.0), floor_area(None)
    assert floor_area(100.0) == before < whole
    corners = (4 - math.pi) * 9.0                                   # 3 mm round corners, whatever the size
    assert (whole - floor_area(50.0) + corners) == pytest.approx((whole - before + corners) / 2, rel=0.01)
