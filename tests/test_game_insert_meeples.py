"""Figures drawn as meeples: with the measured sizes, inside their compartment."""
import manifold3d as m3d
import numpy as np
import pytest

from omacad.model.game_insert import meeples, pack, solids
from omacad.model.game_insert import plan as P


def piece(**values):
    return P.new_cell("pieces", **{"count": 8, "w": 16.0, "h": 10.0, "l": 18.0, **values})


def solid(cell, *room):
    plan = P.default_plan()
    tray = P.new_tray(plan, "Pieces", [cell])
    return m3d.Manifold.compose([s for s, _color in meeples.solids(plan, tray, cell, room)])


def test_a_meeple_has_the_measured_sizes_and_is_the_same_on_both_sides():
    ring = np.array(meeples.outline())
    assert ring.min(axis=0) == pytest.approx([-0.5, -0.5]) and ring.max(axis=0) == pytest.approx([0.5, 0.5])
    assert sorted(np.round(ring[:, 0], 6)) == sorted(np.round(-ring[:, 0], 6))
    one = solid(piece(count=1), 100, 100, 100)
    x0, y0, z0, x1, y1, z1 = one.bounding_box()
    assert sorted((x1 - x0, y1 - y0, z1 - z0)) == pytest.approx([10, 16, 18], abs=1e-4)
    assert z0 == pytest.approx(0, abs=1e-6) and z1 == pytest.approx(10, abs=1e-4)          # it lies flat
    area = np.abs(np.dot(ring[:, 0], np.roll(ring[:, 1], -1)) - np.dot(ring[:, 1], np.roll(ring[:, 0], -1))) / 2
    assert one.volume() == pytest.approx(area * 16 * 18 * 10, rel=1e-4) and len(one.decompose()) == 1


@pytest.mark.parametrize("room", ((60, 40, 25), (34, 80, 12), (20, 20, 200), (200, 19, 17)))
def test_they_stay_in_the_room_and_apart(room):
    cell = piece(count=30)
    lying, all_of_them = meeples.lay(cell, *room), solid(cell, *room)
    assert lying and len(all_of_them.decompose()) == len(lying) <= 30
    x0, y0, z0, x1, y1, z1 = all_of_them.bounding_box()
    assert x0 >= -room[0] / 2 - 1e-4 and x1 <= room[0] / 2 + 1e-4 and y0 >= -room[1] / 2 - 1e-4 and y1 <= room[1] / 2 + 1e-4
    assert z0 >= -1e-4 and z1 <= room[2] + 1e-4


def test_nothing_is_drawn_where_none_fits():
    assert meeples.lay(piece(), 5, 5, 5) == [] and solid(piece(), 5, 5, 5).is_empty()


@pytest.mark.parametrize("cells", ([piece()], [piece(count=4, w=15.0, h=15.0, l=30.0), piece(count=2, w=60.0, h=5.0, l=20.0)],
                                   [piece(count=1, w=40.0, h=25.0, l=45.0)], [piece(count=40, w=8.0, h=8.0, l=8.0)]))
@pytest.mark.parametrize("lids", ("slide", "press"))
def test_they_lie_in_their_tray_without_touching_it(cells, lids):
    pytest.importorskip("PySide6")
    from omacad.ui.insert_planner.box_view import contents
    plan = {**P.default_plan(), "top": 0.0, "lids": lids}
    P.new_tray(plan, "Pieces", cells)
    assert pack.arrange(plan, 200) is None
    parts = [p for p in solids.build(plan) if p.place == 0]
    drawn = [s for s, _color, place in contents(plan, P.settle(plan)) if place == 0]
    seen, many = sum(len(s.decompose()) for s in drawn), sum(c["count"] for c in cells)
    assert seen == many or many == 40 and seen >= 20        # a heap of many lies closer than rows do: not all are drawn
    for part in parts:                                      # the lid too
        assert all((solids.in_box(part) ^ s).volume() < 0.01 for s in drawn), part.name


def test_seen_from_above_the_face_is_up():
    cell = piece()
    flat = meeples.lay(cell, 40, 40, 25, flat=True)
    assert flat and all(p.axes[2] == 2 for p in flat)
    shape = np.array(meeples.seen_from_above(cell, flat[0]))
    assert sorted(shape.max(axis=0) - shape.min(axis=0)) == pytest.approx([16, 18])


def test_each_player_has_a_colour_and_two_change_places():
    plan = {**P.default_plan(), "players": 8}
    assert P.player_colors(plan)[:8] == ["Red", "Blue", "Green", "Yellow", "Black", "White", "Purple", "Orange"]
    P.set_player_color(plan, 0, "White")
    assert P.player_colors(plan)[:6] == ["White", "Blue", "Green", "Yellow", "Black", "Red"]
    P.set_player_color(plan, 1, "Pink")
    assert P.player_colors(plan)[1] == "Pink" and len(set(P.players_rgb(plan))) == 8
    assert sorted(P.player_colors(plan)) == sorted(P.PLAYER_COLORS)
    assert P.player_colors({**plan, "player_colors": ["Nonsense", "Green"]})[:2] == ["Green", "Red"]
    assert len(P.players_rgb({**plan, "players": 20})) == 20


@pytest.mark.parametrize("players", (1, 4, 8))
def test_pieces_are_shared_out_or_the_players_own(players):
    plan = {**P.default_plan(), "players": players}
    shared = P.new_tray(plan, "All", [piece(count=16)])
    own = P.new_tray(plan, "Own", [piece(count=3)], per_player=True)
    rgb = P.players_rgb(plan)
    assert sorted(meeples.colors(plan, shared, 16)) == sorted(rgb * (16 // players))
    assert meeples.colors(plan, own, 3, players - 1) == [rgb[-1]] * 3
    assert len(set(meeples.colors(plan, shared, 3))) == min(3, players)
    pytest.importorskip("PySide6")
    from omacad.ui.insert_planner.box_view import contents
    assert pack.arrange(plan, 200) is None
    placed = P.settle(plan)
    for a in placed:
        seen = {color for _s, color, place in contents(plan, placed) if place == a.index}
        assert a.tray["spacer"] or seen == ({rgb[a.place["copy"]]} if a.tray["per_player"] else set(rgb))
