"""Solids of an insert's trays, lids and frames. Everything prints as it stands, without supports: walls are straight,
feet widen at 45°, notches are open at the top."""
import itertools
import json
import math
from functools import lru_cache
from typing import List, NamedTuple, Optional, Tuple

import manifold3d as m3d
import numpy as np

from omacad.model import build_plate
from omacad.model.game_insert import cardfile, design, heaps, marks, pieces, tokens
from omacad.model.game_insert import plan as P

DENSITY = 1.24e-3           # g/mm³, PLA; walls this thin are printed solid
SHELF = 10.0                # how far a corner shelf goes in under a pile
LETTERS = 0.6               # height of the text on a lid, three layers
SLIDE_PLAY = 0.35           # between a sliding lid and the walls beside it
EDGE = 1.95                 # width of the edge around a sliding lid
TONGUE, SLIT = 19.0, 1.0    # the tongues in a sliding lid's long sides, and the slit behind them: shorter is much stiffer
BROAD, GRIP = 5.2, 4.1      # how wide they are, less when they have to be short, and how far from the tip they are caught
BITE, STEEP = 0.8, math.tan(math.radians(62.0))     # how far the bump in the rail reaches into a tongue, and its side that holds the lid shut
STOUT, STOUT_LONG = 1.8, 15.0       # the tray's wall is at most this much thicker inside, just under the lid beside the bump, and how far
CUT_IN = 0.4                # depth of the text in a sliding lid: a tray stands on it
RAIL = 1.1                  # how far the rail that holds a sliding lid reaches in from the wall
CATCH = 5.0                 # at most half the length of the bump that holds the tray above
BEND = 7.0                  # of the spring on each side of that bump: shorter breaks
LEDGE = 2.5                 # floor that stays beside walls, notches and other holes when the floor next to a token is opened
RIB = 0.15                  # how much a lid's ribs press against the rim


class Part(NamedTuple):
    name: str
    solid: m3d.Manifold     # standing at x, y, z = 0
    color: tuple
    at: Tuple[float, float, float]     # place in the box, with `turned` a quarter turn
    turned: bool
    is_lid: bool
    place: int
    pose: Optional[tuple] = None        # 3 x 4: from how it is printed to how it sits in its tray
    deep: float = 0.0       # the tray's depth, for turning about its corner
    rides: bool = False     # printed in the same place as the part before it: the letters in a strip


class Pocket(NamedTuple):
    """A slot for a label strip in a tray's side."""
    text: str
    side: str
    at: float               # middle, along the side
    length: float           # of the strip
    z: float                # its lower edge
    height: float


STRIP, INLAY, LIP = 0.6, 0.4, 1.0       # strip thickness, how deep the letters go, how much of the wall holds the strip
PAPER, INK = (0.94, 0.93, 0.89), (0.13, 0.13, 0.15)


def _outline(w, d, inset, r, segments=6) -> np.ndarray:
    r = max(0.2, r)
    a0, b0, a1, b1 = inset + r, inset + r, w - inset - r, d - inset - r
    pts = []
    for cx, cy, start in ((a1, b1, 0), (a0, b1, 90), (a0, b0, 180), (a1, b0, 270)):
        for i in range(segments + 1):
            a = math.radians(start + 90.0 * i / segments)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return np.array(pts)


def _stack(w, d, rings, r=P.RADIUS) -> m3d.Manifold:
    """Rounded rectangles [(z, inset)] skinned from one to the next."""
    parts = []
    for (z0, i0), (z1, i1) in zip(rings, rings[1:]):
        pts = [np.column_stack([o, np.full(len(o), z)]) for z, o in (
            (z0, _outline(w, d, i0, r - i0)), (z1, _outline(w, d, i1, r - i1)))]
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


def _along_x(points, x0, x1) -> m3d.Manifold:
    """A profile (y, z) drawn out from x0 to x1."""
    return m3d.CrossSection([points], m3d.FillRule.NonZero).extrude(x1 - x0).transform(
        np.array([[0, 0, 1, x0], [1, 0, 0, 0], [0, 1, 0, 0]], dtype=float))


def _along_y(points, y0, y1) -> m3d.Manifold:
    """A profile (x, z) drawn out from y0 to y1."""
    return m3d.CrossSection([points], m3d.FillRule.NonZero).extrude(y1 - y0).transform(
        np.array([[1, 0, 0, 0], [0, 0, 1, y0], [0, 1, 0, 0]], dtype=float))


def _spring(d, wall) -> Tuple[float, float]:
    """Half the length of the springs in the ends of a sliding lid, and of the bump on each; 0, 0 when the lid is too narrow."""
    half = min(CATCH + BEND, (d - 2 * wall) / 2 - 7.5)
    return (half, half - BEND) if half >= BEND + 2.0 else (0.0, 0.0)


def tongue(wide: float, deep: float) -> Tuple[float, float]:
    """(length, width) of the tongues in a lid of wide x deep: a short one is narrower, or it would break before it bends."""
    long = min(TONGUE, max(wide * 0.4, wide - 10.0))
    return long, max(EDGE, min(deep / 2 - 5.0, BROAD * min(1.0, (long - SLIT - GRIP) / (TONGUE - SLIT - GRIP)) ** 2))


def bite(wide: float) -> float:
    """How far the bumps reach into the tongues of a lid this wide: less where they are short, or they would break."""
    long = tongue(wide, 1000.0)[0]
    return max(0.6, BITE * min(1.0, BROAD * ((long - SLIT - GRIP) / (TONGUE - SLIT - GRIP)) ** 2 / EDGE))


def _slide_shell(w, d, h, wall, floor, chamfer=None) -> Tuple[m3d.Manifold, m3d.Manifold]:
    """(outside, hollow) of a tray whose lid slides in from the right. The long sides hold the lid between a ledge and a rail,
    the right side ends under it, and the foot goes down inside the edge of the lid below, where it clicks. With a `chamfer`
    there is no foot, only that chamfer around the bottom."""
    s, foot = (wall + P.SLIDE_IN, P.SLIDE_FOOT) if chamfer is None else (chamfer, 0.0)
    seat = h - P.SEAT                                           # the lid's underside, and the top of its plate
    over = seat + P.LID_PLATE
    r = max(P.RADIUS, s + 0.45)                                 # round corners all the way down: they widen at 45° too
    rings = [(0, s + 0.25), (0.25, s), (foot, s)] if chamfer is None else [(0, s)] if s > 0 else []
    outside = _stack(w, d, rings + [(foot + s, 0), (h, 0)], r)
    catch = _spring(d, wall)[1]
    if chamfer is None and catch:
        ends = (d / 2 - catch - 0.6, d / 2 + catch + 0.6)
        groove = [(s - 1, 0.35), (s, 0.35), (s + 0.6, 0.95), (s, foot), (s - 1, foot)]
        outside -= _along_y(groove, *ends) + _along_y([(w - x, z) for x, z in groove], *ends)
    bend = foot + (math.sqrt(2) - 1) * wall
    if chamfer is None:
        low = max(bend, floor + 0.01)
        rings = [(floor, s + wall), (low, s + wall), (low + s, wall)]
    else:                                                       # the slanted part as thick as the wall, down to the floor
        rings = [(floor, wall + bend + s - floor), (bend + s, wall)] if bend + s > floor + 0.01 else [(floor, wall)]
    hollow = _stack(w, d, rings + [(h + 1, wall)], r)
    ledge = [(wall - 0.3, seat - 1.75), (wall + 1.05, seat - 0.4), (wall + 1.05, seat), (wall - 0.3, seat)]
    rail = [(wall - 0.3, over - 1.0), (wall + RAIL, over + 0.4), (wall + RAIL, h + 2), (wall - 0.3, h + 2)]
    at, tip = wall + 4.35, wall + SLIDE_PLAY + bite(w - wall - SLIDE_PLAY - 0.1)     # the bump the lid snaps past: easy in, steep on the way out
    rise = tip - 0.12 - (wall - 0.3)
    bump = m3d.Manifold.hull_points(np.array([(x, y, z) for z in (seat - 0.1, over) for x, y in (
        (at - 0.12 - rise / STEEP, wall - 0.3), (at + 0.12 + rise, wall - 0.3), (at + 0.12, tip - 0.12), (at, tip), (at - 0.12, tip - 0.12))]))
    more = min(STOUT, wall + 0.2)                               # clear of the contents, and 45° under it: no supports
    stout = [(wall - 0.3, seat - 2.7 - more), (wall + more, seat - 2.4), (wall + more, seat), (wall - 0.3, seat)]
    front = _along_x(ledge, 0, w) + _along_x(rail, 0, w) + bump + _along_x(stout, 0, STOUT_LONG)
    hollow -= front + front.mirror([0, 1, 0]).translate([0, d, 0])
    way = [(wall, seat), (wall, over - 0.7), (wall + RAIL, over + 0.4), (wall + RAIL, h + 1)]
    way = way + [(d - y, z) for y, z in reversed(way)]          # out through the right side
    return outside, hollow + _along_x(way[::-1], w - r, w + 1)


def _notch(x, half, y_in, y_out, z, top, wall, lip=3.0) -> m3d.Manifold:
    """An opening from outside the wall (y_out) to y_in with a round end, from z and up, wider at the wall's top edge: there
    it also goes through the ledge and the rail of a sliding lid."""
    way = 1 if y_in > y_out else -1
    round_end = m3d.CrossSection.circle(half, 40).translate([x, y_in - way * half])
    lo, hi = sorted((y_out, y_in - way * half))
    opening = round_end + m3d.CrossSection.square([2 * half, hi - lo]).translate([x - half, lo])
    if z > 0:                                                   # only the wall: nothing inside is in the way
        opening = m3d.CrossSection.square([2 * half, 2 * wall + 4]).translate([x - half, min(y_out, y_out + way * (2 * wall + 4))])
    lead = min(3.0, half / 2, lip)                                   # no sharp corners for sleeves to catch on
    y0, y1 = sorted((y_out, y_out + way * (1 + max(2 * wall, wall + RAIL + 0.1))))
    funnel = m3d.CrossSection([[(x - half, top - lead), (x + half, top - lead), (x + half + lead + 1, top + 1),
                                (x - half - lead - 1, top + 1)]]).extrude(y1 - y0).rotate([90, 0, 0]).translate([0, y1, 0])
    return opening.extrude(500).translate([0, 0, z]) + funnel


def _shelf(corner, ways, gaps, under, z) -> Tuple[m3d.Manifold, float]:
    """(solid, height) of a shelf in a corner with its flat top at z, growing out of both walls at 45° or steeper: `gaps` are
    from the walls to the pile, `under` how far it goes in under the pile's corner."""
    gx, gy = gaps
    tall = max(gx + under, gy + under, (gx + gy + under) / math.sqrt(2))
    top = [(0, 0), (gx + under, 0), (gx + under, gy), (gx, gy + under), (0, gy + under)]
    pts = [(corner[0] + ways[0] * x, corner[1] + ways[1] * y, z) for x, y in top] + [(corner[0], corner[1], z - tall)]
    return m3d.Manifold.hull_points(np.array(pts)), tall


def _text(text, room) -> m3d.CrossSection:
    """The text as large as `room` allows, with its middle at 0, 0."""
    from omacad.model import text_layout
    shape = text_layout.layout(text=text, bold=True, h_align="center", box=room)
    rings = [np.asarray(g.coords)[:-1, :2].tolist() for part in getattr(shape, "geoms", [shape]) if not part.is_empty
             for g in (part.exterior, *part.interiors)]
    out = m3d.CrossSection(rings, m3d.FillRule.EvenOdd) if rings else m3d.CrossSection()
    x0, y0, x1, y1 = out.bounds() if rings else (0, 0, 0, 0)
    return out.translate([-(x0 + x1) / 2, -(y0 + y1) / 2])


def _pockets(plan, tray, w, d, h, number=1) -> Tuple[List[Pocket], List[str]]:
    """(slots, texts that found no room). A # in the text becomes the player's number."""
    if not (tray.get("tag") or any(c.get("tag") for c in tray["cells"])):
        return [], []
    got = design.rooms(plan, tray, w, d, h)
    sliding = P.slides(plan, tray)
    top = h - P.SEAT - 0.4 if sliding else P.tray_height(plan, tray, h) - P.sink(tray["lid"]) - 0.2
    z = max(P.foot_top(plan, tray) + 0.3, top - 13.0)
    out, left = [], []
    for tag in design.tags(tray):
        text = tag.text.replace("#", str(number))
        size = w if tag.side in ("front", "back") else d
        edge = 17.0 if tray["lid"] else 6.0                 # clear of the lid's ribs
        lo, hi = edge, size - edge
        if got and tag.cell is not None:
            mine = [x for x in got.wells if design.key_of(tray, x.cell) == tag.cell]
            a, b = ((min(x.x for x in mine), max(x.x + x.width for x in mine)) if tag.side in ("front", "back") else
                    (min(x.y for x in mine), max(x.y + x.depth for x in mine)))
            lo, hi = max(lo, a), min(hi, b)
        room = hi - lo - 0.5 - 2 * plan["wall"]
        if sliding and tag.side in ("front", "back"):           # the strip goes in through the lid's rail: leave most of it
            room = min(room, size * 0.45)
        if tag.side is None or room < 16.0 or top - z < 7.0:
            left.append(tag.text)
            continue
        high = top - z - 0.2
        x0, _, x1, _ = _text(text, (400.0, high - LIP - 2.4)).bounds()
        out.append(Pocket(text, tag.side, round((lo + hi) / 2, 3), round(min(room, max(16.0, x1 - x0 + 2 * LIP + 5.0)), 2), z, high))
    return out, left


def homeless(plan, tray, w, d, h) -> List[str]:
    return _pockets(plan, tray, w, d, h)[1]


def _onto(side, at, w, d) -> np.ndarray:
    """From a side's own frame (along it, inwards, up) to the tray's."""
    turn, x, y = {"front": (0, at, 0.0), "right": (90, w, at), "back": (180, at, d), "left": (-90, 0.0, at)}[side]
    c, s = round(math.cos(math.radians(turn))), round(math.sin(math.radians(turn)))
    return np.array([[c, -s, 0, x], [s, c, 0, y], [0, 0, 1, 0]], dtype=float)


def _pocket(p: Pocket, w, d, wall, high, top) -> Tuple[m3d.Manifold, m3d.Manifold, m3d.Manifold]:
    """(the slot's walls, the slot, the window in front of it). The back wall grows out of the side at 45°, and the strip goes in
    from above: a lid or the tray above keeps it there."""
    deep, half, low = 2 * wall + design.SLOT, p.length / 2 + 0.25, p.z - 1.0
    body = m3d.CrossSection([[(0.4, low - deep + 0.4), (deep, low), (deep, high), (0.4, high)]])     # inwards, up
    body = body.extrude(2 * (half + wall)).transform(np.array([[0, 0, 1, -half - wall], [1, 0, 0, 0], [0, 1, 0, 0]], dtype=float))
    slot = _box(-half, wall, p.z, half, wall + design.SLOT, top + 1)
    slot += _box(-half, wall, high, half, wall + RAIL + 0.1, top + 1)       # all of a lid's rail, not a thin sheet left of it
    window = _box(LIP - p.length / 2, -1, p.z + LIP, p.length / 2 - LIP, wall + 0.1, top + 1)
    to = _onto(p.side, p.at, w, d)
    return tuple(m.transform(to) for m in (body, slot, window))


@lru_cache(maxsize=256)
def _strip(text, length, height) -> Tuple[m3d.Manifold, m3d.Manifold]:
    """(strip, its letters), with the front down on the plate, where it gets smooth."""
    plate = m3d.CrossSection.square([length, height], True).extrude(STRIP).translate([0, 0, 0])
    letters = _text(text, (length - 2 * LIP - 3.0, height - LIP - 2.4)).mirror([1, 0]).translate([0, LIP / 2]).extrude(INLAY)
    return plate - letters, letters


def _cradle(own, room, walls, need, lift, top, low, floor, wall):
    """(solid, the pocket from above, height of its shelf): a thin wall in the token's own shape, tied to the walls around it.
    Corners too small to print empty are filled. A pile that lies higher than the floor rests on a shelf around the inside."""
    x, y = (room[0] + room[2]) / 2, (room[1] + room[3]) / 2
    square = lambda x0, y0, x1, y1: m3d.CrossSection.square([x1 - x0, y1 - y0]).translate([x0, y0])
    grown = lambda s, by: s.offset(by, m3d.JoinType.Round, 2.0, 48)
    own = own ^ m3d.CrossSection.square(list(need), True)
    pocket = own.translate([x, y])
    empty = grown(grown(square(*room) - grown(pocket, wall), -1.2), 1.2)
    tie = wall / 2
    ties = square(walls[0], y - tie, walls[2], y + tie) + square(x - tie, walls[1], x + tie, walls[3])
    solid = ((square(*walls[:4]) - empty + ties) - pocket).extrude(top - low).translate([0, 0, low])
    under = min(6.0, min(need) / 4) if lift else 0.0
    if lift:
        up, wide = floor + lift, grown(own, 0.1)
        slope = wide.extrude(under, scale_top=[1 - 2 * under / min(need)] * 2).translate([x, y, up - under])
        shelf = wide.extrude(up - low - 0.001).translate([x, y, low]) - slope
        solid += shelf - wide.extrude(max(0.01, up - under - low)).translate([x, y, low])
    return solid, pocket, under


def _steps(hold, steps, low, wall) -> List[m3d.Manifold]:
    """What the larger tokens of a pile rest on where smaller ones lie under them: a wall around the hole for those, tied to the walls
    outside it. Around 0, 0, from `low` up."""
    grown = lambda s, by: s.offset(by, m3d.JoinType.Round, 2.0, 48)
    out = []
    for (hole, z), above in zip(steps, [h for h, _ in steps[1:]] + [hold]):
        if (above - hole).area() < 0.01:
            continue
        around = grown(above, 0.05)                             # into the wall outside, not just up to it
        empty = grown(grown(above - grown(hole, wall), -1.2), 1.2)
        ties = m3d.CrossSection.square([wall, 1000.0], True) + m3d.CrossSection.square([1000.0, wall], True)
        out.append((around - (empty - ties) - hole).extrude(z - low))
    return out


def _pile(plan, keep, cut, room, walls, need, lift, top, low, open_y, notch, closed, hole, floor, foot, hold=None, spare=None, play=P.CARD_PLAY, sill=None, wide=None, steps=()):
    """What holds one pile: fins that take up the play around it, and corner shelves when it lies higher than the floor; the
    finger notch in the wall at `open_y`, and the hole in its floor.
    Only one wall is opened: with both open the tray is two halves on a thin floor. `hold`: a hole in the token's own shape around 0, 0. `spare` is
    floor that stays: there is text in it. `wide`: of the notch. `steps`: narrower holes below that one, [(hole, height of the step above it)]."""
    wall, share = plan["wall"], plan.get("open", 100.0)
    x0, y0, x1, y1 = room
    mid_x, mid_y = (x0 + x1) / 2, (y0 + y1) / 2
    play_x, play_y = (x1 - x0 - need[0]) / 2, (y1 - y0 - need[1]) / 2
    half = (wide or P.opening(need[0], play)) / 2                         # no lower than `sill`, for tokens on edge
    beside = max(need[0] * 0.38, half + 1.0 + wall)             # clear of the notch
    along = need[1] * 0.3
    tall, within = 0.0, None
    if hold is not None:
        solid, pocket, tall = _cradle(hold, room, walls, need, lift, top, low, floor, wall)
        keep.append(solid)
        keep += [s.translate([mid_x, mid_y, low]) for s in _steps(hold, steps, low, wall)]
        hold = steps[0][0] if steps else hold                   # the lowest kind: how far in the finger must come
        pocket = hold.translate([mid_x, mid_y]) if steps else pocket
        within = pocket.offset(-5.0, m3d.JoinType.Round, 2.0, 48)
    elif lift:
        under = min(SHELF, need[0] / 4, need[1] / 4, max(P.LIP + play / 2, need[0] / 2 - half))            # clear of the notch
        for x, wx, gx in ((walls[0], 1, x0 - walls[0] + play_x), (walls[2], -1, walls[2] - x1 + play_x)):
            for y, wy, gy in ((walls[1], 1, y0 - walls[1] + play_y), (walls[3], -1, walls[3] - y1 + play_y)):
                shelf, high = _shelf((x, y), (wx, wy), (gx, gy), under, floor + lift)
                keep.append(shelf)
                tall = max(tall, high)
                px, py = x + wx * (gx + under / 2), y + wy * (gy + under / 2)       # fins stand on the shelf
                if play_x > P.FIN_FROM:
                    keep.append(_box(min(x, x + wx * gx), py - wall / 2, floor + lift - 0.5, max(x, x + wx * gx), py + wall / 2, top))
                if play_y > P.FIN_FROM:
                    keep.append(_box(px - wall / 2, min(y, y + wy * gy), floor + lift - 0.5, px + wall / 2, max(y, y + wy * gy), top))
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
        if hole and not closed and (not lift or lift > tall):
            _floor_hole(cut, mid_x, mid_y, (x1 - x0 if lift else need[0]) - 14.0, (y1 - y0 if lift else need[1]) - 14.0, floor, share, within, spare)
        return
    way = 1 if open_y < mid_y else -1                           # from the open wall inwards
    edge = y0 if way > 0 else y1
    dent = tokens.dent(hold, *need, half, way < 0) if hold is not None else 0.0
    reach = min(play_y + dent + 11.0, (y1 - y0) / 2)
    z = max(foot, floor + lift - 12.0) if lift or closed else -1.0
    z = z if sill is None else max(z, sill)                             # whole wall and floor below a lifted pile, and
    if z < top - 2.0:                                                   # above loose parts that could come up
        cut.append(_notch(mid_x, half, edge + way * reach, open_y - way, z, walls[4], wall, need[0] / 2 - half))
    if hole and not closed and (not lift or lift > tall):         # low shelves stand on the floor
        reach = 0.0 if z > floor else reach
        deep, wide = y1 - y0 - reach - (play_y if reach else 0.0) - 14.0, (x1 - x0 if lift else need[0]) - 14.0
        _floor_hole(cut, mid_x, edge + way * (reach + 7.0 + deep / 2), wide, deep, floor, share, within, spare)


def _floor_hole(cut, x, y, wide, deep, floor, share=100.0, within=None, spare=None):
    """A hole of `share` percent of wide x deep, no larger than `within` and beside `spare`, when that is worth making."""
    wide, deep = (size * math.sqrt(share / 100.0) for size in (wide, deep))
    if min(deep, wide) > 10.0:
        shape = m3d.CrossSection.square([wide - 6, deep - 6], True).offset(3.0, m3d.JoinType.Round, 2.0, 24).translate([x, y])
        shape = shape if within is None else shape ^ within
        if spare is not None:                                   # what is left beside the text, without narrow strips
            shape = (shape - spare).offset(-3.0, m3d.JoinType.Round, 2.0, 24).offset(3.0, m3d.JoinType.Round, 2.0, 24)
        if not shape.is_empty():
            cut.append(shape.extrude(floor + 1).translate([0, 0, -1]))


def _spare_floor(bare, floor, held, share) -> m3d.CrossSection:
    """Holes in the floor beside tokens in holes of their own shape, where nothing lies. `bare` is the floor between the walls,
    `floor` what is left of it after the other holes, `held` [(compartment, its tokens' holes with the walls around them)]."""
    grown = lambda s, by: s.offset(by, m3d.JoinType.Round, 2.0, 24)
    free = grown(bare, -LEDGE) ^ grown(floor, -LEDGE)
    out = m3d.CrossSection()
    for room, taken in held:
        for spot in grown(grown((free ^ room) - grown(taken, LEDGE), -2.0), 2.0).decompose():      # no narrow strips
            if share < 100.0:
                x0, y0, x1, y1 = spot.bounds()
                x, y, k = (x0 + x1) / 2, (y0 + y1) / 2, math.sqrt(share / 100.0)
                spot ^= spot.translate([-x, -y]).scale([k, k]).translate([x, y])
            out += spot
    return out.simplify(0.005)


def _slope(one: heaps.Slope, ends, low, floor) -> m3d.Manifold:
    """A rounded or slanted edge along one side of a compartment. `ends` along the wall."""
    (a, b), r = ends, one.size
    if one.shape == "round":
        solid = _box(a, -0.4, low, b, r, floor + r)
        solid -= m3d.Manifold.cylinder(b - a + 2, r, r, 48).rotate([0, 90, 0]).translate([a - 1, r, floor + r])
    else:
        solid = _along_x([(-0.4, low), (r, low), (r, floor), (0, floor + r), (-0.4, floor + r)], a, b)
    return _placed(solid, one)


def _placed(solid, one: heaps.Slope) -> m3d.Manifold:
    """From along x with the wall at y = 0 to the side where the edge is."""
    if one.side in ("back", "right"):
        solid = solid.mirror([0, 1, 0])
    if one.side in ("left", "right"):
        solid = solid.mirror([1, -1, 0])                    # x and y change places
    return solid.translate([one.face, 0, 0] if one.side in ("left", "right") else [0, one.face, 0])


@lru_cache(maxsize=256)
def _tray(key: str) -> m3d.Manifold:
    plan, tray, w, d, h, closed, pockets = json.loads(key)
    wall, floor, sliding = plan["wall"], P.slab(plan, tray), P.slides(plan, tray)
    if tray["spacer"]:
        hollow = _stack(w, d, [(-1, wall), (h + 1, wall)])
        return _stack(w, d, [(0, 0), (h, 0)]) - hollow
    own = P.tray_height(plan, tray, h)
    outside, hollow = _slide_shell(w, d, h, wall, floor, plan.get("chamfer")) if sliding else _shell(w, d, own, wall, floor, P.FOOT)
    got = design.rooms(plan, tray, w, d, h)
    if not got or not got.wells:
        return outside - hollow
    low, high = 0.0, own - P.SEAT - 0.4 if sliding else own - P.sink(tray["lid"]) - 0.2        # inner walls end just under the foot or lid above
    s, into = wall + P.step(plan) + design.SLOT, wall / 2           # plates go into inner walls, not just up to them
    to_x = lambda lo, hi: (0.0 if lo <= s else lo - into, w if hi >= w - s else hi + into)
    to_y = lambda lo, hi: (0.0 if lo <= s else lo - into, d if hi >= d - s else hi + into)
    keep, cut, held = [], [], []
    named, _ = marks.find(plan, tray, w, d, h, got.wells)
    for a in got.walls:
        (x0, x1), (y0, y1) = ((a.x0, a.x1), to_y(a.y0, a.y1)) if a.y1 - a.y0 > a.x1 - a.x0 else (to_x(a.x0, a.x1), (a.y0, a.y1))
        keep.append(_box(x0, y0, low, x1, y1, high))
    nth = cardfile.order(tray, got.wells)
    for number, well in enumerate(got.wells):
        cell = tray["cells"][well.cell]
        sides = design.reach(plan, tray, well, w, d)
        xs, ys = to_x(well.x, well.x + well.width), to_y(well.y, well.y + well.depth)
        if not well.fixed:
            for one in heaps.slopes(plan, tray, well, w, d, h):
                across = one.side in ("left", "right")
                keep.append(_slope(one, ys if across else xs, low, floor))
                side = P.slope_void(one.shape, one.size)
                if side:                                        # hollow behind its skin, between the walls
                    ends = (well.y, well.y + well.depth) if across else (well.x, well.x + well.width)
                    cut.append(_placed(_along_x([(0.0, floor), (side, floor), (0.0, floor + side)], *ends), one) ^ hollow)
            continue
        lift = P.lift(plan, tray, h, well)
        rest = P.base(plan, tray)
        if cardfile.is_filed(cell):
            solid_floor = closed or not (plan["light"] if cell.get("hole") is None else cell["hole"])
            more, less = cardfile.build(plan, tray, well, h, (xs[0], ys[0], xs[1], ys[1]), low, rest, floor, solid_floor, plan.get("open", 100.0))
            keep += more
            cut += less
            continue
        lift += rest - floor if lift else 0.0
        top = min(high, max(rest, floor + lift) + well.h)
        hole = plan["light"] if cell.get("hole") is None else cell["hole"]
        sloped = cell.get("way") == "two" and cell.get("sloped") and nth[number] == 0 and sides[0] in ("front", "back")
        hole = hole and not sloped
        taken = m3d.CrossSection()
        for row, room in enumerate(P.pile_places(plan, well)):
            if row:                                             # the wall between two piles
                keep.append(_box(xs[0], room[1] - wall, low, xs[1], room[1], high))
            walls = (xs[0], ys[0] if row == 0 else room[1] - into, xs[1], ys[1] if row == well.rows - 1 else room[3] + into)
            side, need, middle = sides[row], P.pile_size(plan, well), [(room[0] + room[2]) / 2, (room[1] + room[3]) / 2]
            across = side in ("left", "right")
            if across:                                          # as if it were taken from the front, then x and y change places
                room, walls, need = (room[1], room[0], room[3], room[2]), (walls[1], walls[0], walls[3], walls[2]), need[::-1]
            back = side in ("back", "right")
            open_y = walls[3] if back else walls[1]
            if side and open_y not in (0.0, w if across else d):    # an inner wall: through it and no further
                open_y = room[3] + wall - 0.9 if back else room[1] - wall + 0.9
            more, less, mark = [], [], named.get((number, row))
            *under, hold = tokens.holes(cell, *P.pile_size(plan, well)) if tokens.is_cradled(cell) else (None,)
            up = itertools.accumulate(n * c["t"] for n, c in zip(P.per_pile(cell, well.h - P.HEAD), P.layers(cell))) if under else ()
            steps = [(h.mirror([1, -1]) if across else h, rest + z) for h, z in zip(under, up)]
            if hold is not None:
                taken += hold.translate(middle).offset(wall, m3d.JoinType.Round, 2.0, 24)
                hold = hold.mirror([1, -1]) if across else hold
            spare = mark and (mark.band.mirror([1, -1]) if across else mark.band)
            _pile(plan, more, less, room, (*walls, own), need, lift, top, low, open_y, side is not None, closed, hole,
                  floor, P.foot_top(plan, tray), hold, spare, P.play_of(cell),
                  rest + min(P.content_size(cell)[:2]) * 0.45 if P.on_edge(cell) else None,
                  design.opening_at(plan, cell, well, side) if side and cell.get("over") else None, steps)
            if sloped:
                deep = need[1]
                front, on = (middle[0] if across else middle[1]) + (deep / 2 if back else -deep / 2), middle[1] if across else middle[0]
                more += cardfile.slope(cell, on, need, front, -1 if back else 1, rest, low)
            keep += [m.mirror([1, -1, 0]) for m in more] if across else more
            cut += [m.mirror([1, -1, 0]) for m in less] if across else less
        if hole and not closed and not taken.is_empty():
            held.append((m3d.CrossSection.square([well.width, well.depth]).translate([well.x, well.y]), taken))
    cut += [m.letters.extrude(marks.DEPTH + 0.05).translate([0, 0, floor - marks.DEPTH]) for m in named.values()]
    slots = []
    for p in pockets:
        body, slot, window = _pocket(Pocket(*p), w, d, wall, high, own)
        keep.append(body)
        slots += [slot, window]
    if keep:
        hollow = hollow - m3d.Manifold.batch_boolean(keep, m3d.OpType.Add)
    solid = outside - hollow
    if tray["lid"] and not sliding and d > 40.0:                                # a nail under the lid: less deep than its foot, so nothing gets out
        for x in (0.0, w):
            cut.append(m3d.Manifold.cylinder(2 * wall + 1, 9.0, 9.0, 48).rotate([0, 90, 0]).scale([1, 1, (P.sink(True) - 0.4) / 9.0])
                       .translate([x - wall - 0.5, d / 2, own]))
    if cut or slots:
        solid = solid - m3d.Manifold.batch_boolean(cut + slots, m3d.OpType.Add)
    if held:
        holes = _spare_floor(hollow.slice(floor + 0.05), solid.slice(floor / 2), held, plan.get("open", 100.0))
        solid = solid if holes.is_empty() else solid - holes.extrude(floor + 1).translate([0, 0, -1])
    if tray.get("layout") and not closed and len(solid.slice(P.foot_top(plan, tray) + plan["wall"] + design.SLOT + 0.5).decompose()) > 1:
        return _tray(json.dumps([plan, tray, w, d, h, True, pockets], sort_keys=True))       # notches that would leave loose halves end higher
    return solid


def _label(text, w, d) -> m3d.CrossSection:
    """The text as large as the lid allows, along its longer side."""
    return _text(text, (max(w, d) * 0.8, min(12.0, min(w, d) * 0.4))).rotate(90.0 if d > w else 0.0).translate([w / 2, d / 2])


@lru_cache(maxsize=128)
def _lid(w, d, wall, floor, label="") -> m3d.Manifold:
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
        a, b = (1.0, out) if along_x else (out, 1.0)            # narrow: they give way where the print is a little large
        pts = [(x + sx * a * (1 if along_x else k), y + sy * b * (k if along_x else 1), z) for sx in (-1, 1)
               for sy in (-1, 1) for z, k in ((0.0, 0.1), (0.6, 1.0), (P.LID_FOOT, 1.0))]      # comes out slowly: no support
        ribs.append(m3d.Manifold.hull_points(np.array(pts)))
    lid = (outside + m3d.Manifold.batch_boolean(ribs, m3d.OpType.Add)) - hollow
    text = _label(label, w, d) if label.strip() else None
    return lid + text.extrude(LETTERS + 0.1).translate([0, 0, floor - 0.1]) if text is not None else lid


@lru_cache(maxsize=128)
def _slide_lid(w, d, wall, label="", clicks=True) -> m3d.Manifold:
    """A lid that slides in under the rails, where it lies in its tray's x and y. Two tongues snap past the bumps in the rails, and
    the ends are springs that hold the foot of the tray above; without a foot (`clicks`) they are left out."""
    side = wall + SLIDE_PLAY
    wide, deep, end = w - side - 0.1, d - 2 * side, wall + 2.2
    ring = lambda inset, z: np.column_stack([_outline(wide, deep - 2 * inset, 0.0, 2.0 - inset) + [0, inset], np.full(28, z)])
    lid = m3d.Manifold.hull_points(np.vstack([ring(0.0, 0.0), ring(0.0, P.LID_PLATE - 0.5), ring(1.1, P.LID_PLATE + 0.6)]))
    lid += m3d.Manifold.hull_points(np.vstack([ring(1.1, P.LID_PLATE + 0.5), ring(1.1, P.SEAT - 0.1)]))
    cut = [_box(EDGE, EDGE, P.LID_PLATE, wide - end, deep - EDGE, 9)]
    long, broad = tongue(wide, deep)
    deeper = bite(wide) + 0.15                                  # the room for the bump
    back = (deeper + 0.3) / STEEP
    for m in (_box(-1, broad, -1, long - SLIT, broad + SLIT, 9),
              m3d.Manifold.cylinder(10, SLIT, SLIT, 48).translate([long - SLIT, broad + SLIT, -1]),     # round: a sharp corner is where it would crack
              m3d.CrossSection([[(3.82 - back, -1), (4.4 + deeper, -1), (4.4 + deeper, -0.3), (4.1, deeper), (3.82, deeper), (3.82 - back, -0.3)]])
              .extrude(P.LID_PLATE + 0.75)
              .translate([0, 0, -0.1])):
        cut += [m, m.mirror([0, 1, 0]).translate([0, deep, 0])]
    (half, bump), mid, keep = _spring(d, wall) if clicks else (0.0, 0.0), deep / 2, []
    if half:
        cut += [_box(-1, mid - half + 0.5, -1, 0.75, mid + half - 0.5, 9), _box(EDGE, mid - half, -1, EDGE + 1, mid + half, 9),
                _box(wide - end - 1, mid - half, -1, wide - end, mid + half, 9),
                _box(wide - end + 1.2, mid - half + 0.1, -1, wide - end + 2, mid + half - 0.1, 9)]      # a nail pulls here
        catch = [(EDGE - 0.3, P.LID_PLATE - 0.05), (EDGE, P.LID_PLATE + 0.25), (EDGE + 0.65, P.LID_PLATE + 0.9),
                 (EDGE + 0.1, P.SEAT - 0.1), (EDGE - 0.3, P.SEAT - 0.1)]
        keep = [_along_y(catch, mid - bump, mid + bump),
                _along_y([(wide - end + EDGE - x, z) for x, z in catch], mid - bump, mid + bump)]
    if label.strip():
        room = (max(wide, deep) * 0.7, min(12.0, min(wide, deep) * 0.35))
        cut.append(_text(label, room).rotate(90.0 if d > w else 0.0).translate([wide / 2, mid]).extrude(9).translate([0, 0, P.LID_PLATE - CUT_IN]))
    lid -= m3d.Manifold.batch_boolean(cut, m3d.OpType.Add)
    return m3d.Manifold.batch_boolean([lid, *keep], m3d.OpType.Add).translate([side, side, 0])


def build(plan, placed: Optional[List[P.Placed]] = None) -> List[Part]:
    """All parts to print. A tray too small for its contents is built as an empty one, so that it still shows."""
    placed = P.settle(plan) if placed is None else placed
    short = {**{k: plan[k] for k in ("wall", "floor", "light")}, "compact": bool(plan.get("compact")),
             "lids": plan.get("lids", "press"), "chamfer": plan.get("chamfer"), "open": plan.get("open", 100.0),
             "marks": bool(plan.get("marks"))}
    out = []
    for a in placed:
        w, d, h = a.place["w"], a.place["d"], a.place["h"]
        sliding = P.slides(plan, a.tray)
        low = P.height_for(plan, a.tray, 0.0) if sliding else P.FOOT + 2 * P.step(plan) + (P.lid_adds(plan) if a.tray["lid"] else 0.0)
        if a.tray.get("pile"):
            continue                                        # boards, not something to print
        if not a.tray["spacer"] and (min(w, d) < 12.0 or h < low) or min(w, d, h) < 2.0:
            continue
        spec = {"cells": a.tray["cells"], "lid": a.tray["lid"], "spacer": a.tray["spacer"],
                "layout": a.tray.get("layout")}
        if a.tray.get("made"):                              # its compartments are shared out by rules of their own
            spec["made"] = a.tray["made"]
        closed = P.spills_below(plan, a, placed)
        pockets = [] if a.tray["spacer"] else _pockets(plan, a.tray, w, d, h, a.place["copy"] + 1)[0]
        solid = _tray(json.dumps([short, spec, w, d, h, closed, pockets], sort_keys=True))
        color = tuple(a.tray["color"])
        at = (a.x0, a.y0, a.z)
        out += _to_print(plan, Part(a.label, solid, color, at, a.place["turned"], False, a.index, None, d))
        for p in pockets:
            strip, letters = _strip(p.text, p.length, p.height)
            stand = np.array([[-1, 0, 0, 0], [0, 0, 1, plan["wall"] + 0.1], [0, 1, 0, p.z + p.height / 2 + 0.02]], dtype=float)
            pose = _onto(p.side, p.at, w, d) @ np.vstack([stand, [0, 0, 0, 1]])
            pose = tuple(map(tuple, pose))
            out.append(Part(f"{a.label} label {p.text}", strip, PAPER, at, a.place["turned"], False, a.index, pose, d))
            out.append(Part(f"{a.label} letters {p.text}", letters, INK, at, a.place["turned"], False, a.index, pose, d, True))
        rows = [] if not any(map(cardfile.is_filed, a.tray["cells"])) else design.rooms(plan, a.tray, w, d, h)
        for well, nth in zip(rows.wells, cardfile.order(a.tray, rows.wells)) if rows else ():
            if not cardfile.is_filed(a.tray["cells"][well.cell]):
                continue
            for n, (text, plate, letters, pose) in enumerate(cardfile.dividers(plan, a.tray, well, h, nth)):
                name = f"{a.label} divider {text or nth * 100 + n + 1}"
                out.append(Part(name, plate, PAPER, at, a.place["turned"], False, a.index, pose, d))
                if letters is not None:
                    out.append(Part(f"{name} letters", letters, INK, at, a.place["turned"], False, a.index, pose, d, True))
        if a.tray["lid"]:
            up = h - P.SEAT if sliding else P.tray_height(plan, a.tray, h) - P.sink(True)
            pale = tuple(c + (1 - c) * 0.45 for c in color)
            text = a.tray.get("label", "")
            lid = _slide_lid(w, d, plan["wall"], text, plan.get("chamfer") is None) if sliding else _lid(w, d, plan["wall"], plan["floor"], text)
            out += _to_print(plan, Part(f"{a.label} lid", lid, pale, (a.x0, a.y0, a.z + up), a.place["turned"], True, a.index, None, d))
    return out


def _to_print(plan, part: Part) -> List[Part]:
    """The part, in pieces when it is too large for the build plate."""
    solids = pieces.split(part.solid, P.bed(plan)) if P.splits(plan) else [part.solid]
    if len(solids) == 1:
        return [part]
    return [part._replace(name=f"{part.name}, piece {i + 1} of {len(solids)}", solid=s) for i, s in enumerate(solids)]


def in_box(part: Part) -> m3d.Manifold:
    solid = part.solid
    if part.pose is not None:
        solid = solid.transform(np.array(part.pose))
    if part.turned:                                 # a quarter turn, back into the corner
        solid = solid.rotate([0, 0, 90]).translate([part.deep, 0, 0])
    return solid.translate(list(part.at))


def grams(parts: List[Part]) -> float:
    return sum(p.solid.volume() for p in parts) * DENSITY


CORNER = (19.0, 29.0)       # Bambu printers cut the filament in the plate's front left corner: nothing may lie there


def _new_row(y, w, d, size, deep, margin) -> List[float]:
    """[y, depth, used] of a row that starts at y or a little further back, clear of the corner."""
    if y + margin >= CORNER[1]:
        return [y, d, 0.0]
    if w + CORNER[0] - margin <= size:
        return [y, d, CORNER[0] - margin]
    back = CORNER[1] - margin
    return [back, d, 0.0] if back + d <= deep else [y, d, 0.0]


def on_plates(parts: List[Part], bed=build_plate.BED, margin: float = 5.0, gap: float = 4.0) -> List[List[m3d.Manifold]]:
    """The parts laid out for printing on a plate of bed[0] x bed[1], one list per build plate, each with its corner at the origin.
    Entry i of a plate is (part, solid) in the plate's own coordinates. Labels come on plates of their own: they are printed
    in two colours, and the trays should not wait for that."""
    labels = [p for p in parts if p.color in (PAPER, INK)]
    if labels and len(labels) < len(parts):
        return on_plates([p for p in parts if p.color not in (PAPER, INK)], bed, margin, gap) + on_plates(labels, bed, margin, gap)
    size, deep = bed[0] - 2 * margin, bed[1] - 2 * margin
    plates = []                                     # [[(part, solid)], [[y, depth, used]]]
    turned = []
    riders = {}                                     # which letters go with which strip
    for before, p in zip(parts, parts[1:]):
        if p.rides:
            riders[id(before)] = p
    for p in parts:
        if p.rides:
            continue
        x0, y0, _, x1, y1, _ = p.solid.bounding_box()
        solid = p.solid
        turn = x1 - x0 < y1 - y0
        if max(x1 - x0, y1 - y0) > size and deep > size:                 # the plate is deeper than it is wide: the long side goes that way
            turn = not turn
        if turn:
            solid = solid.rotate([0, 0, 90])
        x0, y0, z0, x1, y1, _ = solid.bounding_box()
        move, both = [-x0, -y0, -z0], [(p, solid.translate([-x0, -y0, -z0]))]
        if id(p) in riders:
            other = riders[id(p)]
            both.append((other, (other.solid.rotate([0, 0, 90]) if turn else other.solid).translate(move)))
        turned.append((both, x1 - x0, y1 - y0))
    for both, w, d in sorted(turned, key=lambda t: (-t[2], -t[1])):
        for items, rows in plates + [([], [])]:
            row = next((r for r in rows if d <= r[1] + 0.01 and r[2] + w <= size + 0.01), None)
            if row is None:
                y = rows[-1][0] + rows[-1][1] + gap if rows else 0.0
                row = _new_row(y, w, d, size, deep, margin)
                if row[0] + d > deep + 0.01 and rows:
                    continue
                rows.append(row)
            if not items:
                plates.append((items, rows))
            items += [(p, solid.translate([margin + row[2], margin + row[0], 0])) for p, solid in both]
            row[2] += w + gap
            break
    return [items for items, _ in plates]
