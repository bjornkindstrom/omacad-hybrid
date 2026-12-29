"""Tokens in piles: their shapes, and one tray for all of them or one for each kind.

plan["tokens"] is "one", "each" or "own" (left as the trays were put together by hand). A tray whose compartments Omacad has
laid out in rows has the same tree in "made" as in "layout"; once it is changed by hand they differ, and it is left alone."""
import math
from typing import Iterator, List, Tuple, Union

import manifold3d as m3d

from omacad.model.game_insert import plan as P

SHAPES = {"round": "Round", "hex": "Hexagon", "square": "Square", "rect": "Rectangle", "own": "Own shape"}
EXAMPLE = ((-0.5, 0.55), (-0.5, -0.1), (-0.36, -0.36), (0.0, -0.6), (0.36, -0.36), (0.5, -0.1), (0.5, 0.55), (0.2, 0.42), (0.0, 0.6),
           (-0.2, 0.42))                                        # shown for "own" where there is no token yet
Form = Union[str, tuple]    # one of SHAPES, or the points of an own outline
LARGEST = 100.0             # longer things are boards, not tokens to be gathered in a tray


def shape_of(cell) -> str:
    return cell.get("shape", "rect") if cell["kind"] == "stack" else "rect"


def form_of(cell) -> Form:
    """What `outline` draws the token from."""
    shape = shape_of(cell)
    return shape if shape != "own" else tuple(map(tuple, cell["outline"])) if cell.get("outline") else "square"


def is_held(form: Form) -> bool:
    """True for tokens that get a hole of their own shape."""
    return form not in ("square", "rect")


def outline(shape: Form, w: float, d: float) -> List[Tuple[float, float]]:
    """The token seen from above, counter clockwise around 0, 0, inside w x d. A hexagon's points lie along the longer side,
    and an own outline is turned a quarter when that is how it fits."""
    if shape == "own":
        shape = EXAMPLE
    if isinstance(shape, tuple):
        size = lambda pts: [max(v) - min(v) for v in zip(*pts)]
        a, b = size(shape)
        if (a - b) * (w - d) < 0:
            shape, a, b = [(-y, x) for x, y in shape], b, a
        return [(x * w / a, y * d / b) for x, y in shape]
    if shape == "round":
        r = min(w, d) / 2
        return [(r * math.cos(a), r * math.sin(a)) for a in (2 * math.pi * i / 64 for i in range(64))]
    if shape == "hex":
        r, first = min(w, d) / math.sqrt(3), 0.0 if w > d else math.pi / 6
        return [(r * math.cos(a), r * math.sin(a)) for a in (first + math.pi * i / 3 for i in range(6))]
    return [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]


def hold(form: Form, w: float, d: float, play: float) -> m3d.CrossSection:
    """The hole for the token around 0, 0, inside w x d: its outline with the same play all around. Beside an own outline nothing
    thinner than 3 mm is left standing into the hole."""
    if not isinstance(form, tuple):
        return m3d.CrossSection([outline(form, w, d)])
    turn = m3d.JoinType.Round
    own = m3d.CrossSection([outline(form, w - play, d - play)]).offset(play / 2, turn, 2.0, 48)
    return (own.offset(1.5, turn, 2.0, 48).offset(-1.5, turn, 2.0, 48) + own) ^ m3d.CrossSection.square([w, d], True)


def dent(hole: m3d.CrossSection, w: float, d: float, half: float, back: bool) -> float:
    """How far in from the front (or back) of w x d the hole begins where a finger comes: `half` to each side of the middle."""
    there = hole ^ m3d.CrossSection.square([2 * half, 2 * d], True)
    if there.is_empty():
        return 0.0
    _, low, _, high = there.bounds()
    return max(0.0, d / 2 - high if back else low + d / 2)


def outlines(plan, tray, wells) -> Iterator[List[Tuple[float, float]]]:
    """Every pile of tokens from above, in the tray's own mm."""
    for well in wells:
        cell = tray["cells"][well.cell]
        if cell["kind"] == "stack":
            w, d = (v - P.play_of(cell) for v in P.pile_size(plan, well))
            for x0, y0, x1, y1 in P.pile_places(plan, well):
                yield [((x0 + x1) / 2 + x, (y0 + y1) / 2 + y) for x, y in outline(form_of(cell), w, d)]


# ---- which tray -----------------------------------------------------------------------------------------------------
def only_tokens(tray) -> bool:
    """A tray with nothing but tokens and cubes in it."""
    return bool(tray["cells"]) and not tray["spacer"] and not tray.get("bag") and all(
        c["kind"] in ("stack", "loose") and max(P.content_size(c)[:2]) <= LARGEST for c in tray["cells"])


def gather(plan) -> None:
    """All tokens into one tray, and what each player has of their own into one for each player. Trays shared with cards or
    figures were put together on purpose, and stay."""
    plan["tokens"] = "one"
    for own in (False, True):
        trays = [t for t in plan["trays"] if only_tokens(t) and t["per_player"] == own]
        if len(trays) < 2:
            continue
        first, rest = trays[0], trays[1:]
        if first["name"] in {c["name"] for c in first["cells"]}:
            first["name"] = "Tokens"
        for t in rest:
            first["cells"] += t["cells"]
            first["lid"] = first["lid"] or t["lid"]
        for k in ("layout", "made", "least"):
            first.pop(k, None)
        gone = {t["id"] for t in rest}
        plan["trays"] = [t for t in plan["trays"] if t["id"] not in gone]
        plan["places"] = [p for p in plan["places"] if p["tray"] not in gone]


def apart(plan) -> bool:
    """A tray for each kind of token. True when something was moved."""
    plan["tokens"] = "each"
    shared = [t for t in plan["trays"] if only_tokens(t) and len(t["cells"]) > 1]
    for t in shared:
        for cell in t["cells"][1:]:
            P.new_tray(plan, cell["name"], [cell], lid=t["lid"], per_player=t["per_player"])
        t["cells"] = t["cells"][:1]
        t["name"] = t["cells"][0]["name"]
        for k in ("layout", "made", "least"):
            t.pop(k, None)
    return bool(shared)


# ---- one tray for all -----------------------------------------------------------------------------------------------
def _rows(rows) -> dict:
    parts = [{"cell": r[0]["id"]} if len(r) == 1 else {"dir": "x", "parts": [{"cell": c["id"]} for c in r]} for r in rows]
    return parts[0] if len(parts) == 1 else {"dir": "y", "parts": parts}


def _width(cell) -> float:
    """About how wide its compartment gets, to share the kinds between rows."""
    if cell["kind"] == "loose":
        return max(P.FINGERS, P.heap_volume(cell) / (25.0 * 40.0))
    w, _, t = P.content_size(cell)
    return math.ceil(cell["count"] * t / 25.0) * w


def _splits(cells) -> Iterator[List[list]]:
    """The kinds in one row, and in two in every way: from both rows one gets at the tokens from outside."""
    yield [cells]
    for i in range(1, len(cells)):
        yield [cells[:i], cells[i:]]


def _many_rows(cells) -> Iterator[List[list]]:
    total = sum(map(_width, cells))
    for many in range(3, min(len(cells), 6) + 1):
        rows, used = [[] for _ in range(many)], 0.0
        for c in cells:
            rows[min(many - 1, int(used / total * many))].append(c)
            used += _width(c)
        yield [r for r in rows if r]


def _best(plan, tray, ways):
    """The layout with the smallest and squarest tray that fits in the box. None: there is none."""
    from omacad.model.game_insert import pack
    long, short = sorted(P.usable(plan)[:2], reverse=True)
    found = []
    for rows in ways:
        tree = _rows(rows)
        for w, d, h in pack.options(plan, {**tray, "layout": tree, "made": tree}):
            if max(w, d) <= long and min(w, d) <= short:
                found.append((w * d * h + 5.0 * abs(w - d) * h, len(found), tree))
    return min(found)[2] if found else None


def lay_out(plan) -> None:
    """Compartments in rows for trays with several kinds of tokens, worked out again after every change."""
    from omacad.model.game_insert import design
    for tray in plan["trays"]:
        made = tray.get("made")
        if made and tray.get("layout") not in (None, made):         # changed by hand
            del tray["made"]
            continue
        if len(tray["cells"]) < 2 or not only_tokens(tray):
            if made:
                tray.pop("layout", None)
                del tray["made"]
            continue
        if not made and (plan.get("tokens") != "one" or tray.get("layout")):
            continue
        tray.pop("layout", None)
        design.start(tray)                                          # names for its compartments
        cells = sorted(tray["cells"], key=lambda c: -max(P.content_size(c)[:2]))
        tray["layout"] = _best(plan, tray, _splits(cells)) or _best(plan, tray, _many_rows(cells)) or _rows([cells])
        tray["made"] = tray["layout"]
