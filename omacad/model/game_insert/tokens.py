"""Tokens in piles: their shapes, and one tray for all of them or one for each kind.

plan["tokens"] is "one", "each" or "own" (left as the trays were put together by hand). A tray whose compartments Omacad has
laid out in rows has the same tree in "made" as in "layout"; once it is changed by hand they differ, and it is left alone.

Several kinds can lie in the same pile: the lowest has the compartment, and the others are in its cell["over"], from the bottom up."""
import json
import math
from functools import lru_cache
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


def is_cradled(cell) -> bool:
    """True for piles that lie in a hole of the token's own shape; a row on edge stands between straight walls."""
    if cell.get("over"):                                        # also when each kind needs a hole of another size
        return any(is_held(form_of(c)) for c in P.layers(cell)) or any(
            abs(a - b) > 0.01 for size in zip(*P.layer_rooms(cell)) for a, b in zip(size, size[1:]))
    return is_held(form_of(cell)) and not P.on_edge(cell)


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


def holes(cell, w: float, d: float) -> List[m3d.CrossSection]:
    """The hole for each kind in a pile, from the bottom up, around 0, 0 in its room of w x d. All below have to pass through it."""
    out = []
    for one, a, b in P.layers_in(cell, w, d):
        hole = hold(form_of(one), a, b, P.play_of(one))
        out.append(out[-1] + hole if out else hole)
    return out


def faces(cell, w: float, d: float) -> List[List[Tuple[float, float]]]:
    """Outline of each kind in a pile, from the bottom up, around 0, 0 in its room of w x d."""
    return [outline("rect" if P.on_edge(one) and not cell.get("over") else form_of(one), a - P.play_of(one), b - P.play_of(one))
            for one, a, b in P.layers_in(cell, w, d)]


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
            for x0, y0, x1, y1 in P.pile_places(plan, well):
                for face in faces(cell, *P.pile_size(plan, well)):
                    yield [((x0 + x1) / 2 + x, (y0 + y1) / 2 + y) for x, y in face]


# ---- several kinds in one pile --------------------------------------------------------------------------------------
COMPARTMENT = ("id", "piles", "reach", "raised", "turn", "hole", "tag", "tag_side", "mark", "marks")       # stays when another kind gets lowest


def _index(tray, cell) -> int:
    return next(i for i, c in enumerate(tray["cells"]) if any(one is cell for one in (c, *c.get("over", ()))))


def lowest(tray, cell) -> dict:
    """The kind at the bottom of the pile that this one lies in: its compartment."""
    return tray["cells"][_index(tray, cell)]


def pile_of(tray, cell) -> List[dict]:
    """The kinds in its pile, from the bottom up."""
    base = lowest(tray, cell)
    return [base, *base.get("over", ())]


def _set_pile(tray, index: int, pile: List[dict]) -> None:
    base = tray["cells"][index]
    own = {k: base.pop(k) for k in COMPARTMENT if k in base}
    for c in (base, *base.pop("over", ()), *pile):
        for k in (*COMPARTMENT, "standing"):
            c.pop(k, None)
        c["piles"] = 0
    pile[0].update(own)
    if len(pile) > 1:
        pile[0]["over"] = pile[1:]
    tray["cells"][index] = pile[0]


def take_off(tray, cell) -> None:
    """Takes one kind out of the tray. What lay under and over it stays in the compartment."""
    index, pile = _index(tray, cell), pile_of(tray, cell)
    if len(pile) == 1:
        del tray["cells"][index]
    else:
        _set_pile(tray, index, [c for c in pile if c is not cell])


def put_on(plan, cell, under) -> None:
    """Lets one kind lie on top of another, in its pile. What lay on that one then lies on this."""
    tray_of = lambda what: next(t for t in plan["trays"] if any(c is what for c in P.contents(t)))
    src, dst = tray_of(cell), tray_of(under)
    take_off(src, cell)
    pile = pile_of(dst, under)
    pile.insert(next(i for i, c in enumerate(pile) if c is under) + 1, cell)
    _set_pile(dst, _index(dst, under), pile)
    dst["lid"] = dst["lid"] or src["lid"]
    if not src["cells"]:
        plan["trays"] = [t for t in plan["trays"] if t is not src]
        plan["places"] = [p for p in plan["places"] if p["tray"] != src["id"]]


def put_lowest(tray, cell) -> None:
    _set_pile(tray, _index(tray, cell), [cell, *(c for c in pile_of(tray, cell) if c is not cell)])


def put_down(plan, tray, cell) -> None:
    """Out of its pile, to a compartment of its own."""
    take_off(tray, cell)
    if plan.get("tokens") == "each":
        P.new_tray(plan, cell["name"], [cell], lid=tray["lid"], per_player=tray["per_player"])
    else:
        tray["cells"].append(cell)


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


def air(plan, tray, w: float, d: float, h: float) -> List[Tuple[str, float]]:
    """[(name, ml)] of the room beside and above the piles in a tray they share with something poured: what they get only because
    their compartments must fit in with the others."""
    wells = P.wells(plan, tray, w, d, h) or []
    if all(x.fixed for x in wells):
        return []
    inside, out = P.headroom(plan, tray, h), {}
    for x in wells:
        if x.fixed:
            out[x.cell] = out.get(x.cell, 0.0) + max(0.0, x.width * x.depth * inside - x.w * x.d * x.h) / 1000.0
    return [(tray["cells"][i]["name"], ml) for i, ml in sorted(out.items())]


def air_told(plan, placed, tray) -> str:
    """The air around the piles in words, or nothing for a tray without piles and heaps together."""
    place = next((a.place for a in placed if a.tray["id"] == tray["id"]), None)
    found = air(plan, tray, *(place[k] for k in "wdh")) if place and not tray["spacer"] else []
    if not found:
        return ""
    each = ", ".join(f"{name} {ml:.0f} ml" for name, ml in found)
    total = f" In all {sum(ml for _name, ml in found):.0f} ml." if len(found) > 1 else ""
    return f"Air around the piles, to fit in beside what lies loose: {each}.{total}"


# ---- one tray for all -----------------------------------------------------------------------------------------------
def _rows(rows) -> dict:
    parts = [{"cell": r[0]["id"]} if len(r) == 1 else {"dir": "x", "parts": [{"cell": c["id"]} for c in r]} for r in rows]
    return parts[0] if len(parts) == 1 else {"dir": "y", "parts": parts}


def _width(cell) -> float:
    """About how wide its compartment gets, to share the kinds between rows."""
    if cell["kind"] == "loose":
        return max(P.FINGERS, P.heap_volume(cell) / (25.0 * 40.0))
    return math.ceil(P.pile_height(cell, 1) / 25.0) * P.content_size(cell)[0]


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


def _best(plan, tray, sized):
    """The (tree, depth) of the lightest (or smallest, when the trays fill the box) that fits in the box, out of [(size, tree, depth)]. None: there is none."""
    from omacad.model.game_insert import nest, pack, weight

    def cost(size, tree):
        if not plan.get("compact"):
            return nest.cost_of(*size)
        return weight.plastic(plan, {**tray, "layout": tree, "made": tree}, *size) * pack.narrow(*size[:2]) + pack.height_cost(plan) * size[2]
    long, short = sorted(P.usable(plan)[:2], reverse=True)
    found = [(cost(size, tree), n, tree, deep) for n, (size, tree, deep) in enumerate(sized)
             if size and max(size[:2]) <= long and min(size[:2]) <= short]
    return min(found)[2:] if found else None


def _in_rows(plan, tray, ways, high):
    from omacad.model.game_insert import pack
    for tree in map(_rows, ways):
        for size in pack.options_in(plan, {**tray, "layout": tree, "made": tree}, high):
            yield size, tree, 0.0


def _back_to_back(plan, tray, high):
    from omacad.model.game_insert import design, nest, pack
    room, bed = P.usable(plan), [v - P.BED_EDGE for v in P.bed(plan)[:2]]
    space = min(max(room[:2]), max(bed)), min(min(room[:2]), min(bed))
    heights = pack.heights(plan, tray, high)
    for tree, deep, inside in nest.trees(plan, tray, heights, space):
        got = design.size_at(plan, {**tray, "layout": tree, "made": tree}, inside, deep)
        if got and got[0][2] <= high:
            yield got[0], tree, got[1]


@lru_cache(maxsize=64)
def _arranged(key: str) -> str:
    """The best (tree, depth) for a tray, as JSON both ways: the same contents are asked for after every change elsewhere."""
    from omacad.model.game_insert import pack
    plan, tray = json.loads(key)
    cells = sorted(tray["cells"], key=lambda c: -max(P.content_size(c)[:2]))
    for high in pack.rooms(plan, tray):
        found = (_best(plan, tray, [*_back_to_back(plan, tray, high), *_in_rows(plan, tray, _splits(cells), high)])
                 or _best(plan, tray, _in_rows(plan, tray, _many_rows(cells), high)))
        if found:
            return json.dumps(found)
    return json.dumps((_rows([cells]), 0.0))


def _key(plan, tray) -> str:
    """All that decides how a tray is laid out, without names and texts."""
    words = ("name", "mark", "marks")
    cells = [{k: v for k, v in c.items() if k not in words} for c in tray["cells"]]
    if P.marked(plan, tray):                                    # the floor is thicker, whatever they say
        cells[0]["mark"] = "x"
    rest = {k: v for k, v in plan.items() if k not in ("trays", "places", "marks", "boards", "player_colors")}
    bags = [t for t in plan["trays"] if t.get("bag")]           # they take height
    return json.dumps(({**rest, "marks": False, "trays": bags}, {**{k: v for k, v in tray.items() if k not in ("name", "color", "label")}, "cells": cells}))


def lay_out(plan) -> None:
    """Compartments back to back for trays with several kinds of tokens, worked out again after every change."""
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
        tray.pop("deep", None)
        tray["layout"], tray["deep"] = json.loads(_arranged(_key(plan, {k: v for k, v in tray.items() if k not in ("layout", "made")})))
        tray["made"] = tray["layout"]
