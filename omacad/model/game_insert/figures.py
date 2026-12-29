"""How figures and odd pieces lie in their compartment: in rows and layers, some of them turned when that takes less room.

The room they get and the picture of them both come from here, so that all that are counted also fit, and are seen."""
import itertools
import math
from functools import lru_cache
from typing import List, NamedTuple, Optional, Tuple

GAP = 0.6                   # mm between two that lie side by side
OVER = 0.15                 # and between two layers
MIXED = 12                  # so many in a layer are also tried in two groups, each turned its own way


class Block(NamedTuple):
    """Rows of pieces that all lie the same way. `axes`: which of a piece's own sides lies along x, y and z."""
    axes: Tuple[int, int, int]
    across: int
    deep: int
    count: int


class Layout(NamedTuple):
    w: float
    d: float
    along: str              # the two groups lie beside each other along x or y
    blocks: Tuple[Block, ...]


def ways(size) -> List[Tuple[int, int, int]]:
    """The different ways to lay a piece down, with its face up where that takes the same room."""
    out = {}
    for axes in sorted(itertools.permutations(range(3)), key=lambda a: (a[2] != 2, a)):
        out.setdefault(tuple(size[i] for i in axes), axes)
    return list(out.values())


def layers(one: float, high: float) -> int:
    return int((high + OVER + 1e-6) / (one + OVER))


def extent(block: Block, size) -> Tuple[float, float]:
    return tuple(n * (size[i] + GAP) - GAP for n, i in zip((block.across, block.deep), block.axes))


def _rows(axes, count: int, high: int) -> List[Block]:
    """All shapes of a group of `count` pieces, `high` on top of each other."""
    out, floor = [], math.ceil(count / high)
    for across in range(1, floor + 1):
        deep = math.ceil(floor / across)
        if not out or deep != out[-1].deep:
            out.append(Block(axes, across, deep, count))
    return out


@lru_cache(maxsize=4096)
def layouts(size, count: int, high: float, turn: Optional[bool] = None) -> Tuple[Layout, ...]:
    """The smallest rooms for all of them, from narrow to wide; none when it is too low. `turn`: all lie the same way, with the
    longer side along x (True) or y (False)."""
    allowed = [(a, layers(size[a[2]], high)) for a in ways(size)
               if turn is None or (size[a[0]] >= size[a[1]] if turn else size[a[0]] <= size[a[1]])]
    allowed = [(a, n) for a, n in allowed if n]
    found = []
    shapes = lru_cache(maxsize=None)(lambda axes, some, n: [(b, *extent(b, size)) for b in _rows(axes, some, n)])
    for axes, n in allowed:
        found += [Layout(w, d, "x", (b,)) for b, w, d in shapes(axes, count, n)]
        floor = math.ceil(count / n)
        if turn is not None or floor > MIXED:
            continue
        for across in range(1, floor):
            for deep in range(1, (count - 1) // (n * across) + 1):
                first = Block(axes, across, deep, n * across * deep)
                w, d = extent(first, size)
                for other, m in allowed:
                    if other == axes:
                        continue
                    for b, w2, d2 in shapes(other, count - first.count, m):
                        found.append(Layout(w + GAP + w2, max(d, d2), "x", (first, b)))
                        found.append(Layout(max(w, w2), d + GAP + d2, "y", (first, b)))
    out, least = [], math.inf
    for one in sorted(found, key=lambda o: (round(o.w, 6), round(o.d, 6), len(o.blocks))):
        if one.d < least - 1e-6:                            # else another beats it both ways
            out.append(one)
            least = one.d
    return tuple(out)


def fitting(size, count: int, wide: float, deep: float, high: float) -> Optional[Layout]:
    """How all of them lie in this room, in as low a heap as can be. None: they do not all fit."""
    tops = {n * (one + OVER) - OVER for one in size for n in range(1, min(count, layers(one, high)) + 1)}
    for top in sorted(tops):
        found = [o for o in layouts(size, count, round(top, 4)) if o.w <= wide + 1e-3 and o.d <= deep + 1e-3]
        if found:
            return min(found, key=lambda o: (len(o.blocks), o.w * o.d))
    return None
