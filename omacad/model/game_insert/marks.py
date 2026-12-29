"""Names in the bottom of the compartments, sunk into the floor so that everything still lies flat.

plan["marks"] gives every compartment the name of its contents. cell["mark"] is a text of its own, or "-" for none."""
import math
from functools import lru_cache
from typing import List, NamedTuple, Tuple

import manifold3d as m3d
import numpy as np

from omacad.model.game_insert import plan as P
from omacad.model.game_insert import design, tokens

DEPTH = 0.4                 # two layers
LOW, HIGH = 4.0, 9.0        # height of the capitals: smaller ones have strokes too thin for a 0.4 nozzle
AROUND = 2.0                # floor kept around the text where there is a hole


class Mark(NamedTuple):
    text: str
    letters: m3d.CrossSection   # in the tray's x and y
    band: m3d.CrossSection      # floor that stays, right across the compartment


@lru_cache(maxsize=256)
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
    """The text in one line, and in two at each space."""
    words = text.split()
    return [" ".join(words)] + [" ".join(words[:i]) + "\n" + " ".join(words[i:]) for i in range(1, len(words))]


def _fit(text, area, within):
    """(letters, quarter turned) as large as the area allows, None when they would be too small to print or read."""
    x0, y0, x1, y1 = area
    best = None
    for lines in _lines(text):
        for turned in (False, True):
            shape = _letters(lines)
            if shape.is_empty():
                return None
            shape = shape.rotate(90.0) if turned else shape
            a0, b0, a1, b1 = shape.bounds()
            size = min(HIGH / 10, (x1 - x0) / (a1 - a0), (y1 - y0) / (b1 - b0))
            put = lambda s: shape.scale([s, s]).translate([(x0 + x1) / 2, (y0 + y1) / 2])
            while within is not None and size * 10 >= LOW and (put(size) - within).area() > 1e-6:
                size *= 0.95
            if size * 10 >= LOW and (best is None or size > best[0] * (1.25 if turned else 1.02)):
                best = size, put(size), turned
    return best and best[1:]


def _areas(plan, tray, well, w, d, h):
    """(area, within) of the flat floor under each pile, or in the whole compartment, clear of finger notch and shelves."""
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
        size, within = [room[2] - room[0], room[3] - room[1]], None
        if well.fixed:
            size = list(P.pile_size(plan, well))
            form, hole = tokens.form_of(cell), None
            if tokens.is_held(form):
                hole = tokens.hold(form, *size, P.play_of(cell))
                within = hole.translate(middle).offset(-1.0, m3d.JoinType.Round, 2.0, 48)
            if P.lift(plan, tray, h, well):      # shelves stand in the corners
                size = [size[0] / 2, size[1]]
        area = [middle[0] - size[0] / 2 + 1, middle[1] - size[1] / 2 + 1, middle[0] + size[0] / 2 - 1, middle[1] + size[1] / 2 - 1]
        if side:
            k = {"left": 0, "front": 1, "right": 2, "back": 3}[side]
            deep = room[2] - room[0] if k in (0, 2) else room[3] - room[1]
            need = size[k % 2]
            if well.fixed:                                      # as the notch in `solids._pile`
                across = size[1 - k % 2]
                own = hole.mirror([1, -1]) if hole is not None and k % 2 == 0 else hole
                dent = tokens.dent(own, across, need, min(P.NOTCH, across * 0.5) / 2, k > 1) if own is not None else 0.0
                into = min((deep - need) / 2 + dent + 11.0, deep / 2) + 1.5
            else:                                               # as the scoop
                into = min(8.0, deep / 4) + 1.0 if cell["kind"] == "loose" else 1.0
            area[k] = max(area[k], room[k] + into) if k < 2 else min(area[k], room[k] - into)
        yield (max(area[0], edge), max(area[1], edge), min(area[2], w - edge), min(area[3], d - edge)), within


def find(plan, tray, w, d, h, wells) -> Tuple[dict, List[str]]:
    """({(index of the well, pile in it): Mark}, texts that found no room under any of their piles)."""
    out, left = {}, []
    if not P.marked(plan, tray):
        return out, left
    for i, well in enumerate(wells):
        text = P.mark_of(plan, tray["cells"][well.cell])
        if not text:
            continue
        for row, (area, within) in enumerate(_areas(plan, tray, well, w, d, h)):
            got = _fit(text, area, within) if min(area[2] - area[0], area[3] - area[1]) > LOW else None
            if got is None:
                left.append(text)
                continue
            letters, turned = got
            x0, y0, x1, y1 = letters.bounds()
            x0, y0, x1, y1 = (x0 - AROUND, -1.0, x1 + AROUND, d + 1) if turned else (-1.0, y0 - AROUND, w + 1, y1 + AROUND)
            out[i, row] = Mark(text, letters, m3d.CrossSection.square([x1 - x0, y1 - y0]).translate([x0, y0]))
    there = {m.text for m in out.values()}
    return out, [text for text in dict.fromkeys(left) if text not in there]
