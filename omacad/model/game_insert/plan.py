"""The plan of a board game insert as plain JSON data, how big its trays must be, and what is wrong with it.

A tray is a row of wells along its own x. Its foot steps in at 45° and goes down into the rim of the tray below, so
stacked trays cannot slide and nothing needs supports. Lengths are mm; x, y, z = 0 is a bottom corner inside the box."""
import copy
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from omacad.model import build_plate
from omacad.model.game_insert import figures

WALL, FLOOR = 1.6, 0.8      # four lines from a 0.4 nozzle, four layers of 0.2
BEFORE = {1: (0.8, 0.6), 2: (1.2, 0.8)}     # ... and what they were in plans of older versions: too weak
FIT = 0.25                  # play on each side between a foot and the rim it stands in
FOOT = 1.0                  # straight part of a tray's foot
LID_FOOT = 2.0              # ... and of a lid's, which should hold on its own
RADIUS = 3.0                # outer corners
LID_PLATE = 1.6             # thickness of a sliding lid
SLIDE_NEST = 1.6            # how far a tray goes down into the sliding lid below it
SEAT = LID_PLATE + SLIDE_NEST       # a sliding lid's underside is this far below the tray's top edge
SLIDE_FOOT = 1.55           # straight part of the foot of a tray with a sliding lid
SLIDE_IN = 2.5              # ... which stands in this much more than the wall: inside the lid's edge
SLIDE_FLOOR = 1.4           # the foot's grooves need a floor this thick
CARD_PLAY = 1.0             # a card's well is this much larger than the card
OWN_PLAY = 1.4              # ... and the hole for a token with an outline of its own
HEAD = 1.0                  # air above a pile
FIN_FROM = 2.0              # more play than this beside a pile is taken up by fins
PIECE_EDGE = 2.0            # free around all figures in a compartment, both sides together
LAID = 12                   # so many figures are laid in place; more are poured
FINGERS = 28.0              # narrowest well one can take loose things out of
WIDE = 12.0                 # with more play than this beside it a pile stays on the floor: the shelves would be large
LIFT_FROM = 4.0             # a pile lower than its tray by more than this lies on corner shelves, up where it is reached
NOTCH = 22.0                # widest finger notch: a broad thumb is 21 mm
FINGER = 20.0               # narrowest one that is easy to use: a broad finger (95th percentile)
LIP = 2.0                   # of a token's edge that the wall still holds on each side of the notch
ROLL = 90.0                 # tokens on edge lie in rows no longer than this
BED_EDGE = 6.0              # of the build plate, both sides together, that nothing lies on
MARK_FLOOR = 1.0            # text sunk into a floor needs it this thick
AIR = 1.15                  # a poured heap settles differently each time

# label: (thickness of one card in its sleeve, how much wider and longer than the card the sleeve is)
SLEEVES: Dict[str, Tuple[float, float, float]] = {
    "None": (0.33, 0.0, 0.0),
    "Thin": (0.42, 2.0, 3.0),
    "Standard": (0.50, 3.0, 4.0),
    "Premium": (0.60, 3.0, 4.0),
}
CARD_SIZES = {
    "Mini European 44 × 68": (44.0, 68.0),
    "Mini American 41 × 63": (41.0, 63.0),
    "Standard European 59 × 92": (59.0, 92.0),
    "Standard American 57 × 89": (57.0, 89.0),
    "Poker / TCG 63 × 88": (63.0, 88.0),
    "Tarot 70 × 120": (70.0, 120.0),
    "Square 70 × 70": (70.0, 70.0),
}
KINDS = {"cards": "Cards", "stack": "Tokens in piles", "loose": "Loose heap", "pieces": "Figures / odd pieces"}
COLORS = [(0.36, 0.62, 0.87), (0.93, 0.60, 0.29), (0.45, 0.74, 0.48), (0.84, 0.44, 0.48), (0.63, 0.53, 0.82),
          (0.88, 0.78, 0.38), (0.40, 0.75, 0.75), (0.82, 0.56, 0.74)]
# The players' pieces: the four that most games have, the four that come next with more players, and others to choose
PLAYER_COLORS = {"Red": (0.82, 0.22, 0.20), "Blue": (0.18, 0.42, 0.80), "Green": (0.22, 0.60, 0.30), "Yellow": (0.95, 0.80, 0.22),
                 "Black": (0.20, 0.20, 0.22), "White": (0.95, 0.95, 0.93), "Purple": (0.52, 0.30, 0.70), "Orange": (0.94, 0.52, 0.16),
                 "Grey": (0.56, 0.57, 0.60), "Brown": (0.50, 0.33, 0.20), "Pink": (0.94, 0.55, 0.72), "Turquoise": (0.20, 0.70, 0.70)}

_DEFAULTS = {
    "cards": dict(name="Cards", count=50, w=63.0, h=88.0, sleeve="Standard", pile50=0.0, piles=0, standing=False),
    "stack": dict(name="Tokens", count=20, shape="rect", w=25.0, h=25.0, t=2.0, piles=0),
    "loose": dict(name="Tokens", dl=0.5, heap=[0.0, 0.0, 0.0]),
    "pieces": dict(name="Figures", count=4, w=15.0, h=15.0, l=30.0),
}


def new_cell(kind: str, **values) -> dict:
    cell = {"kind": kind, **copy.deepcopy(_DEFAULTS[kind])}
    unknown = set(values) - set(cell)
    if unknown:
        raise ValueError(f"Unknown values for {kind}: {sorted(unknown)}")
    cell.update(values)
    return cell


def new_tray(plan: dict, name: str, cells: List[dict], lid: Optional[bool] = None, per_player: bool = False,
             spacer: bool = False) -> dict:
    """Adds a tray. A lid is on from the start where something small could fall out of a box stored on its side."""
    used = {t["id"] for t in plan["trays"]}
    n = next(i for i in range(1, len(used) + 2) if f"t{i}" not in used)
    tray = {"id": f"t{n}", "name": name, "cells": cells, "per_player": per_player, "spacer": spacer,
            "lid": any(c["kind"] != "cards" for c in cells) if lid is None else lid,
            "color": list(COLORS[(n - 1) % len(COLORS)])}
    plan["trays"].append(tray)
    return tray


VERSION = 3


def renew(plan: dict) -> dict:
    """A plan from when walls were thinner gets the thicker ones, unless its walls or its trays' places were chosen by hand."""
    if (plan["wall"], plan["floor"]) == BEFORE.get(plan.get("version", 1)) and plan.get("auto", True):
        plan.update(wall=WALL, floor=FLOOR)
    plan["version"] = VERSION
    return plan


def default_plan() -> dict:
    return {"version": VERSION, "name": "Game insert", "box": [290.0, 290.0, 65.0], "top": 15.0, "players": 4,
            "wall": WALL, "floor": FLOOR, "gap": 0.5, "side": 1.0, "light": True, "compact": True, "lids": "slide", "tokens": "one", "note": "", "trays": [], "places": []}


def single_plan() -> dict:
    """One tray by itself, for no box in particular: "box" is the largest it may be."""
    return {**default_plan(), "name": "Tray", "single": True, "box": [290.0, 290.0, 60.5], "top": 0.0, "players": 1, "own": False}


def el_dorado() -> dict:
    """The Quest for El Dorado, 2017 edition. The counts are the game's; every size is a guess to be measured."""
    plan = default_plan()
    plan.update(name="The Quest for El Dorado", box=[268.0, 268.0, 65.0], top=28.0, players=4, tokens="own",
                note="Counts are from the rules. The box, the height of the boards and the token sizes are guesses: "
                     "measure them. The 2023 edition has larger cards.")
    card = dict(w=44.0, h=68.0, sleeve="Premium")
    new_tray(plan, "Player", [new_cell("cards", name="Starting cards", count=8, **card),
                              new_cell("pieces", name="Explorers", count=2, w=16.0, h=16.0, l=30.0)], per_player=True)
    new_tray(plan, "Market", [new_cell("cards", name="Expedition cards", count=54, **card)])
    new_tray(plan, "Board", [new_cell("stack", name="Cave tokens", count=36, w=25.0, h=25.0, t=2.0),
                             new_cell("stack", name="Blockades", count=6, w=20.0, h=70.0, t=2.0)])
    return plan


# ---- the printer ----------------------------------------------------------------------------------------------------
def bed(plan) -> Tuple[float, float, float]:
    """The printer's size. Plans from before it was asked for are for the usual one."""
    return tuple(plan.get("bed") or build_plate.BED)


def fits_bed(plan, w: float, d: float) -> bool:
    """True when something this large lies on the build plate, straight or turned 90°."""
    long, short = sorted(bed(plan)[:2], reverse=True)
    return max(w, d) <= long - BED_EDGE + 1e-6 and min(w, d) <= short - BED_EDGE + 1e-6


def splits(plan) -> bool:
    """True when what is too large for the build plate is made in pieces that go together."""
    return plan.get("split", True)


def too_long(plan, tray) -> bool:
    """True when something in the tray is itself too long for a tray in one piece."""
    size = lambda c: (v + _around(plan) + play_of(c) for v in content_size(c)[:2])
    return any(not fits_bed(plan, *size(c)) for c in tray["cells"])


# ---- names in the bottom ----------------------------------------------------------------------------------------------
def mark_of(plan, cell, pile: Optional[int] = None) -> str:
    """The text in the bottom of a compartment, or under one of its piles. "" for none."""
    each = cell.get("marks") or ()
    own = (each[pile].strip() if pile is not None and pile < len(each) else "") or cell.get("mark", "").strip()
    if own:
        return "" if own == "-" else own
    empty = cell["kind"] == "loose" and heap_volume(cell) <= 0
    return cell["name"].strip() if plan.get("marks") and not empty else ""


def marked(plan, tray) -> bool:
    return any(mark_of(plan, c, n) for c in tray["cells"] for n in (None, *range(len(c.get("marks") or ()))))


# ---- heights --------------------------------------------------------------------------------------------------------
def step(plan) -> float:
    """How far the foot stands in from the tray's side."""
    return plan["wall"] + FIT


def slides(plan, tray) -> bool:
    """True for a tray whose lid slides in. Plans from before there were such lids have none."""
    return bool(tray["lid"]) and not tray["spacer"] and plan.get("lids") == "slide"


def clicks(plan, tray) -> bool:
    """True for a tray whose foot goes down into the sliding lid below. With plan["chamfer"], in mm, it has only that chamfer:
    its contents lie lower, and it stands flat on what is below."""
    return slides(plan, tray) and plan.get("chamfer") is None


def slab(plan, tray) -> float:
    """Thickness of the tray's floor."""
    return max(plan["floor"], SLIDE_FLOOR if clicks(plan, tray) else 0.0, MARK_FLOOR if marked(plan, tray) else 0.0)


def foot_top(plan, tray) -> float:
    """Height where the foot has widened to the tray's full size."""
    if slides(plan, tray):
        return SLIDE_FOOT + SLIDE_IN + plan["wall"] if clicks(plan, tray) else plan["chamfer"]
    return FOOT + step(plan)


def slant_top(plan, tray) -> float:
    """Height where the slope above the foot reaches the inside of the tray's wall."""
    return foot_top(plan, tray) + (math.sqrt(2) - 1) * plan["wall"]


def base(plan, tray) -> float:
    """Height above the tray's underside where the room for the contents has its full size: a pile lies there."""
    if not slides(plan, tray):
        return slab(plan, tray)
    bevel = SLIDE_FOOT + SLIDE_IN + plan["wall"] if clicks(plan, tray) else plan["chamfer"]
    return max(slab(plan, tray), bevel - (2 - math.sqrt(2)) * plan["wall"] - FIT)


def nest(plan, upper, lower) -> Optional[float]:
    """How far `upper` goes down into `lower` of the same size. None: its foot is too narrow for that rim."""
    if slides(plan, lower):
        return SLIDE_NEST if clicks(plan, upper) else 0.0
    return None if slides(plan, upper) else sink()


def sink(lid: bool = False) -> float:
    """How far a foot goes down into the rim below it."""
    return (LID_FOOT if lid else FOOT) + FIT


def lid_height(plan) -> float:
    """A lid is a very low tray: its own foot holds it, its rim takes the foot of the tray above."""
    return LID_FOOT + step(plan) + (math.sqrt(2) - 1) * plan["wall"] + sink()


def lid_adds(plan) -> float:
    return lid_height(plan) - sink(True)


def tray_height(plan, tray, h: float) -> float:
    """Height of the tray itself, when it is `h` high with its lid on."""
    return h - (lid_adds(plan) if tray["lid"] and not slides(plan, tray) else 0.0)


def headroom(plan, tray, h: float) -> float:
    """Free height inside a tray that is `h` high in the box."""
    if slides(plan, tray):
        return h - SEAT - base(plan, tray)
    return tray_height(plan, tray, h) - slab(plan, tray) - sink(tray["lid"])


def height_for(plan, tray, inside: float) -> float:
    if slides(plan, tray):
        return max(foot_top(plan, tray) + 2.0 + SEAT, inside + base(plan, tray) + SEAT)
    low = FOOT + step(plan) + 2.0 + sink(tray["lid"])
    return max(low, inside + slab(plan, tray) + sink(tray["lid"])) + (lid_adds(plan) if tray["lid"] else 0.0)


# ---- what the contents need -----------------------------------------------------------------------------------------
@dataclass
class Well:
    cell: int               # which of the tray's contents
    w: float                # room it needs
    d: float
    h: float
    fixed: bool             # a pile that must be held still; otherwise poured and any larger size will do
    notch: bool = False
    rows: int = 1           # piles behind each other in the well, each with its notch on its own side
    x: float = 0.0          # where the well is in the tray, and how large (filled in by `wells`)
    y: float = 0.0
    width: float = 0.0
    depth: float = 0.0


def card_thickness(cell) -> float:
    return cell["pile50"] / 50.0 if cell["pile50"] > 0 else SLEEVES[cell["sleeve"]][0]


def _tall(cell) -> float:
    """The height of an own outline, whose width is 1."""
    ys = [y for _, y in cell.get("outline") or ()]
    return max(ys) - min(ys) if ys else 1.0


def contents(tray) -> List[dict]:
    """Everything in the tray, also the tokens that lie on top of others."""
    return [c for base in tray["cells"] for c in (base, *base.get("over", ()))]


def bare(cell) -> dict:
    """The tokens by themselves, without the kinds that lie on top of them."""
    return {k: v for k, v in cell.items() if k != "over"} if cell.get("over") else cell


def layers(cell) -> List[dict]:
    """The kinds in a pile from the bottom up. cell["over"] has those that lie on top of the first; the compartment is the first one's."""
    return [bare(cell), *cell.get("over", ())]


def title(cell) -> str:
    return " + ".join(c["name"] for c in layers(cell))


def layer_rooms(cell) -> List[Tuple[float, float]]:
    """(width, length) of the room each kind in a pile needs, its play included, with their long sides the same way."""
    out, wide, long = [], 0.0, 0.0
    for one in layers(cell):
        a, b = (v + play_of(one) for v in content_size(one)[:2])
        if (a - b) * (wide - long) < 0:
            a, b = b, a
        wide, long = max(wide, a), max(long, b)
        out.append((a, b))
    return out


def layers_in(cell, w: float, d: float) -> List[Tuple[dict, float, float]]:
    """[(kind, width, depth of its room)] from the bottom up, for a pile whose room is w x d."""
    if not cell.get("over"):
        return [(cell, w, d)]
    rooms = layer_rooms(cell)
    a, b = (max(v) for v in zip(*rooms))
    if abs(w - b) + abs(d - a) < abs(w - a) + abs(d - b):
        rooms = [(y, x) for x, y in rooms]
    return [(one, *room) for one, room in zip(layers(cell), rooms)]


def pile_height(cell, piles: int) -> float:
    """Height of the highest one when everything is shared between so many piles."""
    return sum(math.ceil(max(1, int(c["count"])) / piles) * content_size(c)[2] for c in layers(cell))


def per_pile(cell, high: float) -> List[int]:
    """How many of each kind, from the bottom up, lie in one pile where piles are at most `high`."""
    most = max(max(1, int(c["count"])) for c in layers(cell))
    piles = next((n for n in range(1, most) if pile_height(cell, n) <= high + 1e-6), most)
    return [math.ceil(max(1, int(c["count"])) / piles) for c in layers(cell)]


def slack(cell, least: float = 3.0) -> List[Tuple[str, str, float]]:
    """[(name, name of what is under it, mm)] of the kinds with much more room than they need: all under them pass through their hole."""
    out, wide, long, under = [], 0.0, 0.0, ""
    for one, (a, b) in zip(layers(cell), layer_rooms(cell) if cell.get("over") else ()):
        if max(wide - a, long - b) > least:
            out.append((one["name"], under, max(wide - a, long - b)))
        if a > wide or b > long:
            wide, long, under = max(wide, a), max(long, b), one["name"]
    return out


def grip(cell) -> Tuple[float, float]:
    """(width, length) that a finger has to get at the narrowest kind in a pile."""
    if not cell.get("over"):
        return content_size(cell)[:2]
    return tuple(min(room[i] - play_of(c) for c, room in zip(layers(cell), layer_rooms(cell))) for i in (0, 1))


def content_size(cell) -> Tuple[float, float, float]:
    """(width, length, thickness) of one card in its sleeve, one token or one piece. For a pile of several kinds the width and length
    that all of them need, and the thickness of the lowest."""
    if cell.get("over"):
        wide, long = (max(v) for v in zip(*layer_rooms(cell)))
        return wide - play_of(cell), long - play_of(cell), cell["t"]
    if cell["kind"] == "cards":
        _, dw, dh = SLEEVES[cell["sleeve"]]
        return cell["w"] + dw, cell["h"] + dh, card_thickness(cell)
    if cell["kind"] == "stack":                             # only a rectangle has two sizes to measure
        shape, w = cell.get("shape", "rect"), cell["w"]
        return w, {"rect": cell["h"], "hex": w * 2 / math.sqrt(3), "own": w * _tall(cell)}.get(shape, w), cell["t"]
    if cell["kind"] == "pieces":
        a, b, c = sorted((cell["w"], cell["h"], cell["l"]))
        return b, c, a
    return 0.0, 0.0, 0.0


def play_of(cell) -> float:
    """How much wider and longer than the card or token its room is, both sides together. A traced outline is less exact."""
    if cell["kind"] != "stack":
        return CARD_PLAY
    if cell.get("over"):
        return max(map(play_of, layers(cell)))
    return 2 * cell["play"] if cell.get("play") is not None else OWN_PLAY if cell.get("shape") == "own" else CARD_PLAY


def opening(across: float, play: float = CARD_PLAY) -> float:
    """Width of the finger notch in a side where a pile's room, its play included, is `across` wide."""
    return min(NOTCH, max(across * 0.5, across - play - 2 * LIP))


def on_edge(cell) -> bool:
    """Tokens that stand on edge in a row, to be taken from its long side. By itself for those too small for a finger notch."""
    if cell["kind"] != "stack" or cell.get("over"):
        return False
    wish = cell.get("standing")
    return bool(wish) if wish is not None else max(content_size(cell)[:2]) < FINGER + 2 * LIP


def _facing(cell, turned: bool) -> bool:
    """Turned so that the side it is taken from has room for a finger, when only one way has that and nobody chose another."""
    if cell["kind"] != "stack":
        return turned
    if cell.get("turn") is not None:
        return bool(cell["turn"])
    a, b = (v >= FINGER + 2 * LIP for v in grip(cell))
    if a == b:
        return turned
    return a == (cell.get("reach") in ("left", "right"))


def _from_the_end(cell, turned: bool) -> bool:
    """True for one pile of tokens that a finger gets at from the end of the tray, where it lies outermost."""
    return (cell["kind"] == "stack" and not on_edge(cell) and cell.get("turn") is None
            and cell.get("reach", "auto") in ("auto", "left", "right") and grip(cell)[not turned] >= FINGER + 2 * LIP)


def heap_volume(cell) -> float:
    if cell["kind"] == "pieces":
        return cell["count"] * cell["w"] * cell["h"] * cell["l"] * 1.4
    a, b, c = cell["heap"]
    return (a * b * c if min(a, b, c) > 0 else cell["dl"] * 1e5) * AIR


def piece_rooms(cell, inside: float) -> List[Tuple[float, float]]:
    """[(width, depth)] of the smallest rooms that hold all figures, from narrow to wide. Empty: too low."""
    turn = cell.get("turn")
    found = figures.layouts((cell["w"], cell["l"], cell["h"]), max(1, int(cell["count"])), round(inside - HEAD, 3),
                           None if turn is None else bool(turn))
    return [(max(FINGERS, o.w + PIECE_EDGE), max(FINGERS, o.d + PIECE_EDGE)) for o in found]


def least_area(cell, inside: float) -> float:
    """Floor a heap needs. A few figures are laid in place; many are poured in, and lie less close."""
    if cell["kind"] == "pieces" and cell["count"] <= LAID:
        return 0.0
    return heap_volume(cell) / max(1.0, inside - HEAD)


SLOPE = 9.0                 # mm, an edge in the bottom of a heap: rounded, it has to reach past the slope above the foot
SKIN = 1.2                  # of a large edge in the bottom of a heap: hollow behind it
BOTTOMS = {"round": 1 - math.pi / 4, "chamfer": 0.5, "plain": 0.0}      # what such an edge takes of a square of its size


def slope(cell, inside: float) -> float:
    """Size of the edge chosen for the bottom of a heap, as far as the height allows. 0: none, or left to Omacad."""
    if cell["kind"] != "loose" or not BOTTOMS.get(cell.get("bottom")):
        return 0.0
    return min(cell.get("slope", SLOPE), 0.8 * max(0.0, inside - HEAD))


def slope_loss(cell, wide: float, deep: float, inside: float) -> float:
    """mm³ that the edge chosen for a heap's bottom takes from its compartment, at most."""
    each = BOTTOMS.get(cell.get("bottom"), 0.0) * slope(cell, inside) ** 2
    return each * (2 * (wide + deep) if cell.get("around") else max(wide, deep))


def slope_void(shape: str, size: float) -> float:
    """Side of the hollow triangle inside such an edge, whose skin is SKIN thick. 0: too small to be worth it."""
    side = (size if shape == "chamfer" else (2 - math.sqrt(2)) * size) - SKIN * math.sqrt(2)
    return side if side > 4.0 else 0.0


def slope_plastic(cell, wide: float, deep: float, inside: float) -> float:
    """mm³ of plastic in the edge chosen for a heap's bottom."""
    size = slope(cell, inside)
    if not size:
        return 0.0
    each = BOTTOMS[cell["bottom"]] * size ** 2 - slope_void(cell["bottom"], size) ** 2 / 2
    return each * (2 * (wide + deep) if cell.get("around") else max(wide, deep))


def along(cell, inside: float, across: float) -> float:
    """The least length of a poured compartment that is `across` wide; infinite when its sloped edges leave no room."""
    area, size = least_area(cell, inside), slope(cell, inside)
    if not size or not area:
        return area / across
    lost = BOTTOMS[cell["bottom"]] * size ** 2 / max(1.0, inside - HEAD)
    if cell.get("around"):
        return (area + 2 * lost * across) / (across - 2 * lost) if across > 2 * lost else math.inf
    long = area / (across - lost) if across > lost else math.inf
    return long if long >= across else (area + lost * across) / across


def full_heights(tray) -> List[float]:
    """Heights inside a tray where one of its piles, or a layer of figures, ends just under the top: no air above it."""
    from omacad.model.game_insert import cardfile
    out = set()
    for cell in tray["cells"]:
        if cardfile.way(cell):
            out |= set(cardfile.heights(cell))
        elif on_edge(cell):
            out.add(math.ceil(min(content_size(cell)[:2]) + HEAD))
        elif cell["kind"] in ("cards", "stack") and not cell.get("standing"):
            piles = [int(cell["piles"])] if cell["piles"] else range(1, 7)
            out |= {math.ceil(pile_height(cell, n) + HEAD) for n in piles}
        elif cell["kind"] == "pieces":
            out |= {math.ceil(n * (one + figures.OVER) + HEAD) for one in (cell["w"], cell["h"], cell["l"]) for n in (1, 2, 3)}
    return sorted(float(h) for h in out if h >= 8)


def _piles(cell, inside: float, turned: bool, rows: int, depth: Optional[float],
           wall: float, as_told: bool = False) -> Optional[List[Tuple[float, float, float, bool, int]]]:
    """(width, depth, height, notch, rows) of each well. Piles go two deep when `rows` says so or the depth allows it.
    Tokens turn a side with room for a finger to the front, unless they lie `as_told`."""
    from omacad.model.game_insert import cardfile
    if cardfile.is_filed(cell):                             # along the tray when there is one row
        found = cardfile.rows(cell, inside)
        one = next((r for r in found if r.along == found[0].along and (r.wide < r.tall) == turned), None)
        return one and [(one.w, one.d, one.h, False, 1)] * max(1, int(cell["piles"]))
    if cardfile.way(cell) == "two":
        w, d, h = cardfile.two(cell, turned)
        return None if h > inside + 1e-6 else [(w, d, h, True, 1)] * 2
    (a, b, t), play = content_size(cell), play_of(cell)
    if turned if as_told else _facing(cell, turned):
        a, b = b, a
    count = max(1, int(cell["count"]))
    if on_edge(cell):                              # as cards that stand, but with a notch in the row's long side
        short, long = min(a, b), max(a, b)
        if short + HEAD > inside:
            return None
        piles = int(cell["piles"]) or math.ceil(count * t * 1.08 / ROLL)
        row = max(math.ceil(count / piles) * t * 1.08 + 3.0, FINGER + 2 * LIP + CARD_PLAY)
        return [(row, long + CARD_PLAY, short + HEAD, True, 1)] * piles
    if cell["kind"] == "cards" and cell.get("standing"):    # on their long side, one behind the other along the tray
        short, long = min(a, b), max(a, b)
        if short + HEAD > inside:
            return None
        piles = max(1, int(cell["piles"]))
        return [(math.ceil(count / piles) * t * 1.08 + 3.0, long + CARD_PLAY, short + HEAD, False, 1)] * piles
    room, kinds = inside - HEAD + 1e-6, [(max(1, int(c["count"])), content_size(c)[2]) for c in layers(cell)]
    if any(t <= 0 or t > room for _, t in kinds):
        return None
    fewest = max(math.ceil(many / int(room / t)) for many, t in kinds)
    piles = int(cell["piles"]) or next((n for n in range(fewest, max(many for many, _ in kinds) + 1) if pile_height(cell, n) <= room), 0)
    if not piles or pile_height(cell, piles) > room:
        return None
    if depth is not None:
        rows = 2 if 2 * (b + play) + wall <= depth + 1e-6 else 1
    rows = min(rows, piles)
    return [(a + play, rows * (b + play) + (rows - 1) * wall, pile_height(cell, piles) + HEAD, True, rows)] * math.ceil(piles / rows)


def _needs(plan, tray, inside: float, depth: Optional[float], turned: bool, rows: int = 1) -> Optional[Tuple[List[Well], float]]:
    """The wells at their smallest for this height (and depth) inside, with the depth used. None: does not fit."""
    out: List[Well] = []
    for i, cell in enumerate(tray["cells"]):
        if cell["kind"] in ("cards", "stack"):
            piles = _piles(cell, inside, turned, rows, depth, plan["wall"])
            if i in (0, len(tray["cells"]) - 1) and _from_the_end(cell, turned):
                end = _piles(cell, inside, turned, rows, depth, plan["wall"], True)
                piles = end if end and len(end) == 1 and end[0][4] == 1 else piles
            if piles is None:
                return None
            out += [Well(i, w, d, h, True, notch, deep) for w, d, h, notch, deep in piles]
    need = max([w.d for w in out], default=0.0)
    for cell in tray["cells"]:
        if cell["kind"] == "pieces":
            rooms = piece_rooms(cell, inside)
            if not rooms:
                return None
            need = max(need, min(d for _w, d in rooms))
    if depth is None:
        depth = max(need, 30.0)
    if need > depth + 1e-6:
        return None
    for i, cell in enumerate(tray["cells"]):
        if cell["kind"] in ("loose", "pieces"):
            wide = FINGERS
            if cell["kind"] == "pieces":
                wide = min(w for w, d in piece_rooms(cell, inside) if d <= depth + 1e-6)
            long = along(cell, inside, depth)
            if long == math.inf:
                return None
            out.append(Well(i, max(wide, long), depth, inside, False))
    out.sort(key=lambda w: w.cell)
    return out, depth


def _around(plan) -> float:
    return 2 * (plan["wall"] + step(plan))


def smallest(plan, tray, inside: float, depth: Optional[float], turned: bool, rows: int = 1) -> Optional[Tuple[float, float, float]]:
    """Outer (w, d, h) of the smallest tray with this height inside."""
    got = _needs(plan, tray, inside, depth, turned, rows)
    if got is None:
        return None
    ws, deep = got
    wide = sum(w.w for w in ws) + plan["wall"] * (len(ws) - 1)
    return wide + _around(plan), deep + _around(plan), height_for(plan, tray, max([w.h for w in ws], default=5.0))


def wells(plan, tray, w: float, d: float, h: float) -> Optional[List[Well]]:
    """The tray's wells when it is w x d x h outside: room to spare goes to what is poured. None: too small."""
    if tray.get("layout"):
        from omacad.model.game_insert import design
        got = design.rooms(plan, tray, w, d, h)
        return None if got is None else got.wells
    inner_w, inner_d = w - _around(plan), d - _around(plan)
    best = None
    for turned in (False, True):
        got = _needs(plan, tray, headroom(plan, tray, h), inner_d, turned)
        if got is None:
            continue
        spare = inner_w - sum(x.w for x in got[0]) - plan["wall"] * (len(got[0]) - 1)
        if spare >= -1e-6 and (best is None or spare > best[0]):
            best = (spare, got[0])
    if best is None:
        return None
    spare, ws = best
    grow = [x for x in ws if not x.fixed] or ws
    total = sum(x.w for x in grow)
    x0 = plan["wall"] + step(plan)
    for well in ws:
        well.width = well.w + (spare * well.w / total if any(well is g for g in grow) else 0.0)
        well.x, well.y, well.depth = x0, plan["wall"] + step(plan), inner_d
        x0 += well.width + plan["wall"]
    return ws


def lift(plan, tray, h: float, well: Well) -> float:
    """How high above the floor the pile lies: just under the lid or the tray above, so that it cannot tumble when the box
    stands on its side."""
    if tray["cells"][well.cell].get("way"):
        return 0.0
    air = headroom(plan, tray, h) - 0.2 - well.h
    wish = tray["cells"][well.cell].get("raised")           # None: as it is best
    if not well.fixed or tray["cells"][well.cell].get("shape") == "own" or tray["cells"][well.cell].get("over") or wish is False or wish is None and plan.get("compact"):
        return 0.0
    if wish is None and well.width:
        w, d = pile_size(plan, well)
        x0, y0, x1, y1 = pile_places(plan, well)[0]
        if max(x1 - x0 - w, y1 - y0 - d) / 2 > WIDE:
            return 0.0
    return air if air > (1.0 if wish else LIFT_FROM) and (well.notch or wish) else 0.0


def can_spill(cell) -> bool:
    """Small things that can fall out of an open tray; an empty compartment has none."""
    return cell["kind"] != "cards" and not (cell["kind"] == "loose" and heap_volume(cell) <= 0)


def pile_places(plan, well: Well) -> List[Tuple[float, float, float, float]]:
    """(x0, y0, x1, y1) of the room of each pile in a fixed well: one, or two behind each other with a wall between."""
    y0 = well.y
    each = (well.depth - (well.rows - 1) * plan["wall"]) / well.rows
    return [(well.x, y0 + r * (each + plan["wall"]), well.x + well.width, y0 + r * (each + plan["wall"]) + each)
            for r in range(well.rows)]


def pile_size(plan, well: Well) -> Tuple[float, float]:
    """Width and depth one pile needs, its play included."""
    return well.w, (well.d - (well.rows - 1) * plan["wall"]) / well.rows


# ---- places ---------------------------------------------------------------------------------------------------------
@dataclass
class Placed:
    """A tray where it stands: x0..x1, y0..y1 in the box, z from the trays below it."""
    index: int              # in plan["places"]
    place: dict
    tray: dict
    x0: float
    y0: float
    x1: float
    y1: float
    z: float = 0.0
    held: bool = True       # stands steadily on what is below it
    nested: bool = False    # its foot is down in a rim: it cannot slide
    below: tuple = ()       # indices of what it stands over

    @property
    def top(self) -> float:
        return self.z + self.place["h"]

    @property
    def label(self) -> str:
        copy_no = self.place.get("copy", 0)
        return f"{self.tray['name']} {copy_no + 1}" if self.tray["per_player"] else self.tray["name"]

    def overlaps(self, o: "Placed", by: float = 0.05) -> bool:
        return self.x0 < o.x1 - by and o.x0 < self.x1 - by and self.y0 < o.y1 - by and o.y0 < self.y1 - by


def player_colors(plan) -> List[str]:
    """Names of all colours, in the order of the players: first what is chosen in plan["player_colors"], then the usual ones."""
    chosen = [c for c in plan.get("player_colors") or () if c in PLAYER_COLORS]
    return list(dict.fromkeys([*chosen, *PLAYER_COLORS]))


def set_player_color(plan, player: int, color: str):
    """The player who had this colour gets the other one instead."""
    names = player_colors(plan)
    other = names.index(color)
    names[player], names[other] = names[other], names[player]
    plan["player_colors"] = names


def players_rgb(plan) -> List[Tuple[float, float, float]]:
    """One colour for each player in the game."""
    names = player_colors(plan)
    return [PLAYER_COLORS[names[i % len(names)]] for i in range(max(1, int(plan["players"])))]


def copies(plan, tray) -> int:
    if tray.get("bag"):
        return 0                                            # no tray at all
    return max(1, int(plan["players"])) if tray["per_player"] else 1


def footprint(place) -> Tuple[float, float]:
    """Size in the box's x and y: w and d are the tray's own."""
    return (place["d"], place["w"]) if place["turned"] else (place["w"], place["d"])


def arrange_needed(plan) -> bool:
    """True when a tray (or one player's copy) has no place, or a place no tray."""
    want = {(t["id"], i) for t in plan["trays"] for i in range(copies(plan, t))}
    return want != {(p["tray"], p["copy"]) for p in plan["places"]}


def _common(a, b) -> Optional[tuple]:
    """Where two rectangles (x0, y0, x1, y1) lie over each other."""
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def _steady(rects, x: float, y: float, margin: float = 3.0) -> bool:
    """True when the point is well inside the hull of the rectangles something stands on."""
    points = sorted({(px, py) for r in rects for px in (r[0], r[2]) for py in (r[1], r[3])})

    def half(points):
        out = []
        for p in points:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    hull = half(points) + half(points[::-1])
    if len(hull) < 3:
        return False
    for (ax, ay), (bx, by) in zip(hull, hull[1:] + hull[:1]):        # counter clockwise: the inside is to the left
        if (bx - ax) * (y - ay) - (by - ay) * (x - ax) <= margin * math.hypot(bx - ax, by - ay):
            return False
    return True


def settle(plan) -> List[Placed]:
    """Every tray with its height in the box: each stands on what lies on lower levels under it."""
    trays = {t["id"]: t for t in plan["trays"]}
    out = []
    for i, p in enumerate(plan["places"]):
        if p["tray"] in trays:
            w, d = footprint(p)
            out.append(Placed(i, p, trays[p["tray"]], p["x"], p["y"], p["x"] + w, p["y"] + d))
    wall, s = plan["wall"], step(plan)
    done: List[Placed] = []
    for me in sorted(out, key=lambda o: o.place["level"]):
        under = [o for o in done if o.place["level"] < me.place["level"] and me.overlaps(o)]
        outline = (me.x0, me.y0, me.x1, me.y1)
        mine = slides(plan, me.tray)
        foots = clicks(plan, me.tray)
        inset = wall + SLIDE_IN if foots else plan["chamfer"] if mine else s
        foot = (me.x0 + inset, me.y0 + inset, me.x1 - inset, me.y1 - inset)
        rests, into = [], []                                # (height, [rectangles it stands on])
        for o in under:
            edge = wall
            if slides(plan, o.tray):                        # its lid's edge carries too, and inside that the lid's plate
                edge = wall + 2.3
                same = foots and me.place["turned"] == o.place["turned"] and max(abs(me.x0 - o.x0), abs(me.y0 - o.y0), abs(me.x1 - o.x1), abs(me.y1 - o.y1)) < 0.2 - 1e-6
                clear = edge if same else edge + 0.5            # only a foot of the same size has grooves for the lid's bumps
                room = (o.x0 + clear, o.y0 + clear, o.x1 - clear, o.y1 - clear)
                lies = foot if foots else outline
                if not me.tray["spacer"] and lies[0] >= room[0] and lies[1] >= room[1] and lies[2] <= room[2] and lies[3] <= room[3]:
                    rests.append((o.top - SLIDE_NEST, [foot]))
                    if same:
                        into.append(o.top - SLIDE_NEST)
                    continue
            ring = [(o.x0, o.y0, o.x1, o.y1)]               # a pile of boards carries everywhere, a tray on its rim
            if not o.tray.get("pile"):
                ring = [(o.x0, o.y0, o.x0 + edge, o.y1), (o.x1 - edge, o.y0, o.x1, o.y1),
                        (o.x0 + edge, o.y0, o.x1 - edge, o.y0 + edge), (o.x0 + edge, o.y1 - edge, o.x1 - edge, o.y1)]
            on = lambda shape: [c for c in (_common(shape, r) for r in ring) if c]
            on_rim = on(foot)
            if me.tray["spacer"] or o.tray["spacer"]:              # frames have no foot and take none
                rests.append((o.top, on(outline) if me.tray["spacer"] else on_rim))
            elif sum((c[2] - c[0]) * (c[3] - c[1]) for c in on_rim) > 0.05:
                rests.append((o.top, on_rim))
            elif mine or slides(plan, o.tray):              # the slanted foot would wedge in the rim: nothing to stand on
                rests.append((o.top, []))
            else:                                                   # the foot goes down into the rim
                rests.append((o.top - sink(), on(outline)))
                into.append(o.top - sink())
        me.below = tuple(o.index for o in under)
        if rests:
            me.z = max(z for z, _ in rests)
            me.nested = any(z > me.z - 0.3 for z in into)
            me.held = _steady([c for z, found in rests if z > me.z - 0.3 for c in found], (me.x0 + me.x1) / 2, (me.y0 + me.y1) / 2)
        done.append(me)
    return sorted(done, key=lambda o: o.index)


def spills_below(plan, me: Placed, all_placed: List[Placed]) -> bool:
    """True when something under this tray is open and small enough to come up through a hole in its floor."""
    return any(not o.tray["lid"] and not o.tray["spacer"] and any(can_spill(c) for c in o.tray["cells"])
               for o in all_placed if o.index in me.below)


# ---- what is wrong --------------------------------------------------------------------------------------------------
@dataclass
class Check:
    level: str              # "error", "warning", or "note": good to know, nothing wrong
    text: str
    places: tuple = ()      # indices in plan["places"]
    shut: bool = False      # a pile nobody can reach
    cut: bool = False       # made in pieces


def usable(plan) -> Tuple[float, float, float]:
    """The room for trays: inside the box, under the boards, the rule book and small parts in bags."""
    return plan["box"][0], plan["box"][1], plan["box"][2] - plan["top"] - bags_height(plan)


def share(plan) -> int:
    """How many trays on top of each other fill the box: 2 when each takes half of the height. 1 when they take all of it, or stay small."""
    return 1 if plan.get("compact") else max(1, int(plan.get("share", 1)))


def steps_up(plan) -> List[float]:
    """The heights a tray that fills its share of the box can have: one share, two on top of each other, up to the whole height."""
    many, room = share(plan), usable(plan)[2] - 0.5
    return [room * (k / many) for k in range(1, many + 1)]


def step_for(plan, h: float) -> float:
    """The lowest of those heights that is at least `h`."""
    steps = steps_up(plan)
    return next((s for s in steps if s >= h - 0.02), steps[-1])


def bags_height(plan) -> float:
    """How high the parts kept in bags lie, spread out flat on top of the trays."""
    volume = thick = 0.0
    for tray in plan["trays"]:
        for cell in map(bare, contents(tray)) if tray.get("bag") else ():
            a, b, t = content_size(cell)
            many = max(1, int(plan["players"])) if tray["per_player"] else 1
            volume += many * (heap_volume(cell) if cell["kind"] in ("loose", "pieces") else a * b * t * cell["count"] * 1.4)
            thick = max(thick, t)
    return max(thick, volume / max(1.0, plan["box"][0] * plan["box"][1] * 0.7)) + 0.5 if volume else 0.0


def free_room(plan, placed: List[Placed]) -> Tuple[float, float, float]:
    """The largest empty block from the box's floor up to the boards, where frames may stand: room for more."""
    lx, ly, lz = usable(plan)
    there = [a for a in placed if not a.tray["spacer"] or a.tray.get("pile")]
    xs = sorted({0.0, lx} | {round(v, 2) for a in there for v in (a.x0, a.x1)})
    ys = sorted({0.0, ly} | {round(v, 2) for a in there for v in (a.y0, a.y1)})
    best = (0.0, 0.0, 0.0)
    for i, x0 in enumerate(xs):
        for x1 in xs[i + 1:]:
            column = sorted((a.y0, a.y1) for a in there if a.x0 < x1 - 0.05 and a.x1 > x0 + 0.05)
            y = 0.0
            for lo, hi in column + [(ly, ly)]:
                if (x1 - x0) * (lo - y) > best[0] * best[1]:
                    best = (x1 - x0, lo - y, lz)
                y = max(y, hi)
    return best


def _free(me: Placed, others: List[Placed], axis: int, size: float) -> float:
    """How far the tray can slide along x (0) or y (1) between its neighbours or the box."""
    lo, hi, a0, a1 = (me.x0, me.x1, me.y0, me.y1) if axis == 0 else (me.y0, me.y1, me.x0, me.x1)
    left, right = lo, size - hi
    for o in others:
        if o is me or min(o.top, me.top) - max(o.z, me.z) < 1.5:
            continue
        olo, ohi, b0, b1 = (o.x0, o.x1, o.y0, o.y1) if axis == 0 else (o.y0, o.y1, o.x0, o.x1)
        if min(a1, b1) - max(a0, b0) < 1.0:
            continue
        if ohi <= lo + 0.05:
            left = min(left, lo - ohi)
        if olo >= hi - 0.05:
            right = min(right, olo - hi)
    return max(0.0, left) + max(0.0, right)


def checks(plan, placed: Optional[List[Placed]] = None) -> List[Check]:
    from omacad.model.game_insert import boards, design
    placed = settle(plan) if placed is None else placed
    lx, ly, lz = usable(plan)
    out = []
    if min(lx, ly, lz) <= 0:
        return [Check("error", "The boards on top leave no height for trays.")]
    if boards.too_large(plan):
        out.append(Check("error", f"{', '.join(boards.too_large(plan))} on top: larger than the box."))
    if arrange_needed(plan):
        out.append(Check("warning", "Some trays have no place yet: tick \"Arrange by itself\"."))
    airy, single = [], bool(plan.get("single"))             # there is no box around a single tray
    for a in placed:
        w, d, h = a.place["w"], a.place["d"], a.place["h"]
        me = (a.index,)
        if not single and (a.x0 < -0.01 or a.y0 < -0.01 or a.x1 > lx + 0.01 or a.y1 > ly + 0.01):
            out.append(Check("error", f"{a.label} reaches outside the box.", me))
        if a.top > lz + 0.01:
            out.append(Check("error", f"{a.label} is {a.top - lz:.1f} mm too high under the boards.", me))
        if not a.tray.get("pile"):
            size = " × ".join(f"{v:g}" for v in bed(plan)[:2])
            if tray_height(plan, a.tray, h) > bed(plan)[2]:
                out.append(Check("error", f"{a.label} is higher than the printer ({bed(plan)[2]:g} mm).", me))
            elif not fits_bed(plan, w, d) and splits(plan):
                out.append(Check("warning", f"{a.label} is larger than the build plate ({size} mm): it{' and its lid are' if a.tray['lid'] else ' is'} "
                                 "made in pieces with a dovetail, to glue together.", me, cut=True))
            elif not fits_bed(plan, w, d):
                out.append(Check("error", f"{a.label} is larger than the build plate ({size} mm).", me))
        ws = [] if a.tray["spacer"] else wells(plan, a.tray, w, d, h)
        if ws is None:
            out.append(Check("error", f"{a.label} is too small for its contents.", me))
        elif a.place["copy"] == 0:
            shut = {x.cell for x in ws if x.fixed and x.notch and a.tray["cells"][x.cell].get("reach", "auto") != "none"
                    and None in design.reach(plan, a.tray, x, w, d)}
            tight = {}
            for x in ws:
                cell = a.tray["cells"][x.cell]
                for side in design.reach(plan, a.tray, x, w, d) if x.fixed and x.notch else ():
                    if side and design.opening_at(plan, cell, x, side) < FINGER - 0.01:
                        tight[x.cell] = design.opening_at(plan, cell, x, side)
            out += [Check("warning", f"The finger notch for {title(a.tray['cells'][i])} in {a.label} is only {mm:.0f} mm wide, and a finger needs "
                          f"{FINGER:.0f}: take them from a longer side, or " + ("give the narrow ones a compartment of their own."
                          if a.tray["cells"][i].get("over") else "let them stand on edge."), me, True) for i, mm in sorted(tight.items())]
            out += [Check("warning", f"{title(a.tray['cells'][i])} in {a.label} lies in the middle, with no side to take it "
                          "from: move it, or choose a side.", me, True) for i in sorted(shut)]
            for cell in a.tray["cells"]:
                for one, under, more in slack(cell):
                    out.append(Check("note", f"{one} can slide {more:.0f} mm on top of {under}, which are larger. At the bottom they get a hole "
                                     "of their own size.", me))
        if ws and a.place["copy"] == 0 and not a.tray["spacer"]:
            from omacad.model.game_insert import marks, solids
            out += [Check("note", f"No room for the name \"{text}\" in the bottom of its compartment in {a.label}: write a shorter one "
                          "in Design the trays.", me) for text in marks.find(plan, a.tray, w, d, h, ws)[1]]
            for text in solids.homeless(plan, a.tray, w, d, h):
                out.append(Check("warning", f"No room for the label \"{text}\" in the sides of {a.label}: choose another side, or "
                                 "put the text on the lid.", me))
        if not a.held:
            out.append(Check("error", f"{a.label} does not stand steadily on what is below it.", me))
        for b in placed:
            if b.index > a.index and a.place["level"] == b.place["level"] and a.overlaps(b):
                out.append(Check("error", f"{a.label} and {b.label} overlap.", (a.index, b.index)))
        if single:
            continue
        slide = max(_free(a, placed, 0, lx), _free(a, placed, 1, ly))
        if slide > 4.0 and not a.nested:
            out.append(Check("note" if a.tray["spacer"] and not a.tray.get("pile") else "warning", f"{a.label} can slide {slide:.0f} mm.", me))
        above = [b for b in placed if a.index in b.below]
        if not above and not a.tray["spacer"]:
            up = lz - a.top
            loose = not a.tray["lid"] and any(can_spill(c) for c in a.tray["cells"])
            if loose:
                out.append(Check("warning", f"{a.label} has no lid: its contents can fall out when the box is on its side.", me))
            if up > 3.0:
                airy.append((a, up))
    if share(plan) > 1:
        one = steps_up(plan)[0]
        for a in placed:
            if not a.tray["spacer"] and a.place["copy"] == 0 and a.place["h"] > one + 3.0:
                out.append(Check("note", f"{a.label} is higher than 1/{share(plan)} of the box: its contents need {a.place['h']:.0f} mm, "
                                 f"and 1/{share(plan)} is {one:.0f} mm. More piles may help.", (a.index,)))
    if airy and share(plan) > 1:
        out.append(Check("note", f"There is {max(up for _, up in airy):.0f} mm left for more trays above {len(airy)} of the trays. Until it "
                         "is filled, store the box lying flat.", (airy[0][0].index,)))
    elif airy and plan.get("compact"):
        out.append(Check("note", f"There is up to {max(up for _, up in airy):.0f} mm of air above {len(airy)} of the trays. Store the box "
                         "lying flat, or choose Fill the box.", (airy[0][0].index,)))
    else:
        out += [Check("warning", f"{a.label} has {up:.0f} mm of air above it.", (a.index,)) for a, up in airy]
    order = {"error": 0, "warning": 1, "note": 2}
    return sorted(out, key=lambda c: order[c.level])
