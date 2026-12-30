"""A tray's own design: which compartment lies where, made by hand but never smaller than the contents need.

`tray["layout"]` is a tree. A leaf is {"cell": id}; a split is {"dir": "x" or "y", "parts": [...], "share": [...]}, where
the shares say how the room to spare is divided (left out: poured contents get it). A tray without a layout is a plain row.
What is chosen for one compartment lies in its cell: "reach" (the side one takes things out from), "raised", "turn", "hole"."""
import copy
import itertools
import math
import uuid
from typing import Dict, List, NamedTuple, Optional, Tuple

from omacad.model.game_insert import cardfile
from omacad.model.game_insert import plan as P

SIDES = ("front", "back", "left", "right")
OPTIONS = ("reach", "raised", "turn", "hole", "tag", "tag_side", "mark", "marks")
LARGE = 900.0
SLOT = 0.85                 # room in the wall for a label strip
TAG_ORDER = ("back", "front", "left", "right")
EPS = 0.02


class Wall(NamedTuple):
    """An inner wall between compartments. `path` leads to its split in the tree and `index` is the part before it;
    None for a wall between two piles of the same contents."""
    x0: float
    y0: float
    x1: float
    y1: float
    path: Optional[tuple]
    index: int


class Rooms(NamedTuple):
    wells: List[P.Well]
    walls: List[Wall]
    splits: Dict[tuple, dict]       # path: dir, at, sizes, mins


# ---- the tree -------------------------------------------------------------------------------------------------------
def key_of(tray, index: int) -> str:
    return tray["cells"][index].get("id") or f"#{index}"


def index_of(tray, key: str) -> int:
    return next((i for i in range(len(tray["cells"])) if key_of(tray, i) == key), -1)


def tree(tray) -> Optional[dict]:
    """The layout with exactly the tray's own contents: what is gone is left out, what is new comes last in the row."""
    keys = [key_of(tray, i) for i in range(len(tray["cells"]))]
    left = set(keys)

    def tidy(node):
        if "cell" in node:
            if node["cell"] not in left:
                return None
            left.discard(node["cell"])
            return {"cell": node["cell"]}
        parts, same = [], True
        for part in node["parts"]:
            got = tidy(part)
            if got is None:
                same = False
            elif got.get("dir") == node["dir"]:             # a row in a row is one row
                parts += got["parts"]
                same = False
            else:
                parts.append(got)
        if len(parts) < 2:
            return parts[0] if parts else None
        out = {"dir": node["dir"], "parts": parts}
        if same and len(node.get("share") or ()) == len(parts):
            out["share"] = list(node["share"])
        return out

    root = tidy(tray["layout"]) if tray.get("layout") else None
    more = [{"cell": k} for k in keys if k in left]
    if more:
        first = [] if root is None else root["parts"] if root.get("dir") == "x" else [root]
        parts = first + more
        root = parts[0] if len(parts) == 1 else {"dir": "x", "parts": parts}
    return root


def start(tray) -> None:
    """From an automatic row to a design of its own that looks the same."""
    if tray.get("layout"):
        tray["layout"] = tree(tray)
        named = {c.get("id") for c in tray["cells"]}
        if None not in named and len(named) == len(tray["cells"]):
            return
    for cell in tray["cells"]:
        cell.setdefault("id", uuid.uuid4().hex[:8])
    tray["layout"] = tree(tray)


def reset(tray) -> None:
    """Back to what Omacad would make."""
    for k in ("layout", "least", "tag", "tag_side"):
        tray.pop(k, None)
    for cell in tray["cells"]:
        for k in OPTIONS:
            cell.pop(k, None)


# ---- labels in the sides --------------------------------------------------------------------------------------------
class Tag(NamedTuple):
    """A strip with text in a slot in the tray's side, for the whole tray or for one compartment."""
    text: str
    side: Optional[str]     # None: no side is free
    cell: Optional[str]     # key, None for the tray's own


def outside(node, key: str) -> List[str]:
    """Sides of a compartment that are the tray's own, whatever its size."""
    def look(node, sides):
        if "cell" in node:
            return sides if node["cell"] == key else None
        first, last = ("left", "right") if node["dir"] == "x" else ("front", "back")
        for i, part in enumerate(node["parts"]):
            got = look(part, sides - ({first} if i else set()) - ({last} if i < len(node["parts"]) - 1 else set()))
            if got is not None:
                return got
        return None
    found = look(node, set(SIDES)) or set()
    return [s for s in TAG_ORDER if s in found]


def tags(tray) -> List[Tag]:
    """All labels with the side each gets: the one chosen, or one that nobody reaches in from."""
    root, out = tree(tray), []
    if root is None:
        return out
    wished = {c.get("reach") for c in tray["cells"]}
    for i, cell in enumerate(tray["cells"]):
        if cell.get("tag", "").strip():
            free = [s for s in outside(root, key_of(tray, i)) if s != cell.get("reach")]
            wish = cell.get("tag_side", "auto")
            out.append(Tag(cell["tag"].strip(), wish if wish in free else next(iter(free), None), key_of(tray, i)))
    if tray.get("tag", "").strip():
        free = [s for s in ("back", "left", "right", "front") if s not in {t.side for t in out} | wished]
        wish = tray.get("tag_side", "auto")
        out.append(Tag(tray["tag"].strip(), wish if wish in free else next(iter(free), None), None))
    return out


def tagged_sides(tray, key: Optional[str] = None) -> set:
    """Sides with a label, of the tray or of one of its compartments."""
    found = tags(tray) if tray.get("tag") or any(c.get("tag") for c in tray["cells"]) else []
    if key is None:
        return {t.side for t in found} - {None}
    own = outside(tree(tray), key) if found else []
    return {t.side for t in found if t.side in own and t.cell in (None, key)}


def insets(tray) -> Dict[str, float]:
    """Room the slots take inside each side."""
    there = tagged_sides(tray)
    return {s: SLOT - P.FIT if s in there else 0.0 for s in SIDES}


# ---- how large it must be -------------------------------------------------------------------------------------------
class _Sizes:
    """The smallest sizes of a tray's compartments at one height inside."""

    def __init__(self, plan, tray, inside: float):
        self.plan, self.tray, self.inside, self.wall = plan, tray, inside, plan["wall"]
        self.index = {key_of(tray, i): i for i in range(len(tray["cells"]))}
        self._memo, self._grids, self._steps = {}, {}, {}
        self._root = tree(tray)
        self.inmost = False                                 # True: every kind as if it had others at both ends

    def cell(self, node) -> dict:
        return self.tray["cells"][self.index[node["cell"]]]

    def _two_deep(self, key) -> bool:
        """Piles may lie two deep where both can be reached; in a tray made by hand that is up to its maker."""
        if {"front", "back"} & tagged_sides(self.tray, key):
            return False
        return not self.tray.get("made") or {"front", "back"} <= set(outside(self._root, key))

    def _in_reach(self, key, turned: bool, rows: int, many: int) -> bool:
        """True when `many` piles beside each other, turned so, can all be taken from a side with room for a finger, or when none ever can."""
        cell = self.tray["cells"][self.index[key]]
        if cell["kind"] != "stack" or cell.get("turn") is not None:
            return True
        sides = {"front", "back"} if self.inmost else {cell["reach"]} if cell.get("reach") in SIDES else set(outside(self._root, key)) - tagged_sides(self.tray, key)

        by_hand = cell.get("reach") in SIDES or not self.tray.get("made")          # then through inner walls too, as was asked for

        def room(turned, alone):
            wide = [v >= P.FINGER + 2 * P.LIP for v in P.grip(cell)]
            if P.on_edge(cell):                             # from the row's long side
                wide = [True, False]
            front, end = wide[::-1] if turned else wide
            return front and sides & {"front", "back"} or end and alone and sides & {"left", "right"}
        return bool(room(turned, rows == 1 and (many == 1 or by_hand))) or not any(room(t, True) for t in (False, True))

    def grids(self, node) -> list:
        """[(width, depth, wells across, rows, turned)] a pile's compartment can be made in."""
        key = node["cell"]
        if key not in self._grids:
            cell, out = self.cell(node), []
            if cardfile.is_filed(cell):
                for r in cardfile.rows(cell, self.inside):
                    many = max(1, int(cell["piles"]))
                    out.append((r.w * many + self.wall * (many - 1), r.d, [(r.w, r.d, r.h, False, 1)] * many, 1, r.along == "y"))
                self._grids[key] = out
                return out
            for turned in ((bool(cell["turn"]),) if cell.get("turn") is not None else (False, True)):
                for rows in (1, 2) if self._two_deep(key) else (1,):
                    got = P._piles(cell, self.inside, turned, rows, None, self.wall, True)
                    if got is None or not self._in_reach(key, turned, rows, len(got)):
                        continue
                    if cell.get("standing") or P.on_edge(cell):
                        if rows > 1:
                            continue
                        if turned:                          # one behind the other from front to back
                            w, d, h, notch, _ = got[0]
                            got = [(d, w, h, notch, 1)] * len(got)
                    wide = sum(g[0] for g in got) + self.wall * (len(got) - 1)
                    if not any(o[:2] == (wide, got[0][1]) for o in out):
                        out.append((wide, got[0][1], got, rows, turned))
            self._grids[key] = out
        return self._grids[key]

    def poured(self, node) -> list:
        """[(least width, least depth)] of a heap's or some figures' compartment; `P.along` says how much room they take."""
        cell = self.cell(node)
        return [(P.FINGERS, P.FINGERS)] if cell["kind"] == "loose" else P.piece_rooms(cell, self.inside)

    def is_poured(self, node) -> bool:
        if "cell" in node:
            return self.cell(node)["kind"] in ("loose", "pieces")
        return any(self.is_poured(p) for p in node["parts"])

    def need(self, node, axis: str, across: float) -> Optional[float]:
        """The least size along `axis` when the other side is `across`; more across never needs more along."""
        key = (id(node), axis, round(across, 3))
        if key not in self._memo:
            self._memo[key] = self._need(node, axis, across)
        return self._memo[key]

    def _need(self, node, axis, across):
        if "cell" in node:
            a, b = (0, 1) if axis == "x" else (1, 0)
            if self.is_poured(node):
                long = P.along(self.cell(node), self.inside, max(across, EPS))
                fits = [max(o[a], long) for o in self.poured(node) if o[b] <= across + EPS and long < math.inf]
            else:
                fits = [g[a] for g in self.grids(node) if g[b] <= across + EPS]
            return min(fits, default=None)
        between = self.wall * (len(node["parts"]) - 1)
        if node["dir"] == axis:
            each = [self.need(p, axis, across) for p in node["parts"]]
            return None if None in each else sum(each) + between
        other = node["dir"]

        def fits(size):
            each = [self.need(p, other, size) for p in node["parts"]]
            return None not in each and sum(each) + between <= across + EPS
        if not fits(LARGE):
            return None
        steps = self.steps(node, axis)
        if steps:                                           # only piles: it is one of these, and the largest is enough
            lo, hi = 0, len(steps) - 1
            while lo < hi:
                middle = (lo + hi) // 2
                lo, hi = (lo, middle) if fits(steps[middle]) else (middle + 1, hi)
            return steps[lo]
        lo, hi = 0.0, LARGE
        while hi - lo > 0.005:
            middle = (lo + hi) / 2
            lo, hi = (lo, middle) if fits(middle) else (middle, hi)
        return hi

    def steps(self, node, axis) -> Optional[list]:
        """All sizes along `axis` that something in here can need. None with heaps, which fit any size, or when there are many."""
        key = (id(node), axis)
        if key not in self._steps:
            if "cell" in node:
                found = None if self.is_poured(node) else {g[axis == "y"] for g in self.grids(node)}
            else:
                each = [self.steps(p, axis) for p in node["parts"]]
                if None in each or node["dir"] == axis and math.prod(map(len, each)) > 300:
                    found = None
                elif node["dir"] == axis:
                    between = self.wall * (len(each) - 1)
                    found = {sum(some) + between for some in itertools.product(*each)}
                else:
                    found = set().union(*each)
            self._steps[key] = found and sorted(found)
        return self._steps[key]

    def tallest(self, node, width: float, depth: float) -> float:
        """How high the contents reach in this room."""
        out = Rooms([], [], {})
        return max(w.h for w in out.wells) if self.place(node, (), 0.0, 0.0, width, depth, out) and out.wells else self.inside

    # ---- the rooms at a given size ----------------------------------------------------------------------------------
    def place(self, node, path, x, y, w, d, out: Rooms) -> bool:
        if "cell" in node:
            return self._place_cell(node, x, y, w, d, out)
        along = node["dir"]
        size, across = (w, d) if along == "x" else (d, w)
        mins = [self.need(p, along, across) for p in node["parts"]]
        if None in mins:
            return False
        spare = size - sum(mins) - self.wall * (len(mins) - 1)
        if spare < -2 * EPS * len(mins):
            return False
        share = node.get("share")
        if not share or sum(share) <= 1e-6:
            share = [m if self.is_poured(p) else 0.0 for m, p in zip(mins, node["parts"])]
            if sum(share) <= 0:
                share = mins
        sizes = [m + spare * s / sum(share) for m, s in zip(mins, share)]
        at = x if along == "x" else y
        out.splits[path] = {"dir": along, "at": at, "sizes": sizes, "mins": mins}
        for i, (part, one) in enumerate(zip(node["parts"], sizes)):
            box = (at, y, one, d) if along == "x" else (x, at, w, one)
            if not self.place(part, path + (i,), *box, out):
                return False
            at += one
            if i < len(sizes) - 1:
                out.walls.append(Wall(at, y, at + self.wall, y + d, path, i) if along == "x" else
                                 Wall(x, at, x + w, at + self.wall, path, i))
                at += self.wall
        return True

    def _place_cell(self, node, x, y, w, d, out) -> bool:
        index = self.index[node["cell"]]
        if self.is_poured(node):
            cell, slack = self.cell(node), 3 * EPS * (w + d)
            area = P.least_area(cell, self.inside)
            area += P.slope_loss(cell, w, d, self.inside) / max(1.0, self.inside - P.HEAD) if area else 0.0
            if not any(a <= w + 3 * EPS and b <= d + 3 * EPS for a, b in self.poured(node)) or area > w * d + slack:
                return False
            out.wells.append(P.Well(index, w, d, self.inside, False, x=x, y=y, width=w, depth=d))
            return True
        fits = [g for g in self.grids(node) if g[0] <= w + 3 * EPS and g[1] <= d + 3 * EPS]
        if not fits:
            return False
        wide, deep, wells, rows, _ = min(fits, key=lambda g: (g[3], len(g[2]), g[0] / w + g[1] / d))
        more = max(0.0, w - wide) / len(wells)
        for i, (one, _, h, notch, _) in enumerate(wells):
            out.wells.append(P.Well(index, one, deep, h, True, notch, rows, x=x, y=y, width=one + more, depth=d))
            x += one + more
            if i < len(wells) - 1:
                out.walls.append(Wall(x, y, x + self.wall, y + d, None, 0))
                x += self.wall
        return True


def rooms(plan, tray, w: float, d: float, h: float) -> Optional[Rooms]:
    """The compartments and inner walls of a tray that is w x d x h outside. None: too small."""
    if not tray["cells"]:
        return Rooms([], [], {})
    s = plan["wall"] + P.step(plan)
    out = Rooms([], [], {})
    if tray.get("layout"):
        sizes = _Sizes(plan, tray, P.headroom(plan, tray, h))
        more = insets(tray)
        return out if sizes.place(tree(tray), (), s + more["left"], s + more["front"], w - 2 * s - more["left"] - more["right"],
                                  d - 2 * s - more["front"] - more["back"], out) else None
    ws = P.wells(plan, tray, w, d, h)
    if ws is None:
        return None
    before = 0
    for a, b in zip(ws, ws[1:]):
        own = a.cell != b.cell
        x = a.x + a.width
        out.walls.append(Wall(x, a.y, x + plan["wall"], a.y + a.depth, () if own else None, before))
        before += own
    out.wells.extend(ws)
    return out


def smallest(plan, tray, inside: float, whole: bool = True) -> List[Tuple[float, float, float]]:
    """Outer (w, d, h) of small trays with this design, from wide to deep."""
    def depths(sizes, root, low, narrow):
        return ({low, sizes.need(root, "y", narrow)} | {low * k for k in (1.15, 1.35, 1.6, 2.0, 2.6)} | {45.0, 60.0, 80.0, 105.0}
                | ({tray["deep"]} if tray.get("made") and tray.get("deep") else set()))         # where its columns are full
    return _sized(plan, tray, inside, depths, whole)


def _sized(plan, tray, inside: float, depths, whole: bool) -> List[Tuple[float, float, float]]:
    sizes, root, s = _Sizes(plan, tray, inside), tree(tray), 2 * (plan["wall"] + P.step(plan))
    if root is None:
        return []
    low = sizes.need(root, "y", LARGE)
    narrow = sizes.need(root, "x", LARGE)
    if low is None or narrow is None:
        return []
    more = insets(tray)
    s_x, s_y = s + more["left"] + more["right"], s + more["front"] + more["back"]
    out = []
    up = lambda v: math.ceil((v + EPS) * 10) / 10
    for depth in sorted(v for v in depths(sizes, root, low, narrow) if low - 1e-6 <= v):
        wide = sizes.need(root, "x", depth + EPS)
        if wide is not None and (not whole or P.fits_bed(plan, up(wide + s_x), up(depth + s_y))):
            tall = sizes.tallest(root, up(wide), up(depth))
            out.append((up(wide + s_x), up(depth + s_y), math.ceil(P.height_for(plan, tray, tall) * 100 - 1e-6) / 100))
    return out


def size_at(plan, tray, inside: float, depth: float) -> Optional[Tuple[Tuple[float, float, float], float]]:
    """(outer (w, d, h), depth inside) of the narrowest tray with this design at most `depth` deep inside. None: it does not fit."""
    tight = []

    def depths(sizes, root, _low, _narrow):
        wide = sizes.need(root, "x", depth)
        tight.append(depth if wide is None else sizes.need(root, "y", wide + EPS))
        return set(tight)
    found = _sized(plan, tray, inside, depths, True)
    return (found[0], tight[0]) if found else None


def start_size(plan, tray) -> Optional[Tuple[float, float, float]]:
    """A size to show a tray in that has no place yet."""
    from omacad.model.game_insert import pack
    options = pack.options(plan, tray)
    return min(options, key=lambda o: o[0] * o[1] * o[2] + 5.0 * abs(o[0] - o[1]) * o[2]) if options else None


# ---- how one reaches the contents -----------------------------------------------------------------------------------
def outer_sides(plan, well: P.Well, w: float, d: float) -> List[str]:
    """Sides of a compartment that are the tray's own."""
    s = plan["wall"] + P.step(plan) + SLOT                  # a slot for a label may lie between
    return [side for side, on in (("front", well.y <= s), ("back", well.y + well.depth >= d - s),
                                  ("left", well.x <= s), ("right", well.x + well.width >= w - s)) if on]


def opening_at(plan, cell, well: P.Well, side: str) -> float:
    """Width of the finger notch for a pile that is taken from this side."""
    return min(P.opening((w, d)[side in ("left", "right")], P.play_of(one)) for one, w, d in P.layers_in(cell, *P.pile_size(plan, well)))


def reach(plan, tray, well: P.Well, w: float, d: float) -> List[Optional[str]]:
    """For each pile from the front (or the one heap): the side it is taken from, or None."""
    wish = tray["cells"][well.cell].get("reach", "auto")
    if well.fixed and not well.notch or wish == "none":
        return [None] * well.rows
    taken = tagged_sides(tray, key_of(tray, well.cell))
    if not well.fixed:
        order = SIDES
        if P.slides(plan, tray):                            # no rail for the lid hangs over an end; it slides out at the right one
            ends = outer_sides(plan, well, w, d)
            order = [s for s in ("right", "left") if s in ends] + list(SIDES)
        return [next((s for s in order if s not in taken), None) if wish == "auto" else None if wish in taken else wish]
    outer = [s for s in outer_sides(plan, well, w, d) if s not in taken]
    outer.sort(key=lambda s: opening_at(plan, tray["cells"][well.cell], well, s) < P.FINGER - 0.01)      # where a finger has room first
    if wish in taken:
        return [None] * well.rows
    if well.rows == 2:
        if wish in ("left", "right"):
            return [wish, wish]
        own = lambda first: first if first in outer or wish != "auto" else next((s for s in ("left", "right") if s in outer), None)
        return [own("front"), own("back")]
    return [next(iter(outer), None) if wish == "auto" else wish]


# ---- changes by hand ------------------------------------------------------------------------------------------------
def tray_of(plan, tray_id) -> Optional[dict]:
    return next((t for t in plan["trays"] if t["id"] == tray_id), None)


def move_wall(plan, tray, size, path: tuple, index: int, to: float) -> bool:
    """Moves an inner wall to `to` (mm from the tray's corner) as far as the contents on both sides allow. True when it stopped."""
    start(tray)
    got = rooms(plan, tray, *size)
    if got is None or path not in got.splits:
        return True
    split = got.splits[path]
    sizes, mins = list(split["sizes"]), split["mins"]
    before = split["at"] + sum(sizes[:index]) + plan["wall"] * index
    both = sizes[index] + sizes[index + 1]
    wish = to - before
    sizes[index] = max(mins[index], min(both - mins[index + 1], wish))
    sizes[index + 1] = both - sizes[index]
    node = tray["layout"]
    for i in path:
        node = node["parts"][i]
    node["share"] = [round(max(0.0, a - b), 3) for a, b in zip(sizes, mins)]
    return abs(sizes[index] - wish) > 0.05


def _put(node, target: str, new: dict, side: str) -> dict:
    """The tree with `new` at a side of `target`."""
    if "cell" in node:
        if node["cell"] != target:
            return node
        parts = [new, node] if side in ("left", "front") else [node, new]
        return {"dir": "x" if side in ("left", "right") else "y", "parts": parts}
    return {**node, "parts": [_put(p, target, new, side) for p in node["parts"]]}


def _rename(node, names: dict) -> dict:
    if "cell" in node:
        return {"cell": names.get(node["cell"], node["cell"])}
    return {**node, "parts": [_rename(p, names) for p in node["parts"]]}


def _scale(cell, by: float) -> None:
    if cell["kind"] == "loose":
        cell["dl"], cell["heap"] = round(P.heap_volume(cell) / P.AIR / 1e5 * by, 4), [0.0, 0.0, 0.0]
    else:
        for one in (cell, *cell.get("over", ())):
            one["count"] = max(1, math.ceil(one["count"] * by - 1e-9))
        if cell.get("piles") and by != 1:
            cell["piles"] = 0


def _hand_over(plan, cell, src, dst) -> None:
    """Contents counted for one player are counted for all in a shared tray, and the other way round."""
    src["cells"] = [c for c in src["cells"] if c is not cell]
    dst["cells"].append(cell)
    if src["per_player"] != dst["per_player"]:
        _scale(cell, plan["players"] if src["per_player"] else 1.0 / plan["players"])
    dst["lid"] = dst["lid"] or P.can_spill(cell)
    if cell["kind"] == "cards":
        dst.pop("bag", None)


def _drop_empty(plan) -> None:
    gone = {t["id"] for t in plan["trays"] if not t["cells"] and not t["spacer"]}
    plan["trays"] = [t for t in plan["trays"] if t["id"] not in gone]
    plan["places"] = [p for p in plan["places"] if p["tray"] not in gone]


def dock(plan, src: dict, key: str, dst: Optional[dict], target: Optional[str] = None, side: str = "right") -> Tuple[dict, str]:
    """Moves a compartment to a side of another one, in the same tray or not; `side` "swap" lets them change places.
    `dst` None is a new tray. Returns (the tray it is in now, its key)."""
    start(src)
    cell = src["cells"][index_of(src, key)] if index_of(src, key) >= 0 else None
    if cell is None:                                        # an automatic tray had no names until now
        cell = src["cells"][int(key[1:])]
    if target is not None and target.startswith("#") and dst is not None:
        start(dst)
        target = dst["cells"][int(target[1:])]["id"]
    if dst is None:
        if len(src["cells"]) == 1:
            return src, cell["id"]
        src["cells"] = [c for c in src["cells"] if c is not cell]
        new = P.new_tray(plan, cell["name"], [cell], per_player=src["per_player"])
        src["layout"] = tree(src)
        start(new)
        return new, cell["id"]
    start(dst)
    if cell["id"] == target:
        return src, cell["id"]
    if side == "swap" and target is not None:
        other = dst["cells"][index_of(dst, target)]
        names = {cell["id"]: other["id"], other["id"]: cell["id"]}
        src_tree, dst_tree = _rename(src["layout"], names), _rename(dst["layout"], names)
        if src is not dst:
            _hand_over(plan, cell, src, dst)
            _hand_over(plan, other, dst, src)
        src["layout"], dst["layout"] = src_tree, dst_tree
        for t in (src, dst):
            t["layout"] = tree(t)
        return dst, cell["id"]
    if src is not dst:
        _hand_over(plan, cell, src, dst)
        if src["cells"]:
            src["layout"] = tree(src)
    else:
        rest = {**src, "cells": [c for c in src["cells"] if c is not cell]}
        dst["layout"] = tree(rest) or {"cell": cell["id"]}
    if target is not None:
        dst["layout"] = _put(dst["layout"], target, {"cell": cell["id"]}, side)
    dst["layout"] = tree(dst)
    _drop_empty(plan)
    return dst, cell["id"]


def _free_name(plan, base: str) -> str:
    taken, n, name = {c["name"] for t in plan["trays"] for c in P.contents(t)}, 2, base
    while name in taken:
        name, n = f"{base} {n}", n + 1
    return name


def _beside(tray, key: str, new: dict, side: str) -> str:
    new["id"] = uuid.uuid4().hex[:8]
    tray["cells"].append(new)
    tray["layout"] = _put(tray["layout"], key, {"cell": new["id"]}, side)
    tray["layout"] = tree(tray)
    return new["id"]


def split(plan, tray, key: str, side: str = "right") -> Optional[str]:
    """Shares a compartment's contents between two, for sorting by colour. Returns the new one's key."""
    index = index_of(tray, key)
    start(tray)
    cell = tray["cells"][index]
    if cell.get("count", 2) < 2:
        return None
    new = copy.deepcopy(cell)
    new["name"] = _free_name(plan, cell["name"])
    for k in ("tag", "marks"):
        new.pop(k, None)
    if "count" in cell:
        new["count"] = cell["count"] // 2
        cell["count"] -= new["count"]
        for one, half in zip(cell.get("over", ()), new.get("over", ())):
            half.update(name=_free_name(plan, one["name"]), count=one["count"] // 2)
            one["count"] -= half["count"]
        if new.get("over"):
            new["over"] = [c for c in new["over"] if c["count"]]
        cell["piles"] = new["piles"] = 0
        if cell["kind"] == "pieces":
            cell.pop("piles"), new.pop("piles")
    else:
        _scale(cell, 0.5)
        _scale(new, 0.5)
        new["dl"] = cell["dl"]
    return _beside(tray, cell["id"], new, side)


def add_empty(plan, tray, key: Optional[str] = None, side: str = "right") -> str:
    """A compartment for whatever comes: as small as fingers allow, and it grows when a wall is moved."""
    index = index_of(tray, key) if key else -1
    start(tray)
    return _beside(tray, tray["cells"][index]["id"], P.new_cell("loose", name=_free_name(plan, "Spare"), dl=0.0), side)


def remove(plan, tray, key: str) -> None:
    index = index_of(tray, key)
    start(tray)
    del tray["cells"][index]
    if tray["cells"]:
        tray["layout"] = tree(tray)
    _drop_empty(plan)


def fit_places(plan) -> None:
    """For trays placed by hand: every tray and copy gets a place, and one too small for its contents grows."""
    from omacad.model.game_insert import pack
    trays = {t["id"]: t for t in plan["trays"]}
    plan["places"] = [p for p in plan["places"] if p["tray"] in trays and p["copy"] < P.copies(plan, trays[p["tray"]])]
    for tray in plan["trays"]:
        if tray["spacer"] or tray.get("bag") or not tray["cells"]:
            continue
        mine = [p for p in plan["places"] if p["tray"] == tray["id"]]
        for p in mine:
            if rooms(plan, tray, p["w"], p["d"], p["h"]) is None:
                grown = [tuple(max(a, p[k]) for a, k in zip(o, "wdh")) for o in pack.options(plan, tray)]
                grown = [g for g in grown if rooms(plan, tray, *g) is not None]
                if grown:
                    p["w"], p["d"], p["h"] = min(grown, key=lambda g: (g[0] * g[1] * g[2], g))
        have = {p["copy"] for p in mine}
        size = start_size(plan, tray)
        for i in range(P.copies(plan, tray)):
            if i not in have and size is not None:          # on top, to be dragged where it should be
                level = 1 + max((p["level"] for p in plan["places"]), default=-1)
                plan["places"].append(pack._place(tray["id"], i, level, plan["side"], plan["side"], *size, False))
