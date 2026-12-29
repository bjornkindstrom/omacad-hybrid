"""Solids of an insert's trays, lids and frames. Everything prints as it stands, without supports: walls are straight,
feet widen at 45°, notches are open at the top."""
import json
import math
from functools import lru_cache
from typing import List, NamedTuple, Optional, Tuple

import manifold3d as m3d
import numpy as np

from omacad.model.game_insert import plan as P

DENSITY = 1.24e-3           # g/mm³, PLA; walls this thin are printed solid
RIB = 0.05                  # how much a lid's ribs press against the rim


class Part(NamedTuple):
    name: str
    solid: m3d.Manifold     # standing at x, y, z = 0
    color: tuple
    at: Tuple[float, float, float]     # place in the box, with `turned` a quarter turn
    turned: bool
    is_lid: bool
    place: int


def _outline(w, d, inset, r, segments=6) -> np.ndarray:
    r = max(0.2, r)
    a0, b0, a1, b1 = inset + r, inset + r, w - inset - r, d - inset - r
    pts = []
    for cx, cy, start in ((a1, b1, 0), (a0, b1, 90), (a0, b0, 180), (a1, b0, 270)):
        for i in range(segments + 1):
            a = math.radians(start + 90.0 * i / segments)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return np.array(pts)


def _stack(w, d, rings) -> m3d.Manifold:
    """Rounded rectangles [(z, inset)] skinned from one to the next."""
    parts = []
    for (z0, i0), (z1, i1) in zip(rings, rings[1:]):
        pts = [np.column_stack([o, np.full(len(o), z)]) for z, o in (
            (z0, _outline(w, d, i0, P.RADIUS - i0)), (z1, _outline(w, d, i1, P.RADIUS - i1)))]
        parts.append(m3d.Manifold.hull_points(np.vstack(pts)))
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def _box(x0, y0, z0, x1, y1, z1) -> m3d.Manifold:
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _shell(w, d, h, wall, floor, foot) -> Tuple[m3d.Manifold, m3d.Manifold]:
    """(outside, hollow) of a tray with a foot that fits the rim of another."""
    s = wall + P.FIT
    outside = _stack(w, d, [(0, s), (foot, s), (foot + s, 0), (h, 0)])
    bend = foot + (math.sqrt(2) - 1) * wall         # keeps the slanted part as thick as the wall
    hollow = _stack(w, d, [(floor, s + wall), (bend, s + wall), (bend + s, wall), (h + 1, wall)])
    return outside, hollow


def _notch(x, half, y_in, y_out, z, top, wall) -> m3d.Manifold:
    """An opening from outside the wall (y_out) to y_in with a round end, from z and up, wider at the wall's top edge."""
    way = 1 if y_in > y_out else -1
    round_end = m3d.CrossSection.circle(half, 40).translate([x, y_in - way * half])
    lo, hi = sorted((y_out, y_in - way * half))
    opening = round_end + m3d.CrossSection.square([2 * half, hi - lo]).translate([x - half, lo])
    if z > 0:                                                   # only the wall: nothing inside is in the way
        opening = m3d.CrossSection.square([2 * half, 2 * wall + 4]).translate([x - half, min(y_out, y_out + way * (2 * wall + 4))])
    lead = min(3.0, half / 2)                                   # no sharp corners for sleeves to catch on
    y0, y1 = sorted((y_out, y_out + way * (1 + 2 * wall)))
    funnel = m3d.CrossSection([[(x - half, top - lead), (x + half, top - lead), (x + half + lead + 1, top + 1),
                                (x - half - lead - 1, top + 1)]]).extrude(y1 - y0).rotate([90, 0, 0]).translate([0, y1, 0])
    return opening.extrude(500).translate([0, 0, z]) + funnel


def _bracket(at, way, along_x, reach, play, lift, top, wall) -> m3d.Manifold:
    """A thin plate out from the wall at 45°, with the pile on its end: `reach` is how far it goes in under the pile's room,
    `play` what it fills beside the pile."""
    ends = [(0.0, lift - reach), (reach, lift), (play, lift), (play, top), (0.0, top)] if play > 0 else [
        (0.0, lift - reach), (reach, lift), (0.0, lift)]
    plate = m3d.CrossSection([ends]).extrude(wall).translate([0, 0, -wall / 2]).rotate([90, 0, 0])      # u along x, z up
    turn = (0 if way > 0 else 180) if along_x else (90 if way > 0 else -90)
    return plate.rotate([0, 0, turn]).translate([at[0], at[1], 0])


def _pile(plan, keep, cut, room, walls, need, lift, top, low, open_y, notch, closed):
    """What holds one pile: fins that take up the play around it, or brackets when it lies higher than the floor; the
    finger notch in the wall at `open_y`, and the hole in its floor.
    Only one wall is opened: with both open the tray is two halves on a thin floor."""
    wall, floor = plan["wall"], plan["floor"]
    x0, y0, x1, y1 = room
    mid_x, mid_y = (x0 + x1) / 2, (y0 + y1) / 2
    play_x, play_y = (x1 - x0 - need[0]) / 2, (y1 - y0 - need[1]) / 2
    half = min(P.NOTCH, need[0] * 0.5) / 2
    beside = max(need[0] * 0.38, half + 1.0 + wall)             # clear of the notch
    along = need[1] * 0.3
    if lift:
        for sx in (-1, 1):
            for x, way in ((walls[0], 1), (walls[2], -1)):
                play = (x0 - walls[0] if way > 0 else walls[2] - x1) + play_x
                keep.append(_bracket((x, mid_y + sx * along), way, True, play + min(8.0, need[0] / 4),
                                     play if play_x > P.FIN_FROM else 0.0, floor + lift, top, wall))
            for y, way in ((walls[1], 1), (walls[3], -1)):
                play = (y0 - walls[1] if way > 0 else walls[3] - y1) + play_y
                keep.append(_bracket((mid_x + sx * beside, y), way, False, play + min(8.0, need[1] / 4),
                                     play if play_y > P.FIN_FROM else 0.0, floor + lift, top, wall))
    else:
        if play_x > P.FIN_FROM:
            for y in (mid_y - along, mid_y + along):
                keep.append(_box(walls[0], y - wall / 2, low, x0 + play_x, y + wall / 2, top))
                keep.append(_box(x1 - play_x, y - wall / 2, low, walls[2], y + wall / 2, top))
        if play_y > P.FIN_FROM:
            for x in (mid_x - beside, mid_x + beside):
                keep.append(_box(x - wall / 2, walls[1], low, x + wall / 2, y0 + play_y, top))
                keep.append(_box(x - wall / 2, y1 - play_y, low, x + wall / 2, walls[3], top))
    if not notch:
        return
    way = 1 if open_y < mid_y else -1                           # from the open wall inwards
    edge = y0 if way > 0 else y1
    reach = min(play_y + 11.0, (y1 - y0) / 2)
    foot = P.FOOT + P.step(plan)
    z = max(foot, floor + lift - 12.0) if lift or closed else -1.0      # whole wall and floor below a lifted pile, and
    if z < top - 2.0:                                                   # above loose parts that could come up
        cut.append(_notch(mid_x, half, edge + way * reach, open_y - way, z, top=walls[4], wall=wall))
    longest = max(x0 - walls[0], walls[2] - x1, y0 - walls[1], walls[3] - y1) + max(play_x, play_y) + 8.0
    if plan["light"] and not closed and (not lift or lift > longest):      # low brackets stand on the floor
        reach = 0.0 if z > floor else reach
        deep, wide = y1 - y0 - reach - (play_y if reach else 0.0) - 14.0, (x1 - x0 if lift else need[0]) - 14.0
        if min(deep, wide) > 10.0:
            middle = edge + way * (reach + 7.0 + deep / 2)
            cut.append(m3d.CrossSection.square([wide - 6, deep - 6], True).offset(3.0, m3d.JoinType.Round, 2.0, 24)
                       .extrude(floor + 1).translate([mid_x, middle, -1]))


@lru_cache(maxsize=256)
def _tray(key: str) -> m3d.Manifold:
    plan, tray, w, d, h, closed = json.loads(key)
    wall, floor = plan["wall"], plan["floor"]
    if tray["spacer"]:
        hollow = _stack(w, d, [(-1, wall), (h + 1, wall)])
        return _stack(w, d, [(0, 0), (h, 0)]) - hollow
    own = P.tray_height(plan, tray, h)
    outside, hollow = _shell(w, d, own, wall, floor, P.FOOT)
    wells = P.wells(plan, tray, w, d, h)
    if not wells:
        return outside - hollow
    low, high = 0.0, own - P.sink(tray["lid"]) - 0.2        # inner walls end just under the foot or lid above
    keep, cut = [], []
    for a, b in zip(wells, wells[1:]):
        x = a.x + a.width
        keep.append(_box(x, 0, low, x + wall, d, high))
    y0, y1 = wall + P.step(plan), d - wall - P.step(plan)
    for i, well in enumerate(wells):
        if not well.fixed:
            r = min(8.0, (high - floor) * 0.6, (y1 - y0) / 4)       # scoop: small parts slide up to the finger
            if r > 2.0 and tray["cells"][well.cell]["kind"] == "loose":
                left, right = (x0 if i else 0.0), (x1 if i < len(wells) - 1 else w)
                block = _box(left, 0, low, right, y0 + r, floor + r)
                tube = m3d.Manifold.cylinder(right - left + 2, r, r, 48).rotate([0, 90, 0]).translate([left - 1, y0 + r, floor + r])
                keep.append(block - tube)
            continue
        x0, x1 = well.x, well.x + well.width
        into = wall / 2                                         # plates go into inner walls, not just up to them
        ends = (0.0 if i == 0 else x0 - into, w if i == len(wells) - 1 else x1 + into)
        lift = P.lift(plan, tray, h, well)
        top = min(high, floor + lift + well.h)
        for row, room in enumerate(P.pile_places(plan, well)):
            if row:                                             # the wall between two piles
                keep.append(_box(ends[0], room[1] - wall, low, ends[1], room[1], high))
            back = row == well.rows - 1 and row > 0             # the notch is in the tray's nearest wall
            far = d if row == well.rows - 1 else room[3] + into
            near = 0.0 if row == 0 else room[1] - into
            _pile(plan, keep, cut, room, (ends[0], near, ends[1], far, own), P.pile_size(plan, well), lift, top, low, d if back else 0.0,
                  well.notch, closed)
    if keep:
        hollow = hollow - m3d.Manifold.batch_boolean(keep, m3d.OpType.Add)
    solid = outside - hollow
    if tray["lid"] and d > 40.0:                                # a nail under the lid: less deep than its foot, so nothing gets out
        for x in (0.0, w):
            cut.append(m3d.Manifold.cylinder(2 * wall + 1, 9.0, 9.0, 48).rotate([0, 90, 0]).scale([1, 1, (P.sink(True) - 0.4) / 9.0])
                       .translate([x - wall - 0.5, d / 2, own]))
    if cut:
        solid = solid - m3d.Manifold.batch_boolean(cut, m3d.OpType.Add)
    return solid


@lru_cache(maxsize=128)
def _lid(w, d, wall, floor) -> m3d.Manifold:
    plan = {"wall": wall, "floor": floor}
    outside, hollow = _shell(w, d, P.lid_height(plan), wall, floor, P.LID_FOOT)
    s = wall + P.FIT
    out = P.FIT + RIB                               # ribs reach past the play and press against the rim
    ribs = []
    ends = lambda size: (12.0, size - 12.0) if size > 40.0 else (size / 2,)     # near the corners: clear of the notches
    places = [(x, y, True) for x in ends(w) for y in (s, d - s)]
    if d > 40.0:
        places += [(x, y, False) for y in ends(d) for x in (s, w - s)]
    for x, y, along_x in places:
        a, b = (3.0, out) if along_x else (out, 3.0)
        pts = [(x + sx * a * (1 if along_x else k), y + sy * b * (k if along_x else 1), z) for sx in (-1, 1)
               for sy in (-1, 1) for z, k in ((0.0, 0.1), (0.6, 1.0), (P.LID_FOOT, 1.0))]      # comes out slowly: no support
        ribs.append(m3d.Manifold.hull_points(np.array(pts)))
    return (outside + m3d.Manifold.batch_boolean(ribs, m3d.OpType.Add)) - hollow


def build(plan, placed: Optional[List[P.Placed]] = None) -> List[Part]:
    """All parts to print. A tray too small for its contents is built as an empty one, so that it still shows."""
    placed = P.settle(plan) if placed is None else placed
    short = {k: plan[k] for k in ("wall", "floor", "light")}
    out = []
    for a in placed:
        w, d, h = a.place["w"], a.place["d"], a.place["h"]
        low = P.FOOT + 2 * P.step(plan) + (P.lid_adds(plan) if a.tray["lid"] else 0.0)
        if not a.tray["spacer"] and (min(w, d) < 12.0 or h < low) or min(w, d, h) < 2.0:
            continue
        spec = {"cells": a.tray["cells"], "lid": a.tray["lid"], "spacer": a.tray["spacer"]}
        closed = P.spills_below(plan, a, placed)
        solid = _tray(json.dumps([short, spec, w, d, h, closed], sort_keys=True))
        color = tuple(a.tray["color"])
        at = (a.x0, a.y0, a.z)
        out.append(Part(a.label, solid, color, at, a.place["turned"], False, a.index))
        if a.tray["lid"]:
            up = P.tray_height(plan, a.tray, h) - P.sink(True)
            pale = tuple(c + (1 - c) * 0.45 for c in color)
            out.append(Part(f"{a.label} lid", _lid(w, d, plan["wall"], plan["floor"]), pale,
                            (a.x0, a.y0, a.z + up), a.place["turned"], True, a.index))
    return out


def in_box(part: Part) -> m3d.Manifold:
    solid = part.solid
    if part.turned:                                 # a quarter turn, back into the corner
        solid = solid.rotate([0, 0, 90])
        solid = solid.translate([-solid.bounding_box()[0], 0, 0])
    return solid.translate(list(part.at))


def grams(parts: List[Part]) -> float:
    return sum(p.solid.volume() for p in parts) * DENSITY


def on_plates(parts: List[Part], bed: float = 256.0, margin: float = 5.0, gap: float = 4.0) -> List[List[m3d.Manifold]]:
    """The parts laid out for printing, one list per build plate, each with its corner at the origin.
    Entry i of a plate is (part, solid) in the plate's own coordinates."""
    size = bed - 2 * margin
    plates = []                                     # [[(part, solid)], [[y, depth, used]]]
    turned = []
    for p in parts:
        x0, y0, _, x1, y1, _ = p.solid.bounding_box()
        solid = p.solid
        if x1 - x0 < y1 - y0:
            solid = solid.rotate([0, 0, 90])
        x0, y0, z0, x1, y1, _ = solid.bounding_box()
        turned.append((p, solid.translate([-x0, -y0, -z0]), x1 - x0, y1 - y0))
    for p, solid, w, d in sorted(turned, key=lambda t: (-t[3], -t[2])):
        for items, rows in plates + [([], [])]:
            row = next((r for r in rows if d <= r[1] + 0.01 and r[2] + w <= size + 0.01), None)
            if row is None:
                y = rows[-1][0] + rows[-1][1] + gap if rows else 0.0
                if y + d > size + 0.01 and rows:
                    continue
                row = [y, d, 0.0]
                rows.append(row)
            if not items:
                plates.append((items, rows))
            items.append((p, solid.translate([margin + row[2], margin + row[0], 0])))
            row[2] += w + gap
            break
    return [items for items, _ in plates]
