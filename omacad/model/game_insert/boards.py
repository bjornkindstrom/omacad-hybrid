"""Boards, mats and books in piles: on top of the trays, beside each other where there is room, or down beside the trays.

`plan["boards"]` is a list of piles {"name", "w", "d", "h"}; w or d 0 is as large as the box. `plan["top"]` is the height they
take together, and is what everything else reads; without piles it is typed directly. "lies" is what the user wants: "auto", "top" or
"beside". One that was put beside the trays has "down": True and a stand-in among the trays that is not printed."""
import random
from typing import List, NamedTuple, Optional

from omacad.model.game_insert import plan as P


class Lying(NamedTuple):
    index: int
    x: float
    y: float
    z: float                # above the lowest pile's underside
    w: float
    d: float
    h: float


def size(plan, pile) -> tuple:
    lx, ly = plan["box"][:2]
    return pile["w"] or lx, pile["d"] or ly, pile["h"]


def too_large(plan) -> List[str]:
    """Names of piles that do not go into the box any way round."""
    lx, ly = sorted(plan["box"][:2])
    out = []
    for pile in plan.get("boards", ()):
        a, b = sorted(size(plan, pile)[:2])
        if a > lx + 0.01 or b > ly + 0.01:
            out.append(pile["name"])
    return out


def _layer_spot(layer, w, d, lx, ly) -> Optional[tuple]:
    """(x, y, w, d) in a layer of rows [y, depth, used]; opens a row when there is room."""
    for a, b in ((w, d), (d, w)):
        for row in layer:
            if row[2] + a <= lx + 0.01 and b <= row[1] + 0.01:
                x, row[2] = row[2], row[2] + a
                return x, row[0], a, b
    for a, b in ((w, d), (d, w)) if min(w, d) > 0 else ():
        y = layer[-1][0] + layer[-1][1] if layer else 0.0
        if a <= lx + 0.01 and y + b <= ly + 0.01:
            layer.append([y, b, a])
            return 0.0, y, a, b
    return None


def lay_out(plan) -> List[Lying]:
    """The piles in as low a layout as was found; the same piles always give the same one."""
    piles = plan.get("boards") or []
    lx, ly = plan["box"][:2]
    order = sorted((i for i, p in enumerate(piles) if not p.get("down")), key=lambda i: -piles[i]["h"])
    rng, best = random.Random(1), None
    for attempt in range(1 if len(order) < 2 else 150):
        layers = []                                         # [rows, height, [(index, x, y, w, d)]]
        for i in order:
            w, d, h = size(plan, piles[i])
            if attempt and rng.random() < 0.5:
                w, d = d, w
            for layer in layers:
                spot = _layer_spot(layer[0], w, d, lx, ly)
                if spot:
                    break
            else:
                layer = [[], 0.0, []]
                layers.append(layer)
                spot = _layer_spot(layer[0], w, d, lx, ly) or (0.0, 0.0, w, d)
            layer[1] = max(layer[1], h)
            layer[2].append((i, *spot))
        total = sum(l[1] for l in layers)
        if best is None or total < best[0] - 1e-6:
            best = (total, layers)
        rng.shuffle(order)
    out, z = [], 0.0
    for _, high, items in sorted(best[1], key=lambda l: -sum(i[3] * i[4] for i in l[2])) if order else ():
        out += [Lying(i, x, y, z, w, d, piles[i]["h"]) for i, x, y, w, d in items]
        z += high
    return out


def height(plan) -> float:
    return max((b.z + b.h for b in lay_out(plan)), default=0.0)


def measure(plan) -> None:
    """Keeps `top` in step with the piles. One beside the trays that was changed goes back on top until all is arranged again."""
    piles = plan.get("boards") or []
    want = {p["name"]: tuple(round(v, 2) for v in size(plan, p)) for p in piles if p.get("down")}
    have = {t["name"]: tuple(t["size"]) for t in plan["trays"] if t.get("pile")}
    if want != have or len(want) != sum(bool(p.get("down")) for p in piles):
        lift_out(plan)
    if piles:
        plan["top"] = round(height(plan), 2)


def lift_out(plan) -> None:
    """No pile lies beside the trays."""
    gone = {t["id"] for t in plan["trays"] if t.get("pile")}
    plan["trays"] = [t for t in plan["trays"] if t["id"] not in gone]
    plan["places"] = [p for p in plan["places"] if p["tray"] not in gone]
    for pile in plan.get("boards") or ():
        pile.pop("down", None)


def put_down(plan, indices) -> None:
    """Exactly these piles get a stand-in among the trays, for the packer to find a place for."""
    lift_out(plan)
    for i in indices:
        pile = plan["boards"][i]
        pile["down"] = True
        tray = P.new_tray(plan, pile["name"], [], lid=False, spacer=True)
        tray.update(pile=True, size=[round(v, 2) for v in size(plan, pile)], color=[0.80, 0.70, 0.52])


def to_tray(plan, index: int) -> dict:
    """A pile that should lie in a tray of its own instead of on top."""
    pile = plan["boards"].pop(index)
    w, d, h = size(plan, pile)
    lift_out(plan)
    tray = P.new_tray(plan, pile["name"], [P.new_cell("stack", name=pile["name"], count=1, w=w, h=d, t=max(0.2, h))], lid=False)
    if plan["boards"]:
        measure(plan)
    else:
        plan["top"] = 0.0
    return tray
