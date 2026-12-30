"""Finds places for all trays and piles of boards: rows in layers, where trays also stand on a low pile or on each other.

A seeded search over which shape each tray gets, how one player's copies are stacked, what stands on what and the order of the
rows; the same plan always gives the same answer."""
import copy
import itertools
import math
import random
from typing import List, Optional

from omacad.model.game_insert import plan as P
from omacad.model.game_insert import weight

HEIGHTS = (8.0, 11.0, 14.0, 18.0, 22.0, 27.0, 33.0, 40.0, 50.0, 65.0)     # inside a tray
DEPTHS = (35.0, 45.0, 60.0, 80.0, 105.0)                                   # tried for trays that are only poured
SPACER_FROM = 45.0          # a frame costs less than growing the trays by more than this
FRAME_FROM = 9.0            # trays that stay small: a frame takes any gap larger than this
LARGE = 1e9
HEIGHT, ROOM = 0.003, 0.0015     # small trays: mm of plastic over the whole box that one mm less height is worth, and over a row
GRAMS_A_MM = 3.0            # plastic that is worth one mm of height
LONG = 1.6                  # a tray of tokens longer than this, by its width, costs extra
STARTS = 6                  # random puzzles that are each made better
NEST = 25.0                 # a tray may grow by this much to stand on another one
AREA = 0.6                  # mm of plastic over its floor that a smaller tray by itself is worth
ASIDE = 10.0                # between trays that are for no box
SPACER_LOW = 12.0           # height of a frame nothing stands on


def height_cost(plan) -> float:
    """mm³ of plastic that one mm less height is worth, when the trays are to be small."""
    return HEIGHT * plan["box"][0] * plan["box"][1]


def narrow(w, d) -> float:
    """How much more a long and narrow tray of many kinds counts: it bends, and is hard to find room for."""
    return 1.0 + 0.2 * max(0.0, max(w, d) / min(w, d) - LONG)


def rooms(plan, tray) -> List[float]:
    """The heights to try a tray in, the best first: a tray only takes more than its share of the box when it does not fit in it."""
    steps = P.steps_up(plan)
    least = (tray.get("least") or (0.0, 0.0, 0.0))[2]       # what the user asked for at least
    return [s for s in steps if s >= least - 0.02] or steps[-1:]


def heights(plan, tray, room) -> List[float]:
    """Heights inside the tray worth a try: spread out, the highest there is room for, and those that leave no air over its contents."""
    top = P.headroom(plan, tray, room)
    full = [h for h in P.full_heights(tray) if h < top] if plan.get("compact") else []      # else they grow anyway
    usual = HEIGHTS if P.share(plan) == 1 else [h for h in HEIGHTS if h < top]      # the higher ones would crowd out what fits
    return sorted({*usual, *full[::max(1, -(-len(full) // 8))], top})


def _shapes(plan, tray, inside, whole=True) -> List[tuple]:
    """(w, d, h) of the tray with this height inside, as small as it can be; `whole`: that lies on the build plate in one piece."""
    if tray.get("layout"):
        from omacad.model.game_insert import design
        return list(design.smallest(plan, tray, inside, whole))
    fixed = any(c["kind"] in ("cards", "stack") for c in tray["cells"])
    deep = {d for c in tray["cells"] if c["kind"] == "pieces" for _w, d in P.piece_rooms(c, inside)[:12]}
    got = (P.smallest(plan, tray, inside, depth, turned, rows) for depth in ((None,) if fixed else sorted({*DEPTHS, *deep}))
           for turned, rows in ((False, 1), (True, 1), (False, 2), (True, 2)))
    return [tuple(math.ceil(v * 10 - 1e-6) / 10 for v in g) for g in got if g and (not whole or P.fits_bed(plan, *g[:2]))]


def options(plan, tray) -> List[tuple]:
    """(w, d, h) the tray can be made in, without those another beats in every way."""
    return next(filter(None, (options_in(plan, tray, room) for room in rooms(plan, tray))), [])


def options_in(plan, tray, room) -> List[tuple]:
    """The same for a tray that is at most `room` high. One that fills its share of the box is just as high as that."""
    tried = heights(plan, tray, room)
    found = {o for inside in tried for o in _shapes(plan, tray, inside)}
    if not found and P.splits(plan) and P.too_long(plan, tray):     # it cannot be made in one piece
        found = {o for inside in tried for o in _shapes(plan, tray, inside, whole=False)}
    found = {o for o in found if o[2] <= room}
    if P.share(plan) > 1:                                   # too large for the floor: it takes one share more
        short, long = sorted(v - 2 * plan["side"] for v in P.usable(plan)[:2])
        found = {(w, d, room) for w, d, _h in found if min(w, d) <= short and max(w, d) <= long}
    return _best(tray, found, room)


def lowest(plan, tray) -> Optional[float]:
    """The height of the lowest tray that holds the contents, however high the box is. None: too large at any height."""
    low, high = 0.0, 400.0
    if not _shapes(plan, tray, high):
        return None
    while high - low > 0.05:
        mid = (low + high) / 2
        low, high = (low, mid) if _shapes(plan, tray, mid) else (mid, high)
    return min(o[2] for o in _shapes(plan, tray, high))


def _no_lid(tray) -> bool:
    was, tray["lid"] = tray["lid"], False
    return was


def _flat(tray) -> bool:
    cells = [c for c in tray["cells"] if c["kind"] == "cards" and (c.get("standing") or c.get("way"))]
    for c in cells:
        c["standing"] = False
        c.pop("way", None)
    return bool(cells)


def _leaning(tray) -> bool:
    cells = [c for c in tray["cells"] if c.get("way") == "box"]
    for c in cells:
        c["way"] = "lean"
    return bool(cells)


def _tokens_flat(tray) -> bool:
    cells = [c for c in tray["cells"] if P.on_edge(c)]
    for c in cells:
        c["standing"] = False
    return bool(cells)


def _more_piles(tray) -> bool:
    cells = [c for c in tray["cells"] if c["kind"] in ("cards", "stack") and c["piles"]]
    for c in cells:
        c["piles"] = 0
    return bool(cells)


LOWER = (("no lid", _no_lid), ("cards leaning back", _leaning), ("cards laid flat", _flat), ("tokens laid flat", _tokens_flat), ("more piles", _more_piles))


def _helps(plan, tray) -> List[str]:
    """The fewest changes that make a tray low enough: ["no lid", "more piles"] are two ways, each enough by itself."""
    for many in range(1, len(LOWER) + 1):
        ways = []
        for some in itertools.combinations(LOWER, many):
            trial = copy.deepcopy(tray)
            if all([change(trial) for _text, change in some]) and _blocks(plan, trial, options(plan, trial)):
                ways.append(" and ".join(text for text, _change in some))
        if ways:
            return ways
    return []


def _too_large(plan, trays) -> str:
    """Why these trays have no shape that fits in the box, in mm, and what would help each of them."""
    lx, ly, lz = P.usable(plan)
    room, said = lz - 0.5, {}
    for tray in trays:
        high = lowest(plan, tray)
        if high is None or high <= room:
            why = "too long or too wide" + ("" if plan.get("single") else " for the box") + (f" or the printer ({P.bed(plan)[0]:g} × {P.bed(plan)[1]:g} mm)" if high is None else "")
        else:
            why = f"{high:.1f} mm high, {high - room:.1f} mm too much"
        said.setdefault((why, ", or ".join(_helps(plan, tray))), []).append(tray["name"])
    under = " under the boards" if plan["top"] else ""
    text = [f"{len(trays)} tray{'s do' if len(trays) > 1 else ' does'} not fit: there is {room:.1f} mm of height{under}."]
    for (why, helps), names in list(said.items())[:3]:
        text.append(f"{', '.join(names)}: {why}." + (f" What helps: {helps}." if helps else ""))
    return " ".join(text)


def _best(tray, found, room) -> List[tuple]:
    least = tray.get("least") or (0.0, 0.0, 0.0)            # what the user asked for at least
    found = {(max(w, least[0]), max(d, least[1]), max(h, min(least[2], room))) for w, d, h in found}
    return sorted(o for o in found if not any(q != o and all(a <= b for a, b in zip(q, o)) for q in found))


def _blocks(plan, tray, options) -> List[tuple]:
    """(w, d, h, across, deep, high, option) for the copies of a tray kept together."""
    n, gap, sink = P.copies(plan, tray), plan["gap"], P.nest(plan, tray, tray)
    lx, ly, lz = P.usable(plan)
    out = []
    for w, d, h in options:
        for high in range(1, n + 1):
            for across in range(1, n // high + 1):
                if n % (high * across):
                    continue
                deep = n // (high * across)
                size = (across * (w + gap) - gap, deep * (d + gap) - gap, high * (h - sink) + sink)
                if size[2] <= lz - 0.5 and min(size[:2]) <= min(lx, ly) and max(size[:2]) <= max(lx, ly):
                    out.append((*size, across, deep, high))
    return out


def _weights(plan, blocks) -> dict:
    """{(tray, block): mm³ of plastic} for all copies of each tray."""
    trays, out = {t["id"]: t for t in plan["trays"]}, {}
    for tid, some in blocks.items():
        if trays[tid].get("pile"):
            continue
        sink, gap = P.nest(plan, trays[tid], trays[tid]), plan["gap"]
        for block in some:
            w, d, h, across, deep, high = block
            one = (w + gap) / across - gap, (d + gap) / deep - gap, (h - sink) / high + sink
            out[tid, block] = across * deep * high * weight.plastic(plan, trays[tid], *(v + 1e-6 for v in one))
    return out


class _Item:
    """A block where it lies in a row. `over` is what stands on it: a region on a pile of boards, one more tray on a tray."""
    __slots__ = ("tid", "block", "turned", "over")

    def __init__(self, tid, block, turned):
        self.tid, self.block, self.turned, self.over = tid, block, turned, None

    @property
    def size(self):
        w, d = self.block[:2]
        return (d, w) if self.turned else (w, d)


class _Region:
    """Rows of items on a floor of w x d with h of height: a layer of the box, or the top of a pile."""
    __slots__ = ("w", "d", "h", "rows", "used", "single")

    def __init__(self, w, d, h, single=False):
        self.w, self.d, self.h, self.rows, self.used, self.single = w, d, h, [], 0.0, single     # row: [depth, items, width used]

    def put(self, tid, block, turns, gap) -> Optional[_Item]:
        if block[2] > self.h + 0.01 or self.single and self.rows:
            return None
        for turned in turns:
            item = _Item(tid, block, turned)
            a, b = item.size
            for row in self.rows:
                if row[2] + a <= self.w + 0.01 and b <= row[0] + 0.01:
                    break
            else:
                if self.used + b > self.d + 0.01 or a > self.w + 0.01:
                    continue
                row = [b, [], 0.0]
                self.rows.append(row)
                self.used += b + gap
            row[1].append(item)
            row[2] += a + gap
            return item
        return None

    def items(self):
        return [(row, item) for row in self.rows for item in row[1]]


def _put_over(plan, region, tid, block, turns, piles, more) -> bool:
    """On something that is there already: beside others on a pile of boards, or on a tray of about the same size. `more` is how
    much higher the region may become for it."""
    gap, trays = plan["gap"], {t["id"]: t for t in plan["trays"]}
    for row, host in region.items():
        own = host.block[2]
        if host.tid in piles:
            over = host.over or _Region(*host.size, 0.0)
            over.h = region.h - own
            grow = block[2] - over.h
            if 0 < grow <= more:
                over.h += grow
            if over.put(tid, block, turns, gap):
                host.over, region.h = over, max(region.h, own + over.h)
                return True
            if host.over and _put_over(plan, over, tid, block, turns, piles, 0.0):
                return True
        elif tid not in piles and host.over is None and block[3:] == host.block[3:] == (1, 1, 1):
            sink = P.nest(plan, trays[tid], trays[host.tid])
            if sink is None:
                continue
            high = own + block[2] - sink
            if high > region.h + max(0.0, more):
                continue
            for turned in turns:
                if sink == P.SLIDE_NEST and turned != host.turned:
                    continue                                # the grooves in its foot are on two sides only
                a, b = _Item(tid, block, turned).size
                if 0 <= host.size[0] - a <= NEST and 0 <= host.size[1] - b <= NEST:
                    host.over = _Region(*host.size, high - own + sink, single=True)
                    host.over.put(tid, block, (turned,), gap)
                    region.h = max(region.h, high)
                    return True
    return False


def _start(blocks, rng, piles) -> list:
    """A random puzzle: [tray, which of its shapes, turned first, looks for something to stand on first] in the order they are put down."""
    state = [[tid, rng.randrange(len(shapes)), rng.random() < 0.5, rng.random() < 0.4] for tid, shapes in blocks.items()]
    rng.shuffle(state)
    if rng.random() < 0.7:
        state.sort(key=lambda s: -blocks[s[0]][s[1]][2])        # tall ones together
    if piles and rng.random() < 0.5:
        state.sort(key=lambda s: s[0] not in piles)             # boards first: others can stand on them
    return state


def _change(state, blocks, rng) -> list:
    """The puzzle with one or two pieces changed."""
    new = [list(s) for s in state]
    for _ in range(rng.choice((1, 1, 2))):
        i, what = rng.randrange(len(new)), rng.random()
        if what < 0.4 and len(blocks[new[i][0]]) > 1:
            new[i][1] = rng.randrange(len(blocks[new[i][0]]))
        elif what < 0.7:
            new.insert(rng.randrange(len(new)), new.pop(i))
        elif what < 0.85:
            new[i][2] = not new[i][2]
        else:
            new[i][3] = not new[i][3]
    return new


def _try(plan, blocks, state, inner, piles, weights) -> Optional[tuple]:
    """(cost, layers, mm too high) of one puzzle. None: something is wider than the box."""
    width, length, height = inner
    gap, layers = plan["gap"], []
    for tid, which, turned, up_first in state:
        block, turns = blocks[tid][which], (turned, not turned)
        left = max(0.0, height - sum(l.h for l in layers))
        up = lambda: any(_put_over(plan, l, tid, block, turns, piles, left) for l in layers)
        flat = lambda: any(l.put(tid, block, turns, gap) for l in layers)
        if (up() or flat()) if up_first else (flat() or up()):
            continue
        layer = _Region(width, length, block[2])
        if not layer.put(tid, block, turns, gap):
            return None
        layers.append(layer)
    over = max(0.0, sum(l.h for l in layers) - height)
    return _cost(plan, layers, inner, piles, weights) if over < 0.01 else 0.0, layers, over


def _search(plan, blocks, inner, piles, tries, weights) -> Optional[dict]:
    """The best plan found: from several random puzzles, each made better a little at a time. One that is only too high, or has a
    tray that rocks, is a step on the way but never the answer when there is a sound one."""
    rng, tested, answer = random.Random(1), {}, None

    def test(cost, layers):
        """(what is wrong: 0 nothing, 1 a pile nobody reaches or a tray in pieces, 2 an error; the plan with places)."""
        key = round(cost, 1)
        if key not in tested:
            trial = {**plan, "trays": list(plan["trays"])}
            trial["places"] = _fill(trial, layers, inner)
            level_out(trial)
            wrong = P.checks(trial)
            tested[key] = 2 if any(c.level == "error" for c in wrong) else int(any(c.shut or c.cut for c in wrong)), trial
        return tested[key]

    for _ in range(STARTS):
        best = state = None                                 # (mm too high, what is wrong, cost)
        for step in range(tries // STARTS):
            trial = _start(blocks, rng, piles) if best is None or step < 40 else _change(state, blocks, rng)
            got = _try(plan, blocks, trial, inner, piles, weights)
            if got is None:
                continue
            cost, layers, over = got
            if over >= 0.01:
                rank = (over, 0, 0.0)
            elif best is not None and (0.0, 0, cost) > best:
                continue                                    # no better even if nothing is wrong with it
            else:
                wrong, done = test(cost, layers)
                rank = (0.0, wrong, cost)
                if answer is None or rank < answer[0]:
                    answer = rank, done
            if best is None or rank <= best:
                best, state = rank, trial
    return answer and answer[1]


def _grown(plan, layers, height) -> List[float]:
    """How high each layer gets: as it is when the trays stay small, its share of the box, or an equal part of what is left."""
    if plan.get("compact"):
        return [l.h for l in layers]
    shares = [P.step_for(plan, l.h) for l in layers]
    if sum(shares) <= height + 0.01:
        return shares
    more = max(0.0, height - sum(l.h for l in layers)) / len(layers)
    return [l.h + more for l in layers]


def _cost(plan, layers, inner, piles, weights) -> float:
    """Plastic in mm³ (`weights`: of the trays that stay small), and how much of the box is taken from everything else."""
    width, length, height = inner
    wall, floor, gap = plan["wall"], plan["floor"], plan["gap"]
    small = plan.get("compact")
    shaped = {t["id"] for t in plan["trays"] if t.get("made")}      # compartments of many kinds, which can lie in many ways
    shared = P.share(plan) > 1

    def spare(size_x, size_y, tall, grown):            # grown trays: more floor and wall; a frame: four walls
        if min(size_x, size_y) > SPACER_FROM:
            return wall * 2 * (size_x + size_y) * tall + 400.0
        return floor * size_x * size_y + wall * 2 * grown * tall

    def region(r, tall, last) -> float:
        cost = 0.0
        frame = min(tall, max(SPACER_LOW, tall / 3)) if last else tall
        for depth, items, wide in r.rows:
            if small:
                cost += ROOM * tall * depth * r.w
            else:
                spare_x = r.w - wide + gap
                cost += spare(spare_x, depth, frame if spare_x > SPACER_FROM else tall, spare_x)
            for item in items:
                bw, bd, bh, across, deep, high = item.block
                if item.over:
                    cost += region(item.over, max(0.0, tall - bh), last)
                if item.tid in piles:
                    continue
                one_h = bh if small or item.over else (P.step_for(plan, bh) if shared and last else tall) / high + P.sink()
                plastic = floor * bw * bd * high + across * deep * high * wall * 2 * (bw / across + bd / deep) * one_h
                if small:
                    plastic = weights[item.tid, item.block]
                if item.tid in shaped:
                    one = bw / across, bd / deep
                    plastic *= narrow(*one) if small else max(1.0, 1.0 + max(one) / min(one) - LONG)
                cost += plastic
                if not small:
                    cost += floor * item.size[0] * (depth - item.size[1]) * high
        if not small:
            spare_y = r.d - r.used + gap
            cost += spare(r.w, spare_y, frame if spare_y > SPACER_FROM else tall, spare_y)
        return cost
    total = sum(region(l, tall, l is layers[-1]) for l, tall in zip(layers, _grown(plan, layers, height))) + 800.0 * (len(layers) - 1)
    return total + height_cost(plan) * sum(l.h for l in layers) if small else total


def _fill(plan, layers, inner) -> List[dict]:
    """Places with real sizes: rows and trays share the room that is left, or a frame takes it when it is large."""
    width, length, height = inner
    gap, side, small = plan["gap"], plan["side"], bool(plan.get("compact"))
    limit, shared = FRAME_FROM if small else SPACER_FROM, P.share(plan) > 1
    trays = {t["id"]: t for t in plan["trays"]}
    plan["trays"] = [t for t in plan["trays"] if not t["spacer"] or t.get("pile")]
    out = []

    def spacer(x, y, w, d, h, at):
        if min(w, d) < 8.0 or h < 4.0:
            return
        parts = [(x, y, w, d)]
        while not all(P.fits_bed(plan, *p[2:]) for p in parts):
            parts = [q for px, py, pw, pd in parts for q in (
                [(px, py, (pw - gap) / 2, pd), (px + (pw + gap) / 2, py, (pw - gap) / 2, pd)] if pw >= pd else
                [(px, py, pw, (pd - gap) / 2), (px, py + (pd + gap) / 2, pw, (pd - gap) / 2)])]
        for px, py, pw, pd in parts:
            tray = P.new_tray(plan, "Spacer", [], lid=False, spacer=True)
            tray["color"] = [0.55, 0.57, 0.60]
            out.append(_place(tray["id"], 0, at, px, py, pw, pd, h, False))

    def region(r, x0, y0, w, d, tall, last, level) -> int:
        """Places a region's items; returns how many levels they take."""
        frame_h = min(tall, max(SPACER_LOW, tall / 3)) if last else tall
        spare_y = d - r.used + gap
        grow_y = 0.0 if spare_y > limit and not r.single else spare_y / len(r.rows)
        y, most = y0, 1
        for depth, items, wide in r.rows:
            deep_row = depth + grow_y
            spare_x = w - wide + gap
            grow_x = 0.0 if spare_x > limit and not r.single else spare_x / len(items)
            x = x0
            for item in items:
                pile = trays[item.tid].get("pile")
                bh, across, deep, high = item.block[2:]
                a = item.size[0] + grow_x
                if pile:                                        # boards do not grow
                    pw, pd = item.size
                    out.append({**_place(item.tid, 0, level, x, y, 1, 1, bh, item.turned), **dict(zip("wdh", trays[item.tid]["size"]))})
                    if item.over:
                        most = max(most, 1 + region(item.over, x, y, pw, pd, tall - bh, last, level + 1))
                    x += a + gap
                    continue
                nx, ny = (deep, across) if item.turned else (across, deep)
                one_a, one_b = (a - (nx - 1) * gap) / nx, (deep_row - (ny - 1) * gap) / ny
                own = bh if small and last or item.over else P.step_for(plan, bh) if shared and last else tall     # what carries others is level
                sink = P.nest(plan, trays[item.tid], trays[item.tid])
                one_h = (own - sink) / high + sink
                for i in range(P.copies(plan, trays[item.tid])):
                    up, rest = i // (nx * ny), i % (nx * ny)
                    w1, d1 = (one_b, one_a) if item.turned else (one_a, one_b)
                    out.append(_place(item.tid, i, level + up, x + (rest % nx) * (one_a + gap),
                                      y + (rest // nx) * (one_b + gap), w1, d1, one_h, item.turned))
                most = max(most, high)
                if item.over:
                    guest = trays[item.over.rows[0][1][0].tid]
                    most = max(most, 1 + region(item.over, x, y, a, deep_row, tall - bh + (P.nest(plan, guest, trays[item.tid]) or 0.0),
                                                last, level + 1))
                x += a + gap
            if spare_x > limit and not r.single:
                spacer(x, y, x0 + w - x, deep_row, frame_h, level)
            y += deep_row + gap
        if spare_y > limit and not r.single:
            spacer(x0, y, w, y0 + d - y, frame_h, level)
        return most

    level = 0
    layers = sorted(layers, key=lambda l: -sum(r[0] * r[2] for r in l.rows))    # the fullest layer carries the others
    for layer, tall in zip(layers, _grown(plan, layers, height)):
        level += region(layer, side, side, width, length, tall, layer is layers[-1], level)
    return out


def _place(tid, copy_no, level, x, y, w, d, h, turned) -> dict:
    down = lambda v: int(v * 100 + 1e-6) / 100.0       # never rounded up into a neighbour
    return {"tray": tid, "copy": copy_no, "level": level, "x": round(x, 3), "y": round(y, 3), "w": down(w), "d": down(d),
            "h": down(h), "turned": turned}


def level_out(plan) -> None:
    """A tray that goes down into a rim ends lower than its neighbours that stand on one: raise it to their height."""
    lz = P.usable(plan)[2] - 0.5
    for level in sorted({p["level"] for p in plan["places"]}):
        placed = [a for a in P.settle(plan) if a.place["level"] == level and not a.tray["spacer"]]
        if len({round(a.z, 2) for a in placed}) < 2:
            continue
        top = min(lz, max(a.top for a in placed))
        for a in placed:
            if 0 < top - a.top < 3.0:
                a.place["h"] = round(a.place["h"] + top - a.top, 2)


def arrange(plan, tries: int = 6000) -> Optional[str]:
    """Gives every tray a place in `plan`, and fills what is left when that is chosen. Returns what stands in the way, or None."""
    from omacad.model.game_insert import fill
    fill.clear(plan)
    said = _with_boards(plan, tries)
    if said is None and fill.is_on(plan) and not plan.get("single"):
        fill.fill(plan)
    return said


def _with_boards(plan, tries: int) -> Optional[str]:
    """The same for the trays that hold something, with piles of boards beside them where that makes it all lower. The places are
    left as they were when something stands in the way."""
    from omacad.model.game_insert import boards, solids
    piles = plan.get("boards") or []
    if not piles:
        boards.lift_out(plan)
        return _arrange(plan, tries)
    lx, ly = (v - 2 * plan["side"] for v in plan["box"][:2])
    fits = lambda i: (lambda w, d, _h: min(w, d) <= min(lx, ly) and max(w, d) <= max(lx, ly))(*boards.size(plan, piles[i]))
    down = [i for i, p in enumerate(piles) if p.get("lies") == "beside"]
    maybe = [i for i, p in enumerate(piles) if p.get("lies", "auto") == "auto" and fits(i)] if plan.get("compact") else []

    def attempt(which, tries):
        trial = {**plan, "trays": list(plan["trays"]), "places": list(plan["places"]), "boards": [dict(p) for p in piles]}
        boards.put_down(trial, which)
        boards.measure(trial)
        said = _arrange(trial, tries)
        if said:
            return LARGE, said, trial
        placed = P.settle(trial)                            # lower is better, but not for any amount of plastic
        return trial["top"] + max(a.top for a in placed) + solids.grams(solids.build(trial, placed)) / GRAMS_A_MM, None, trial
    best = attempt(down, tries)
    for _ in range(4):                                      # piles that share a layer on top only help together
        on_top = {}
        for b in boards.lay_out({**plan, "boards": [{**p, "down": i in down} for i, p in enumerate(piles)]}):
            on_top.setdefault(b.z, []).append(b.index)
        groups = [g for g in on_top.values() if all(i in maybe for i in g)]
        groups += [[i] for i in maybe if i not in down and [i] not in groups]
        got = min((attempt(down + g, 1500) + (g,) for g in groups[:8]), key=lambda t: t[0], default=None)
        if got is None or got[0] >= best[0] - 0.5:
            break
        best, down = got[:3], down + got[3]
    _, said, trial = best
    if said:
        boards.lift_out(plan)
        boards.measure(plan)
        return said
    for pile, new in zip(piles, trial["boards"]):           # the guide holds on to the piles themselves
        pile.pop("down", None)
        pile.update(new)
    plan.update({k: trial[k] for k in ("trays", "places", "top")})
    return None


def _by_itself(plan) -> Optional[str]:
    """A tray for no box in particular: the shape with the least plastic that is not much wider for it. More than one lie side by side."""
    trays = [t for t in plan["trays"] if t["cells"] and not t["spacer"]]
    if not trays:
        return "Add some contents first."
    blocks = {t["id"]: _blocks(plan, t, options(plan, t)) for t in trays}
    large = [t for t in trays if not blocks[t["id"]]]
    if large:
        return _too_large(plan, large)
    weights, x, places = _weights(plan, blocks), plan["side"], []
    cost = lambda tid, b: weights[tid, b] * narrow(*b[:2]) + AREA * b[0] * b[1]
    for tray in trays:
        ranked = sorted(blocks[tray["id"]], key=lambda b: cost(tray["id"], b))
        tried = []
        for n, (w, d, h, *_many) in enumerate(ranked):
            place = _place(tray["id"], 0, 0, x, plan["side"], w, d, h, False)
            found = P.checks({**plan, "trays": [tray], "places": [place]})
            wrong = 2 if any(c.level == "error" for c in found) else int(any(c.shut or c.cut for c in found))
            tried.append((wrong, n, place))
            if not wrong:
                break
        places.append(min(tried, key=lambda t: t[:2])[2])
        x += places[-1]["w"] + ASIDE
    plan["trays"], plan["places"] = trays, places
    return None


def _arrange(plan, tries: int) -> Optional[str]:
    """Gives every tray a place in `plan`. Returns what stands in the way, or None; then the plan is left as it was."""
    if plan.get("single"):
        return _by_itself(plan)
    lx, ly, lz = P.usable(plan)
    side = plan["side"]
    inner = (lx - 2 * side, ly - 2 * side, lz - 0.5)
    if min(inner) <= 5:
        return "The box has no room left for trays: check its size and the height of the boards."
    blocks, large = {}, []
    for tray in plan["trays"]:
        if tray.get("pile"):
            w, d, h = tray["size"]
            if h > inner[2]:
                return f"{tray['name']} is too high to lie beside the trays."
            blocks[tray["id"]] = [(w, d, h, 1, 1, 1)]
            continue
        if tray["spacer"] or tray.get("bag"):
            continue
        if not tray["cells"]:
            return f"{tray['name']} has no contents yet."
        blocks[tray["id"]] = _blocks(plan, tray, options(plan, tray))
        if not blocks[tray["id"]]:
            large.append(tray)
    if large:
        return _too_large(plan, large)
    if not any(not t["spacer"] and not t.get("bag") for t in plan["trays"]):
        return "Add some contents first."
    weights = _weights(plan, blocks) if plan.get("compact") else {}
    trial = _search(plan, blocks, inner, {t["id"] for t in plan["trays"] if t.get("pile")}, tries, weights)
    if trial is None:
        return ("The trays do not fit in the box together. " + ("Trays that fill the whole height, f" if P.share(plan) > 1 else "F")
                + "ewer lids, thinner walls or sleeves, or fewer boards on top would help.")
    plan["trays"], plan["places"] = trial["trays"], trial["places"]
    return None
