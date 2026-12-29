"""The edge at the bottom of a loose heap's compartment: small parts slide up it to the finger."""
import math
from typing import List, NamedTuple

from omacad.model.game_insert import design
from omacad.model.game_insert import plan as P

USUAL = 8.0                 # mm, the rounded edge Omacad makes by itself
SIDES = ("front", "back", "left", "right")


class Slope(NamedTuple):
    side: str
    shape: str              # "round" or "chamfer"
    size: float             # as far in over the floor as up the wall
    face: float             # the wall's inside: y for front and back, x for left and right


def slopes(plan, tray, well, w: float, d: float, h: float) -> List[Slope]:
    """The sloped sides of one heap's compartment in a tray that is w x d x h outside."""
    cell = tray["cells"][well.cell]
    if cell["kind"] != "loose":
        return []
    shape, inside = cell.get("bottom"), P.headroom(plan, tray, h)
    taken = design.reach(plan, tray, well, w, d)[0]
    around = shape and cell.get("around")
    if shape is None:
        size, sides = min(USUAL, inside * 0.6), [taken] if taken else []
    else:
        size, sides = P.slope(cell, inside), SIDES if around else [taken or "front"]
    out = []
    for side in sides:
        across = side in ("left", "right")
        lo, long, whole = (well.x, well.width, w) if across else (well.y, well.depth, d)
        first = side in ("front", "left")
        gap = lo if first else whole - lo - long
        outer = gap <= plan["wall"] + P.step(plan) + 1.0            # up to the tray's own wall, which stands further out than the room
        face = (plan["wall"] if first else whole - plan["wall"]) if outer else lo if first else lo + long
        room = min(well.width, well.depth) / 3 if around else long / (4 if shape is None else 2)
        one = min(size, room)
        least = P.slant_top(plan, tray) - P.slab(plan, tray) if outer else 0.0
        if (shape or "round") == "round":                           # a round edge smaller than this ends in the foot's slope
            least /= 2 - math.sqrt(2)
        if one > max(0.5 if shape else 2.0, least):
            out.append(Slope(side, shape or "round", one, face))
    return out
