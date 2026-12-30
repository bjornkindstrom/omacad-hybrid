"""Other ways to keep cards than flat in piles: like a card index, leaning back or upright behind loose dividers with a name on
each tab, or as a draw pile with a discard pile beside it.

cell["way"] = "lean", "box" or "two" (missing: flat, or on edge). For the first two, cell["dividers"] = how many, cell["names"] =
the texts on their tabs and cell["lean"] = degrees from upright (missing: as much as the height asks for). For the last,
cell["sloped"] = the draw pile lies on a slope, towards the finger notch.

A row runs along x in its own frame, with the front at x = 0; the cards lean towards larger x."""
import math
from typing import List, NamedTuple, Optional

import manifold3d as m3d
import numpy as np

from omacad.model.game_insert import plan as P

WAYS = {None: "Flat, in piles", "lean": "Leaning back, with dividers", "box": "Upright in a row, with dividers", "two": "Draw and discard pile"}
STEEP, LEAST = 45.0, 15.0   # degrees from upright: more would need supports, less does not lean by itself
TAB = 8.0                   # how far a divider reaches above the cards
PLATE, PLAY = 1.2, 0.5      # of a divider, and what its grooves are wider than that
GROOVE = 1.4                # how far a divider goes into each side
SIDE = 0.4                  # play there, on each side
PITCH = 8.0                 # from one groove to the next
RACK = 22.0                 # height of the grooves
REST, REST_HIGH = 1.2, 0.65     # the plate behind the last card, and how much of the way up it goes
FLIP = 12.0                 # room to flip through the cards
LOOSE = 1.08                # cards in a row are never pressed quite flat
FRAME = 9.0                 # around the hole in a divider
SLOPE = 8.0                 # degrees, under a draw pile
FIN = 1.6
INLAY = 0.4


class Row(NamedTuple):
    """How a row of cards stands. The sizes are those of its compartment."""
    w: float
    d: float
    h: float
    along: str              # the axis the row runs along
    lean: float             # radians from upright
    wide: float             # the card's side that is down, and the other one
    tall: float
    count: int              # cards and dividers in each row
    dividers: int


def way(cell) -> Optional[str]:
    return cell.get("way") if cell["kind"] == "cards" else None


def is_filed(cell) -> bool:
    return way(cell) in ("lean", "box")


def names(cell) -> List[str]:
    """A text for each divider, empty for one without."""
    given = [str(n).strip() for n in cell.get("names") or ()]
    many = max(int(cell.get("dividers", 0)), len(given))
    return given + [""] * (many - len(given))


def height_at(tall: float, lean: float, tab: float = TAB) -> float:
    """Room that a row needs above its floor. Without dividers there is no `tab`."""
    return (tall + tab) * math.cos(lean) + PLATE * math.sin(lean) + P.HEAD


def _lean(cell, tall: float, inside: float) -> Optional[float]:
    """As upright as the height allows, or as it was asked for; None when it does not fit."""
    need = lambda lean: height_at(tall, lean, TAB if names(cell) else 0.0)
    if way(cell) == "box":
        lean = 0.0
    elif cell.get("lean") is not None:
        lean = math.radians(min(STEEP, max(0.0, float(cell["lean"]))))
    else:
        low, high = math.radians(LEAST), math.radians(STEEP)
        if need(low) <= inside:
            return low
        while high - low > 1e-6:
            middle = (low + high) / 2
            low, high = (low, middle) if need(middle) <= inside else (middle, high)
        lean = high
    return lean if need(lean) <= inside + 0.03 else None


def length(count: int, dividers: int, thick: float, tall: float, lean: float) -> float:
    c = math.cos(lean)
    row = 1.0 + dividers * (PITCH + (PLATE + PLAY) / c) + count * thick * LOOSE / c + FLIP
    return row + ((height_at(tall, lean, TAB if dividers else 0.0) - P.HEAD) * math.tan(lean) + REST / c if lean else 0.0)


def rows(cell, inside: float) -> List[Row]:
    """The ways the row can stand at this height: on the long or the short side of the cards, along the tray or across it."""
    a, b, thick = P.content_size(cell)
    side_by_side = max(1, int(cell["piles"]))
    count, many = -(-max(1, int(cell["count"])) // side_by_side), -(-len(names(cell)) // side_by_side)
    out = []
    for wide, tall in dict.fromkeys(((max(a, b), min(a, b)), (min(a, b), max(a, b)))):
        lean = _lean(cell, tall, inside)
        if lean is None:
            continue
        long, across = length(count, many, thick, tall, lean), wide + P.CARD_PLAY + 2 * GROOVE
        for along in ("x", "y") if side_by_side == 1 else ("y",):
            out.append(Row(*((long, across) if along == "x" else (across, long)), height_at(tall, lean, TAB if many else 0.0), along, lean, wide, tall, count, many))
    return out


def heights(cell) -> List[float]:
    """Heights inside a tray that are worth a try."""
    if way(cell) == "two":
        return [math.ceil(two(cell)[2])]
    sides = P.content_size(cell)[:2]
    leans = (0.0,) if way(cell) == "box" else (cell["lean"],) if cell.get("lean") is not None else (LEAST, 25.0, 35.0, STEEP)
    return sorted({float(math.ceil(height_at(tall, math.radians(min(STEEP, lean)), TAB if names(cell) else 0.0))) for tall in sides for lean in leans})


def row_of(plan, tray, well, h: float) -> Row:
    """The row that a compartment was made for."""
    found = rows(tray["cells"][well.cell], P.headroom(plan, tray, h))
    return min(found, key=lambda r: abs(r.w - well.w) + abs(r.d - well.d))


def two(cell, turned: bool = False):
    """(width, depth, height) of each of the two compartments: all cards have room in both."""
    a, b, thick = P.content_size(cell)
    a, b = (b, a) if turned else (a, b)
    high, tilt = max(1, int(cell["count"])) * thick, math.radians(SLOPE) if cell.get("sloped") else 0.0
    return (a + P.CARD_PLAY, b * math.cos(tilt) + high * math.sin(tilt) + P.CARD_PLAY, high * math.cos(tilt) + b * math.sin(tilt) + P.HEAD)


# ---- where things are, in the row's own frame -----------------------------------------------------------------------
class _Stand(NamedTuple):
    long: float             # of the compartment, along the row
    across: float           # ... and the other way
    x: float                # its corner, with x along the row
    y: float
    end: float              # where the last card may stand, at the floor


def _stand(row: Row, well) -> _Stand:
    long, across, x, y = (well.width, well.depth, well.x, well.y) if row.along == "x" else (well.depth, well.width, well.y, well.x)
    back = (row.h - P.HEAD) * math.tan(row.lean) + REST / math.cos(row.lean) if row.lean else 0.0
    return _Stand(long, across, x, y, x + long - back)


def _to_tray(solid, row: Row):
    return solid if row.along == "x" else solid.mirror([1, -1, 0])


def _slab(x0, x1, z0, z1, y0, y1, lean) -> m3d.Manifold:
    """Between two planes that lean, through x0 and x1 at z = 0."""
    t = math.tan(lean)
    return (m3d.CrossSection([[(x0 + z0 * t, z0), (x1 + z0 * t, z0), (x1 + z1 * t, z1), (x0 + z1 * t, z1)]]).extrude(y1 - y0)
            .rotate([90, 0, 0]).translate([0, y1, 0]))


def grooves(row: Row, at: _Stand) -> List[float]:
    """Where each groove starts at the floor."""
    slot = (PLATE + PLAY) / math.cos(row.lean)
    return [at.x + 1.0 + i * PITCH for i in range(int((at.end - at.x - 1.0 - slot) / PITCH + 1e-6) + 1)]


def filing(plan, tray, well, h: float, number: int):
    """(row, stand, [(groove, text)], [(from, to)] of the cards at the floor) in the `number`th row of its kind."""
    cell = tray["cells"][well.cell]
    row, thick = row_of(plan, tray, well, h), P.content_size(cell)[2]
    at, texts = _stand(row, well), names(cell)[number * row.dividers:][:row.dividers] if row.dividers else []
    c, slots = math.cos(row.lean), grooves(row, _stand(row, well))
    left = max(0, min(row.count, int(cell["count"]) - number * row.count))
    x, tabs, cards = at.x + 1.0, [], []
    for i in range(max(1, len(texts))):
        if texts:
            x = next(g for g in slots if g >= x - 1e-6)
            tabs.append((x, texts[i]))
            x += (PLATE + PLAY) / c
        some = -(-left // (max(1, len(texts)) - i))
        left -= some
        if some:
            cards.append((x, x + some * thick * LOOSE / c))
            x = cards[-1][1]
    return row, at, tabs, cards


def order(tray, wells) -> List[int]:
    """For each well, which one of its kind it is."""
    return [sum(w.cell == well.cell for w in wells[:i]) for i, well in enumerate(wells)]


# ---- solids ---------------------------------------------------------------------------------------------------------
def build(plan, tray, well, h: float, walls, low: float, rest: float, floor: float, closed: bool, share: float):
    """([what stays], [what is cut away]) for one row. `walls` = how far (x0, y0, x1, y1) a part goes to melt into the tray's
    walls, `low` where parts begin, `rest` the height that the cards stand at."""
    row = row_of(plan, tray, well, h)
    at = _stand(row, well)
    x0, y0, x1, y1 = walls if row.along == "x" else (walls[1], walls[0], walls[3], walls[2])
    high = rest + min(RACK, (row.h - P.HEAD) * 0.5)
    keep = []
    if row.dividers:
        def side(edge, face, way):                          # slanted at the top, so that no card catches on it
            pts = [(edge, low), (face, low), (face, high - GROOVE), (face - way * GROOVE, high), (edge, high)]
            return m3d.CrossSection([pts if way > 0 else pts[::-1]]).extrude(x1 - x0).rotate([90, 0, 90]).translate([x0, 0, 0])
        rack = side(y0, at.y + GROOVE, 1) + side(y1, at.y + at.across - GROOVE, -1)
        slot = (PLATE + PLAY) / math.cos(row.lean)
        t = rest * math.tan(row.lean)                       # grooves are measured at the height the cards stand at
        slots = [_slab(g - t, g + slot - t, low - 1, high + 1, at.y, at.y + at.across, row.lean) for g in grooves(row, at)]
        keep.append(rack - m3d.Manifold.batch_boolean(slots, m3d.OpType.Add))
    if row.lean:
        t = rest * math.tan(row.lean)
        top = rest + (row.h - P.HEAD) * REST_HIGH
        keep.append(_slab(at.end - t, at.end + REST / math.cos(row.lean) - t, low, top, y0, y1, row.lean))
    cut = []
    if not closed:
        from omacad.model.game_insert import solids
        deep = at.end - at.x - 10.0
        solids._floor_hole(cut, at.x + 5.0 + deep / 2, at.y + at.across / 2, deep, row.wide - 16.0, floor, share)
    return [_to_tray(m, row) for m in keep], [_to_tray(m, row) for m in cut]


def dividers(plan, tray, well, h: float, number: int) -> List[tuple]:
    """[(text, plate, letters or None, pose)]: printed with the front down, where the letters are."""
    from omacad.model.game_insert import solids
    row, at, tabs, _cards = filing(plan, tray, well, h, number)
    if not tabs:
        return []
    s, c = math.sin(row.lean), math.cos(row.lean)
    wide, high = at.across - 2 * SIDE, row.tall + TAB
    wide = min(wide, row.wide + P.CARD_PLAY + 2 * GROOVE - 2 * SIDE)
    usable = row.wide - 2.0
    spots = min(3, len(tabs))
    while spots > 1 and max(len(text) for _g, text in tabs) * 3.4 + 4.0 > usable / spots:
        spots -= 1                                          # long names need wider tabs
    tab = min(45.0, usable / spots)
    out = []
    rounded = lambda w, d, r: m3d.CrossSection.square([w - 2 * r, d - 2 * r], True).offset(r, m3d.JoinType.Round, 2.0, 24)
    for i, (groove, text) in enumerate(tabs):
        u = -usable / 2 + usable * (i % spots + 0.5) / spots if spots > 1 else 0.0      # to the right, seen from the front
        shape = m3d.CrossSection.square([wide, row.tall]).translate([-wide / 2, 0])
        shape += rounded(tab, TAB + 6.0, 2.0).translate([-u, high - (TAB + 6.0) / 2])
        hole = wide - 2 * GROOVE - 2 * FRAME, row.tall - 2 * FRAME
        if min(hole) > 12.0:
            shape -= rounded(*hole, 4.0).translate([0, row.tall / 2])
        plate, letters = shape.extrude(PLATE), None
        if text:
            letters = solids._text(text, (tab - 4.0, TAB - 2.4)).mirror([1, 0]).translate([-u, row.tall + TAB / 2 - 0.3]).extrude(INLAY)
            plate -= letters
        x = groove + PLAY / 2 / c + PLATE * s * s / c
        z, y = P.base(plan, tray) + PLATE * s + 0.02, at.y + at.across / 2
        pose = ((0, s, c, x), (1, 0, 0, y), (0, c, -s, z)) if row.along == "x" else ((-1, 0, 0, y), (0, s, c, x), (0, c, -s, z))
        out.append((text, plate, letters, tuple(tuple(map(float, r)) for r in pose)))
    return out


def picture(plan, tray, well, h: float, number: int) -> List[m3d.Manifold]:
    """The cards behind each divider, in the tray."""
    row, at, _tabs, cards = filing(plan, tray, well, h, number)
    z, middle = P.base(plan, tray) + 0.02, at.y + at.across / 2
    return [_to_tray(_slab(a + 0.05, b - 0.05, 0.0, row.tall * math.cos(row.lean), middle - row.wide / 2, middle + row.wide / 2, row.lean)
                     .translate([0, 0, z]), row) for a, b in cards]


def slope(cell, x: float, size, front: float, way: int, rest: float, low: float) -> List[m3d.Manifold]:
    """Two fins under a draw pile, with its middle at x and `size` = (width, depth), from low at `front` to high behind it."""
    wide, deep = size
    ahead = P.CARD_PLAY / 2 + cell["count"] * P.content_size(cell)[2] * math.sin(math.radians(SLOPE))      # the top of the pile reaches out over this
    front, deep = front + way * ahead, deep - ahead
    rise = deep * math.tan(math.radians(SLOPE))
    pts = [(front, low), (front + way * deep, low), (front + way * deep, rest + rise), (front, rest)]
    fin = m3d.CrossSection([pts if way > 0 else pts[::-1]]).extrude(FIN).rotate([90, 0, 90])
    return [fin.translate([x - wide / 2 + 3.0, 0, 0]), fin.translate([x + wide / 2 - 3.0 - FIN, 0, 0])]


def plastic(cell, well, inside: float) -> float:
    """About how many mm³ the grooves, the plate at the back and the dividers take."""
    found = rows(cell, inside)
    if not found:
        return 0.0
    row = min(found, key=lambda r: abs(r.w - well.w) + abs(r.d - well.d))
    long = max(row.w, row.d) if row.along == ("x" if row.w >= row.d else "y") else min(row.w, row.d)
    frame = row.wide * (row.tall + TAB / 2) - max(0.0, row.wide - 2 * FRAME) * max(0.0, row.tall - 2 * FRAME)
    rack = 2 * GROOVE * RACK * long * 0.8 if row.dividers else 0.0
    return rack + row.dividers * frame * PLATE + (REST * REST_HIGH * row.wide * row.h / math.cos(row.lean) if row.lean else 0.0)
