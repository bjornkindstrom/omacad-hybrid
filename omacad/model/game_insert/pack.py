"""Finds places for all trays: rows of trays in layers, grown to fill the box so that nothing can slide.

A seeded random search over which shape each tray gets, how one player's copies are stacked, and the order of the rows;
the same plan always gives the same answer."""
import random
from typing import List, Optional

from omacad.model.game_insert import plan as P

HEIGHTS = (8.0, 11.0, 14.0, 18.0, 22.0, 27.0, 33.0, 40.0, 50.0, 65.0)     # inside a tray
DEPTHS = (35.0, 45.0, 60.0, 80.0, 105.0)                                   # tried for trays that are only poured
SPACER_FROM = 45.0          # a frame costs less than growing the trays by more than this
CANDIDATES = 60             # arrangements that are looked at closely
SPACER_LOW = 12.0           # height of a frame nothing stands on


def options(plan, tray) -> List[tuple]:
    """(w, d, h) the tray can be made in, without those another beats in every way."""
    found = set()
    room = P.usable(plan)[2] - 0.5
    if tray.get("layout"):
        from omacad.model.game_insert import design
        for inside in HEIGHTS + (P.headroom(plan, tray, room),):
            found.update(o for o in design.smallest(plan, tray, inside) if o[2] <= room)
        return _best(tray, found, room)
    fixed = any(c["kind"] in ("cards", "stack") for c in tray["cells"])
    for inside in HEIGHTS + (P.headroom(plan, tray, room),):
        for depth in ((None,) if fixed else DEPTHS):
            for turned, rows in ((False, 1), (True, 1), (False, 2), (True, 2)):
                got = P.smallest(plan, tray, inside, depth, turned, rows)
                if got and got[2] <= room and max(got[:2]) <= P.BED:
                    found.add(tuple(round(v + 0.04, 1) for v in got))
    return _best(tray, found, room)


def _best(tray, found, room) -> List[tuple]:
    least = tray.get("least") or (0.0, 0.0, 0.0)            # what the user asked for at least
    found = {(max(w, least[0]), max(d, least[1]), max(h, min(least[2], room))) for w, d, h in found}
    return sorted(o for o in found if not any(q != o and all(a <= b for a, b in zip(q, o)) for q in found))


def _blocks(plan, tray, options) -> List[tuple]:
    """(w, d, h, across, deep, high, option) for the copies of a tray kept together."""
    n, gap = P.copies(plan, tray), plan["gap"]
    lx, ly, lz = P.usable(plan)
    out = []
    for w, d, h in options:
        for high in range(1, n + 1):
            for across in range(1, n // high + 1):
                if n % (high * across):
                    continue
                deep = n // (high * across)
                size = (across * (w + gap) - gap, deep * (d + gap) - gap, high * (h - P.sink()) + P.sink())
                if size[2] <= lz - 0.5 and min(size[:2]) <= min(lx, ly) and max(size[:2]) <= max(lx, ly):
                    out.append((*size, across, deep, high))
    return out


def _try(plan, blocks, rng, inner) -> Optional[tuple]:
    """One random arrangement: (cost, layers); a layer is (height, [row]) and a row (depth, [(tray, block, turned)])."""
    width, length, height = inner
    gap = plan["gap"]
    order = list(blocks)
    rng.shuffle(order)
    chosen = [(tid, rng.choice(blocks[tid])) for tid in order]
    if rng.random() < 0.7:
        chosen.sort(key=lambda c: -c[1][2])                     # tall ones together
    layers = []
    for tid, block in chosen:
        w, d, h = block[:3]
        turns = [False, True]
        rng.shuffle(turns)
        spot = None
        for layer in layers:
            if h > layer[0] + 0.01:
                continue
            for turned in turns:
                a, b = (d, w) if turned else (w, d)
                for row in layer[1]:
                    if row[2] + a <= width + 0.01 and b <= row[0] + 0.01:
                        spot = (row, a, turned)
                        break
                if spot is None and layer[2] + b <= length + 0.01 and a <= width + 0.01:
                    row = [b, [], 0.0]
                    layer[1].append(row)
                    layer[2] += b + gap
                    spot = (row, a, turned)
                if spot:
                    break
            if spot:
                break
        if spot is None:
            turned = next((t for t in turns if (d if t else w) <= width + 0.01 and (w if t else d) <= length + 0.01), None)
            if turned is None or sum(l[0] for l in layers) + h > height + 0.01:
                return None
            a, b = (d, w) if turned else (w, d)
            row = [b, [], 0.0]
            layers.append([h, [row], b + gap])
            spot = (row, a, turned)
        row, a, turned = spot
        row[1].append((tid, block, turned))
        row[2] += a + gap
    return _cost(plan, layers, inner), layers


def _cost(plan, layers, inner) -> float:
    """Plastic in mm³ once the layers are grown to fill the box, and a little for every extra layer to lift out."""
    width, length, height = inner
    wall, floor, gap = plan["wall"], plan["floor"], plan["gap"]
    grow_z = (height - sum(l[0] for l in layers)) / len(layers)
    cost = 0.0

    def spare(size_x, size_y, tall, grown):            # grown trays: more floor and wall; a frame: four walls
        if min(size_x, size_y) > SPACER_FROM:
            return wall * 2 * (size_x + size_y) * tall + 400.0
        return floor * size_x * size_y + wall * 2 * grown * tall

    for i, (h, rows, used) in enumerate(layers):
        tall = h + grow_z
        frame = min(tall, max(SPACER_LOW, tall / 3)) if i == len(layers) - 1 else tall
        for depth, items, wide in rows:
            spare_x = width - wide + gap
            cost += spare(spare_x, depth, frame if spare_x > SPACER_FROM else tall, spare_x)
            for _, (bw, bd, _h, across, deep, high), turned in items:
                n = across * deep * high
                one_h = tall / high + P.sink()
                cost += floor * bw * bd * high + n * wall * 2 * (bw / across + bd / deep) * one_h
                cost += floor * (bd if turned else bw) * (depth - (bw if turned else bd)) * high
        spare_y = length - used + gap
        cost += spare(width, spare_y, frame if spare_y > SPACER_FROM else tall, spare_y)
    return cost + 800.0 * (len(layers) - 1)


def _fill(plan, layers, inner) -> List[dict]:
    """Places with real sizes: rows and trays share the room that is left, or a frame takes it when it is large."""
    width, length, height = inner
    gap, side = plan["gap"], plan["side"]
    trays = {t["id"]: t for t in plan["trays"]}
    plan["trays"] = [t for t in plan["trays"] if not t["spacer"]]
    out, level, z = [], 0, 0.0
    layers = sorted(layers, key=lambda l: -sum(r[0] * r[2] for r in l[1]))      # the fullest layer carries the others
    spare_z = height - sum(l[0] for l in layers)

    def spacer(x, y, w, d, h, at):
        if min(w, d) < 8.0:
            return
        parts = [(x, y, w, d)]
        while max(max(p[2], p[3]) for p in parts) > P.BED:
            parts = [q for px, py, pw, pd in parts for q in (
                [(px, py, (pw - gap) / 2, pd), (px + (pw + gap) / 2, py, (pw - gap) / 2, pd)] if pw >= pd else
                [(px, py, pw, (pd - gap) / 2), (px, py + (pd + gap) / 2, pw, (pd - gap) / 2)])]
        for px, py, pw, pd in parts:
            tray = P.new_tray(plan, "Spacer", [], lid=False, spacer=True)
            tray["color"] = [0.55, 0.57, 0.60]
            out.append(_place(tray["id"], 0, at, px, py, pw, pd, h, False))

    for n, (tall, rows, used) in enumerate(layers):
        last = n == len(layers) - 1
        tall += spare_z / len(layers)
        frame_h = min(tall, max(SPACER_LOW, tall / 3)) if last else tall
        spare_y = length - used + gap
        grow_y = 0.0 if spare_y > SPACER_FROM else spare_y / len(rows)
        y, most = side, 0
        for depth, items, wide in rows:
            deep_row = depth + grow_y
            spare_x = width - wide + gap
            grow_x = 0.0 if spare_x > SPACER_FROM else spare_x / len(items)
            x = side
            for tid, (bw, bd, _bh, across, deep, high), turned in items:
                a = (bd if turned else bw) + grow_x
                nx, ny = (deep, across) if turned else (across, deep)
                one_a, one_b = (a - (nx - 1) * gap) / nx, (deep_row - (ny - 1) * gap) / ny
                one_h = (tall - P.sink()) / high + P.sink()
                for i in range(P.copies(plan, trays[tid])):
                    up, rest = i // (nx * ny), i % (nx * ny)
                    w, d = (one_b, one_a) if turned else (one_a, one_b)
                    out.append(_place(tid, i, level + up, x + (rest % nx) * (one_a + gap),
                                      y + (rest // nx) * (one_b + gap), w, d, one_h, turned))
                most = max(most, high)
                x += a + gap
            if spare_x > SPACER_FROM:
                spacer(x, y, side + width - x, deep_row, frame_h, level)
            y += deep_row + gap
        if spare_y > SPACER_FROM:
            spacer(side, y, width, side + length - y, frame_h, level)
        level += most
        z += tall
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
    """Gives every tray a place in `plan`. Returns what stands in the way, or None; then the plan is left as it was."""
    lx, ly, lz = P.usable(plan)
    side = plan["side"]
    inner = (lx - 2 * side, ly - 2 * side, lz - 0.5)
    if min(inner) <= 5:
        return "The box has no room left for trays: check its size and the height of the boards."
    blocks = {}
    for tray in plan["trays"]:
        if tray["spacer"] or tray.get("bag"):
            continue
        if not tray["cells"]:
            return f"{tray['name']} has no contents yet."
        blocks[tray["id"]] = _blocks(plan, tray, options(plan, tray))
        if not blocks[tray["id"]]:
            return f"{tray['name']} does not fit in the box in any shape."
    if not blocks:
        return "Add some contents first."
    rng, found = random.Random(1), {}
    for _ in range(tries):
        got = _try(plan, blocks, rng, inner)
        if got:
            found.setdefault(round(got[0], 1), got[1])
    if not found:
        return "The trays do not fit in the box together. Fewer lids, thinner sleeves or fewer boards on top would help."
    first = steady = None
    for cost in sorted(found)[:CANDIDATES]:                 # the cheapest where every tray also stands steadily
        trial = {**plan, "trays": list(plan["trays"])}
        trial["places"] = _fill(trial, found[cost], inner)
        level_out(trial)
        first = first or trial
        wrong = P.checks(trial)
        if any(c.level == "error" for c in wrong):
            continue
        steady = steady or trial
        if not any(c.shut for c in wrong):                  # and every pile can be reached
            break
    else:
        trial = steady or first
    plan["trays"], plan["places"] = trial["trays"], trial["places"]
    return None
