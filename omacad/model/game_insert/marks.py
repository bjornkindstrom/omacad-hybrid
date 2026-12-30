"""Names in the bottom of the compartments, sunk into the floor so that everything still lies flat.

plan["marks"] gives every compartment the name of its contents. cell["mark"] is a text of its own, or "-" for none,
and cell["marks"] has one for each pile, counted from the back left as seen from above; an empty one is as the others."""
import math
import textwrap
from functools import lru_cache
from typing import List, NamedTuple, Tuple

import manifold3d as m3d
import numpy as np

from omacad.model.game_insert import plan as P
from omacad.model.game_insert import design, heaps, tokens

DEPTH = 0.4                 # two layers
HIGH = 9.0                  # height of the capitals
LOW, LOW_CAPITALS = 2.8, 2.4        # the least with a 0.4 mm nozzle. Sliced in Bambu Studio (0.42 lines, 0.2 layers): below this the
#                             openings of e and a close and letters run together; capitals alone stay clear a little longer
LINES = 5
NARROW = 2.0                # no text is narrower than this for each letter, with capitals 10 mm high; an i takes 3.8
PLACES = [(0, 0)] + [(u, v) for u in (0, -1, -0.5, 0.5, 1) for v in (0, -1, -0.5, 0.5, 1) if u * v == 0 and (u or v)]     # in the free area
AROUND = 2.0                # floor kept around the text where there is a hole


class Mark(NamedTuple):
    text: str
    letters: m3d.CrossSection   # in the tray's x and y
    band: m3d.CrossSection      # floor that stays, right across the compartment


@lru_cache(maxsize=1024)
def _letters(text: str) -> m3d.CrossSection:
    """The text with capitals 10 mm high, its middle at 0, 0."""
    from omacad.model import text_layout
    shape = text_layout.layout(text=text, bold=True, h_align="center", height=10.0)
    rings = [np.asarray(g.coords)[:-1, :2].tolist() for part in getattr(shape, "geoms", [shape]) if not part.is_empty
             for g in (part.exterior, *part.interiors)]
    if not rings:
        return m3d.CrossSection()
    out = m3d.CrossSection(rings, m3d.FillRule.EvenOdd)
    x0, y0, x1, y1 = out.bounds()
    return out.translate([-(x0 + x1) / 2, -(y0 + y1) / 2])


def _lines(text: str) -> List[str]:
    """The text in one line, and broken at its spaces: the two narrowest ways for each number of lines."""
    text = " ".join(text.split())
    longest = max(map(len, text.split()), default=1)
    found = (textwrap.wrap(text, n, break_long_words=False, break_on_hyphens=False) for n in range(len(text), longest - 1, -1))
    ways = {}
    for lines in dict.fromkeys(tuple(lines) for lines in found if len(lines) <= LINES):
        ways[len(lines)] = [*ways.get(len(lines), ()), "\n".join(lines)][-2:]
    return [way for some in ways.values() for way in some]


def least(text: str) -> float:
    return LOW_CAPITALS if text == text.upper() else LOW


def order(plan, wells, cell: int) -> List[Tuple[int, int]]:
    """(index of the well, pile in it) of a compartment's piles, from the back left as seen from above."""
    found = [(-round(y0 + y1), x0, i, row) for i, well in enumerate(wells) if well.cell == cell
             for row, (x0, y0, _, y1) in enumerate(P.pile_places(plan, well) if well.fixed else
                                                   [(well.x, well.y, 0.0, well.y + well.depth)])]
    return [(i, row) for _, _, i, row in sorted(found)]


def holes(plan, tray, cell: int) -> int:
    """How many piles a compartment holds, as the tray is made now."""
    place = next((p for p in plan["places"] if p["tray"] == tray["id"]), None)
    size = (place["w"], place["d"], place["h"]) if place else design.start_size(plan, tray)
    return len(order(plan, P.wells(plan, tray, *size) or (), cell)) if size else 0


@lru_cache(maxsize=2048)
def _fit(text, area, held=None):
    """(letters, quarter turned) as large as the area allows, None when they would be too small to print or read. `held` is what
    `tokens.hold` makes a hole of around 0, 0: there the text also looks for the place where the hole is wide enough."""
    x0, y0, x1, y1 = area
    if min(x1 - x0, y1 - y0) <= least(text):
        return None
    within = tokens.hold(*held).offset(-1.0, m3d.JoinType.Round, 2.0, 48) if held else None
    best, low = None, least(text)
    for lines in _lines(text):
        if max(map(len, lines.split("\n"))) * NARROW * low / 10 > max(x1 - x0, y1 - y0):
            continue                                        # drawing hundreds of letters takes seconds
        for turned in (False, True):
            shape = _letters(lines)
            if shape.is_empty():
                return None
            shape = shape.rotate(90.0) if turned else shape
            a0, b0, a1, b1 = shape.bounds()
            around = shape.hull()
            largest = min(HIGH / 10, (x1 - x0) / (a1 - a0), (y1 - y0) / (b1 - b0))
            for u, v in PLACES if held else PLACES[:1]:
                enough = max(low / 10, best[0] * (1.25 if turned else 1.02) if best else 0.0)
                room = lambda s: ((x1 - x0 - s * (a1 - a0)) / 2, (y1 - y0 - s * (b1 - b0)) / 2)
                put = lambda what, s: what.scale([s, s]).translate([(x0 + x1) / 2 + u * room(s)[0], (y0 + y1) / 2 + v * room(s)[1]])
                size = largest
                while size >= enough and within is not None and (put(around, size) - within).area() > 1e-6:
                    size = size * 0.95 if size * 0.95 >= enough or size <= enough else enough
                if size >= enough:
                    best = size, put(shape, size), turned
    return best and best[1:]


def _areas(plan, tray, well, w, d, h):
    """(middle, area around it, hole or None) of the flat floor under each pile, or in the whole compartment, clear of finger notch
    and shelves."""
    foot = plan["wall"] * math.sqrt(2)
    if P.clicks(plan, tray):
        edge = 2 * plan["wall"] + P.SLIDE_IN
    elif P.slides(plan, tray):
        edge = max(plan["wall"], foot + plan["chamfer"] - P.slab(plan, tray))
    else:
        edge = P.step(plan) + plan["wall"]
    cell, sides = tray["cells"][well.cell], design.reach(plan, tray, well, w, d)
    rooms = P.pile_places(plan, well) if well.fixed else [(well.x, well.y, well.x + well.width, well.y + well.depth)]
    for side, room in zip(sides, rooms):
        middle = [(room[0] + room[2]) / 2, (room[1] + room[3]) / 2]
        size, held = [room[2] - room[0], room[3] - room[1]], None
        if well.fixed:
            cell, *size = P.layers_in(cell, *P.pile_size(plan, well))[0]        # the lowest kind's hole goes down to the floor
            form, hole = tokens.form_of(cell), None
            if tokens.is_cradled(cell):
                held = (form, *size, P.play_of(cell))
                hole = tokens.hold(*held)
            if P.lift(plan, tray, h, well):      # shelves stand in the corners
                size = [size[0] / 2, size[1]]
        area = [middle[0] - size[0] / 2 + 1, middle[1] - size[1] / 2 + 1, middle[0] + size[0] / 2 - 1, middle[1] + size[1] / 2 - 1]
        for slope in heaps.slopes(plan, tray, well, w, d, h):
            k = {"left": 0, "front": 1, "right": 2, "back": 3}[slope.side]
            area[k] = max(area[k], slope.face + slope.size + 1) if k < 2 else min(area[k], slope.face - slope.size - 1)
        if side:
            k = {"left": 0, "front": 1, "right": 2, "back": 3}[side]
            deep = room[2] - room[0] if k in (0, 2) else room[3] - room[1]
            need = size[k % 2]
            if well.fixed:                                      # as the notch in `solids._pile`
                across = size[1 - k % 2]
                own = hole.mirror([1, -1]) if hole is not None and k % 2 == 0 else hole
                dent = tokens.dent(own, across, need, P.opening(across, P.play_of(cell)) / 2, k > 1) if own is not None else 0.0
                into = min((deep - need) / 2 + dent + 11.0, deep / 2) + 1.5
            else:
                into = 1.0
            area[k] = max(area[k], room[k] + into) if k < 2 else min(area[k], room[k] - into)
        area = max(area[0], edge), max(area[1], edge), min(area[2], w - edge), min(area[3], d - edge)
        yield middle, tuple(round(v - middle[i % 2], 2) for i, v in enumerate(area)), held


def find(plan, tray, w, d, h, wells) -> Tuple[dict, List[str]]:
    """({(index of the well, pile in it): Mark}, texts that found no room under any of their piles)."""
    out, left = {}, []
    if not P.marked(plan, tray):
        return out, left
    number = {at: n for c in range(len(tray["cells"])) for n, at in enumerate(order(plan, wells, c))}
    for i, well in enumerate(wells):
        if tray["cells"][well.cell].get("way") in ("lean", "box"):
            continue                                        # their names are on the dividers
        texts = [P.mark_of(plan, tray["cells"][well.cell], number[i, row]) for row in range(well.rows if well.fixed else 1)]
        if not any(texts):
            continue
        for row, (middle, area, held) in enumerate(_areas(plan, tray, well, w, d, h)):
            text = texts[row]
            if not text:
                continue
            got = _fit(text, area, held)
            if got is None:
                left.append(text)
                continue
            letters, turned = got[0].translate(middle), got[1]
            x0, y0, x1, y1 = letters.bounds()
            x0, y0, x1, y1 = (x0 - AROUND, -1.0, x1 + AROUND, d + 1) if turned else (-1.0, y0 - AROUND, w + 1, y1 + AROUND)
            out[i, row] = Mark(text, letters, m3d.CrossSection.square([x1 - x0, y1 - y0]).translate([x0, y0]))
    there = {m.text for m in out.values()}
    return out, [text for text in dict.fromkeys(left) if text not in there]
