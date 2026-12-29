"""Different tokens back to back in one tray: large piles share their depth with small ones, so that little room is left over.

The tray is a row of columns. A column is one kind, or some kinds at the front with others behind them, and each column has its
inner wall where its own contents want it. Everything touches the front or the back, so there is always a side to take it from.
How wide each kind must be at every depth is worked out once, and the cheapest set of columns is then found exactly."""
import itertools
from typing import List, Tuple

import numpy as np

from omacad.model.game_insert import plan as P

STEP = 1.0                  # mm between the depths that are tried
DEEPEST = 170.0
TOGETHER = 9                # so many kinds are shared out at a time; the work doubles with each
GROUP = 4                   # most kinds in one column
KEEP, EACH = 24, 3          # trees to measure exactly: so many in all, and at each height
NEVER = 1e6


def _widths(plan, tray, heights, steps):
    """(alone, beside): the least width of each kind at each height inside and depth. Alone it may lie two piles deep."""
    from omacad.model.game_insert import design
    row = {"dir": "x", "parts": [{"cell": c["id"]} for c in tray["cells"]]}
    flat = {**tray, "layout": row, "made": row}
    out = np.full((2, len(tray["cells"]), len(heights), len(steps)), NEVER)
    for j, inside in enumerate(heights):
        sizes = design._Sizes(plan, flat, inside)
        sizes.inmost = True
        for i, cell in enumerate(tray["cells"]):
            node = {"cell": cell["id"]}
            if sizes.is_poured(node):
                long = np.array([min(NEVER, P.along(cell, inside, max(s, 1.0))) for s in steps.tolist()])
                for a, b in sizes.poured(node):
                    wide = np.where(steps >= b, np.maximum(a, long), NEVER)
                    out[:, i, j] = np.minimum(out[:, i, j], wide)
                continue
            for wide, deep, _, rows, _ in sizes.grids(node):
                for k in (0, 1) if rows == 1 else (0,):
                    out[k, i, j][steps >= deep] = np.minimum(out[k, i, j][steps >= deep], wide)
    return out


def _columns(plan, cells, alone, beside, first, pairs) -> list:
    """[(kinds as bits, width at each height and depth of the tray, front, back)] of all columns with the kinds in `cells`."""
    wall, many = plan["wall"], alone.shape[2]
    out = [(1 << i, alone[c][:, first:], (c,), ()) for i, c in enumerate(cells)]
    front = np.arange(many)
    behind = np.arange(first, many)[:, None] - int(np.ceil(wall / STEP)) - front[None]     # what is left at the back
    fits, behind = behind >= 0, np.maximum(behind, 0)
    free = [i for i, c in enumerate(cells) if pairs[c]]
    rows = {some: beside[[cells[i] for i in some]].sum(axis=0) + wall * (len(some) - 1)
            for size in range(1, GROUP) for some in itertools.combinations(free, size)}
    for a, b in itertools.combinations(rows, 2):
        if len(a) + len(b) <= GROUP and abs(len(a) - len(b)) <= 1 and not set(a) & set(b):
            need = np.where(fits, np.maximum(rows[a][:, None, :], rows[b][:, behind]), NEVER).min(axis=2)
            out.append((sum(1 << i for i in a + b), need, tuple(cells[i] for i in a), tuple(cells[i] for i in b)))
    return out


def _cover(plan, many: int, columns, shape):
    """(width of the narrowest set of columns with all kinds, which column was taken for each set) for all heights and depths."""
    starts = [[k for k, c in enumerate(columns) if c[0] & -c[0] == 1 << i] for i in range(many)]
    best, taken = {0: np.zeros(shape)}, {}
    for mask in range(1, 1 << many):
        cost, chosen = np.full(shape, 2 * NEVER), np.zeros(shape, int)
        for k in starts[(mask & -mask).bit_length() - 1]:
            key, wide = columns[k][:2]
            if key & mask == key:
                total = best[mask ^ key] + wide + plan["wall"]
                better = total < cost - 1e-6
                cost, chosen = np.where(better, total, cost), np.where(better, k, chosen)
        best[mask], taken[mask] = cost, chosen
    return best[(1 << many) - 1], taken


def _read(many: int, columns, taken, at) -> list:
    mask, out = (1 << many) - 1, []
    while mask:
        key, _, front, back = columns[taken[mask][at]]
        out.append((front, back))
        mask ^= key
    return out


def trees(plan, tray, heights, room) -> List[Tuple[dict, float, float]]:
    """[(tree, depth inside the tray, height inside it)] worth a closer look, the most promising first. `room` is (longest, shortest) side."""
    cells = tray["cells"]
    ids = [c["id"] for c in cells]
    edge = 2 * (plan["wall"] + P.step(plan))
    steps = np.arange(0.0, min(DEEPEST, max(room) - edge) + STEP / 2, STEP)
    first = int(P.FINGERS / STEP)
    if len(cells) < 2 or len(steps) <= first:
        return []
    heights = sorted({round(h, 2) for h in heights if h > P.HEAD})
    alone, beside = _widths(plan, tray, heights, steps)
    pairs = [not c.get("tag") and c.get("reach", "auto") == "auto" for c in cells]          # others keep both sides free
    order = sorted(range(len(cells)), key=lambda i: -max(P.content_size(cells[i])[:2]))
    many = -(-len(cells) // TOGETHER)
    shape = (len(heights), len(steps) - first)
    width, parts = np.zeros(shape), []
    for n in range(many):                                       # large and small kinds in every share
        some = order[n::many]
        columns = _columns(plan, some, alone, beside, first, pairs)
        cost, taken = _cover(plan, len(some), columns, shape)
        width += cost
        parts.append((len(some), columns, taken))
    w, d = width - plan["wall"] + edge, steps[first:][None] + edge
    tall = np.array([P.height_for(plan, tray, h) for h in heights])[:, None]
    cost = cost_of(w, d, tall)
    if plan.get("compact"):                                 # about the plastic: floor and lid, and walls
        cost = 1.85 * w * d + plan["wall"] * (2 * (w + d) + d) * tall
    score = np.where((np.maximum(w, d) <= max(room)) & (np.minimum(w, d) <= min(room)), cost, np.inf)
    out, seen, at_height = [], set(), {}
    for at in np.argsort(score, axis=None)[:4000]:
        at = np.unravel_index(at, shape)
        if not np.isfinite(score[at]) or len(out) >= (KEEP if plan.get("compact") else 10):
            break
        if plan.get("compact") and at_height.get(at[0], 0) >= EACH:
            continue
        chosen = [c for part in parts for c in _read(*part, at)]
        chosen.sort(key=lambda c: (-len(c[1]), c[0]))
        tree = _tree(ids, chosen)
        if str(tree) not in seen:
            seen.add(str(tree))
            at_height[at[0]] = at_height.get(at[0], 0) + 1
            out.append((tree, float(steps[first + at[1]]), heights[at[0]]))
    return out


def cost_of(w, d, h):
    """Room in the box, with something added for a long and narrow tray: more wall for the same contents, and it bends."""
    long, short = np.maximum(w, d), np.minimum(w, d)
    return w * d * h * (1.0 + 0.12 * np.maximum(0.0, long / short - 1.4))


def _tree(ids, columns) -> dict:
    row = lambda some: {"cell": ids[some[0]]} if len(some) == 1 else {"dir": "x", "parts": [{"cell": ids[i]} for i in some]}
    parts = [{"dir": "y", "parts": [row(a), row(b)]} if b else row(a) for a, b in columns]
    return parts[0] if len(parts) == 1 else {"dir": "x", "parts": parts}
