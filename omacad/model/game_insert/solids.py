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


def _notch(x, half, y_in, y_out, z) -> m3d.Manifold:
    """An opening from outside the wall (y_out) to y_in with a round end, from z and up."""
    way = 1 if y_in > y_out else -1
    round_end = m3d.CrossSection.circle(half, 40).translate([x, y_in - way * half])
    lo, hi = sorted((y_out, y_in - way * half))
    return (round_end + m3d.CrossSection.square([2 * half, hi - lo]).translate([x - half, lo])).extrude(500).translate([0, 0, z])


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
        x0, x1 = well.x, well.x + well.width
        mid_x, mid_y = (x0 + x1) / 2, (y0 + y1) / 2
        if not well.fixed:
            r = min(8.0, (high - floor) * 0.6, (y1 - y0) / 4)       # scoop: small parts slide up to the finger
            if r > 2.0:
                left, right = (x0 if i else 0.0), (x1 if i < len(wells) - 1 else w)
                block = _box(left, 0, low, right, y0 + r, floor + r)
                tube = m3d.Manifold.cylinder(right - left + 2, r, r, 48).rotate([0, 90, 0]).translate([left - 1, y0 + r, floor + r])
                keep.append(block - tube)
            continue
        play_x, play_y = (well.width - well.w) / 2, (y1 - y0 - well.d) / 2
        top = min(high, floor + well.h)
        half = min(P.NOTCH, well.w * 0.5) / 2
        outer_left, outer_right = (0.0 if i == 0 else x0), (w if i == len(wells) - 1 else x1)
        if play_x > P.FIN_FROM:
            for y in (mid_y - well.d * 0.3, mid_y + well.d * 0.3):
                keep.append(_box(outer_left, y - wall / 2, low, x0 + play_x, y + wall / 2, top))
                keep.append(_box(x1 - play_x, y - wall / 2, low, outer_right, y + wall / 2, top))
        if play_y > P.FIN_FROM:
            off = max(well.w * 0.38, half + 1.0 + wall)
            for x in (mid_x - off, mid_x + off):
                keep.append(_box(x - wall / 2, 0, low, x + wall / 2, y0 + play_y, top))
                keep.append(_box(x - wall / 2, y1 - play_y, low, x + wall / 2, d, top))
        if well.notch:
            z = floor if closed else -1.0                        # with loose parts below, the floor stays whole
            z = P.FOOT + P.step(plan) if closed else z
            reach = min(play_y + 9.0, (y1 - y0) / 2 - 5.0)
            if not closed or z < top - 2.0:
                cut += [_notch(mid_x, half, y0 + reach, -1, z), _notch(mid_x, half, y1 - reach, d + 1, z)]
            hole_w, hole_d = well.w - 14.0, y1 - y0 - 2 * reach - 8.0
            if plan["light"] and not closed and min(hole_w, hole_d) > 10.0:
                cut.append(m3d.CrossSection.square([hole_w - 6, hole_d - 6], True).offset(3.0, m3d.JoinType.Round, 2.0, 24)
                           .extrude(floor + 2).translate([mid_x, mid_y, -1]))
    if keep:
        hollow = hollow - m3d.Manifold.batch_boolean(keep, m3d.OpType.Add)
    solid = outside - hollow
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
    for x, y, along_x in ((w / 2, s, True), (w / 2, d - s, True), (s, d / 2, False), (w - s, d / 2, False)):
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
