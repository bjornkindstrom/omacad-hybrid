"""Fills the room that is left in the box with empty trays: as few and as large as they can be.

plan["fill"] has the choices for each of them, [{"name", "lid", "parts"}], the largest first; without it nothing is filled. The
trays themselves are made again whenever the others are arranged, and know their place in that list as tray["fill"]."""
from typing import Iterator, List, Optional, Tuple

from omacad.model.game_insert import plan as P

LEAST, LOW = 35.0, 15.0     # a tray narrower or lower than this is not worth printing
FRAME = 9.0                 # what is narrower than a tray but wider than this gets a frame, so that nothing slides
FRAME_LOW = 12.0
LEVEL, CARRIED = 0.3, 0.97  # what a tray stands on is this even, and is there under this much of it
MOST, TRIES = 12, 40        # trays in all, and places that are tried for each
NAME = "Extra"


def usual(n: int) -> dict:
    return {"name": NAME if n == 0 else f"{NAME} {n + 1}", "lid": False, "parts": 1}


def is_on(plan) -> bool:
    return plan.get("fill") is not None


def most_parts(plan, w: float) -> int:
    """How many compartments a tray this long has room for."""
    return max(1, int((w - P._around(plan) + plan["wall"]) / (P.FINGERS + plan["wall"]) + 1e-6))


def choose(plan, tray, name: str, lid: bool, parts: int) -> None:
    """What the user wants of one of these trays, for this one and for when it is made again."""
    choice = {"name": name.strip() or NAME, "lid": lid, "parts": parts}
    plan["fill"][tray["fill"]] = choice
    tray["name"], tray["lid"] = choice["name"], lid
    tray["cells"] = _cells(choice, parts)


def use(plan, tray, new) -> None:
    """It gets the contents of a `new` tray, and is one like the others from now on."""
    was = tray.pop("fill")
    del plan["fill"][was]
    for other in plan["trays"]:                                 # those after it move up in the list
        if other.get("fill", -1) > was:
            other["fill"] -= 1
    tray.update(cells=new["cells"], lid=tray["lid"] or new["lid"], name=new["name"])


def _cells(choice, parts: int) -> list:
    return [P.new_cell("loose", name=choice["name"], dl=0.0) for _ in range(parts)]


def clear(plan) -> None:
    """Takes these trays out again; the choices for them stay."""
    gone = {t["id"] for t in plan["trays"] if "fill" in t}
    if gone:
        plan["trays"] = [t for t in plan["trays"] if t["id"] not in gone]
        plan["places"] = [p for p in plan["places"] if p["tray"] not in gone]


def _rects(plan, placed, z: float, least: float) -> Iterator[Tuple[float, float, float, float]]:
    """Every free rectangle (x0, y0, x1, y1) as large as it can be, for something that stands at height z."""
    side, gap = plan["side"], plan["gap"]
    lx, ly = plan["box"][0] - side, plan["box"][1] - side
    high = [a for a in placed if a.top > z + 0.05 or z and a.top < z - LEVEL]       # nothing hangs out over what is lower
    left = sorted({side, *(round(a.x1 + gap, 3) for a in high)})
    right = sorted({lx, *(round(a.x0 - gap, 3) for a in high)})
    for x0 in left:
        for x1 in right:
            if x1 - x0 < least:
                continue
            y = side
            for lo, hi in sorted((a.y0 - gap, a.y1 + gap) for a in high if a.x0 < x1 + gap - 0.01 and a.x1 > x0 - gap + 0.01) + [(ly, ly)]:
                if lo - y >= least:
                    yield x0, y, x1, lo
                y = max(y, hi)


def _in_one_piece(plan, rect):
    """The rectangle, or as much of it as lies on the build plate: the rest is for the next tray."""
    x0, y0, x1, y1 = rect
    while not P.fits_bed(plan, x1 - x0, y1 - y0):
        if x1 - x0 >= y1 - y0:
            x1 = x0 + (x1 - x0 - plan["gap"]) / 2
        else:
            y1 = y0 + (y1 - y0 - plan["gap"]) / 2
    return x0, y0, x1, y1


def _carried(plan, placed, z: float, rect) -> bool:
    """True when a tray at height z has others right under all of it, but for the gaps between them."""
    x0, y0, x1, y1 = rect
    half = plan["gap"] / 2 + 0.01
    under = [(max(x0, a.x0 - half), max(y0, a.y0 - half), min(x1, a.x1 + half), min(y1, a.y1 + half)) for a in placed if abs(a.top - z) <= LEVEL]
    return sum(max(0.0, c - a) * max(0.0, d - b) for a, b, c, d in under) >= CARRIED * (x1 - x0) * (y1 - y0)


def _spots(plan, placed) -> List[tuple]:
    """[(volume, z, rectangle)] for one more tray, the largest first. The floor is filled before anything is put on top."""
    top = P.usable(plan)[2] - 0.5
    for heights in ((0.0,), sorted({round(a.top, 2) for a in placed if not a.tray["spacer"] or a.tray.get("pile")})):
        out = set()
        for z in heights:
            if top - z < LOW:
                continue
            rects = set(_rects(plan, placed, z, LEAST))
            if z:                                               # just as large as what it stands on: it goes down into that
                rects |= {(a.x0, a.y0, a.x1, a.y1) for a in placed if abs(a.top - z) < 0.02 and not a.tray["spacer"]
                          and min(a.x1 - a.x0, a.y1 - a.y0) >= LEAST and not any(b.top > z + 0.05 and a.overlaps(b) for b in placed)}
            for rect in rects:
                x0, y0, x1, y1 = rect = _in_one_piece(plan, rect)
                if min(x1 - x0, y1 - y0) >= LEAST and (not z or _carried(plan, placed, z, rect)):
                    out.add((round((x1 - x0) * (y1 - y0) * (top - z)), z, rect))
        if out:
            return sorted(out, key=lambda s: (-s[0], s[1:]))
    return []


def _errors(plan) -> int:
    return sum(c.level == "error" for c in P.checks(plan))


def _place(plan, tray, rect, level: int, h: float, turned: bool) -> dict:
    down = lambda v: int(v * 100 + 1e-6) / 100.0                # never rounded up into a neighbour
    x0, y0, x1, y1 = rect
    w, d = (y1 - y0, x1 - x0) if turned else (x1 - x0, y1 - y0)
    return {"tray": tray["id"], "copy": 0, "level": level, "x": round(x0, 3), "y": round(y0, 3), "w": down(w), "d": down(d), "h": down(h), "turned": turned}


def _put(plan, placed, choice: dict, n: int, wrong: int) -> Optional[dict]:
    """The plan with one more tray in the largest place where it stands well; None when there is none."""
    top = P.usable(plan)[2] - 0.5
    for _volume, z, rect in _spots(plan, placed)[:TRIES]:
        trial = {**plan, "trays": list(plan["trays"]), "places": list(plan["places"])}
        turned = rect[3] - rect[1] > rect[2] - rect[0]          # its compartments lie along its longer side
        parts = min(max(1, int(choice["parts"])), most_parts(plan, max(rect[2] - rect[0], rect[3] - rect[1])))
        tray = P.new_tray(trial, choice["name"], _cells(choice, parts), lid=bool(choice["lid"]))
        tray["fill"] = n
        under = [a.place["level"] for a in placed if a.x0 < rect[2] and a.x1 > rect[0] and a.y0 < rect[3] and a.y1 > rect[1] and a.top <= z + 0.05]
        place = _place(plan, tray, rect, max(under, default=-1) + 1, top - z, turned)
        trial["places"].append(place)
        me = P.settle(trial)[-1]                                # it may go down into the rim below it
        place["h"] = int((top - me.z) * 100 + 1e-6) / 100.0
        if place["h"] >= LOW and _errors(trial) <= wrong:
            return trial
    return None


def _drop_loose(plan) -> None:
    """Trays on top of others that would slide about are left out."""
    while True:
        placed = P.settle(plan)
        loose = [a for a in placed if "fill" in a.tray and a.place["level"] and not a.nested
                 and any(c.level == "warning" and a.index in c.places for c in P.checks(plan, placed))]
        if not loose:
            break
        gone = max(loose, key=lambda a: a.tray["fill"]).tray
        plan["trays"] = [t for t in plan["trays"] if t is not gone]
        plan["places"] = [p for p in plan["places"] if p["tray"] != gone["id"]]
        for t in plan["trays"]:
            if t.get("fill", -1) > gone["fill"]:
                t["fill"] -= 1


def fill(plan) -> None:
    """Puts them in the plan, around the trays that have a place in it, instead of the frames there."""
    clear(plan)
    choices = plan["fill"]
    carries = {i for a in P.settle(plan) for i in a.below}
    bare = {p["tray"] for i, p in enumerate(plan["places"]) if i not in carries}
    frames = {t["id"] for t in plan["trays"] if t["spacer"] and not t.get("pile") and t["id"] in bare}
    plan["trays"] = [t for t in plan["trays"] if t["id"] not in frames]
    plan["places"] = [p for p in plan["places"] if p["tray"] not in frames]
    wrong = _errors(plan)
    for n in range(MOST):
        choice = choices[n] if n < len(choices) else usual(n)
        got = _put(plan, P.settle(plan), choice, n, wrong)
        if got is None:
            break
        plan["trays"], plan["places"] = got["trays"], got["places"]
        if n == len(choices):
            choices.append(choice)
    _drop_loose(plan)
    while True:                                                 # narrow gaps on the floor
        rects = [_in_one_piece(plan, r) for r in _rects(plan, P.settle(plan), 0.0, FRAME)]
        high = min(FRAME_LOW, P.usable(plan)[2] - 0.5)
        if not rects or high < 4.0:
            break
        rect = max(rects, key=lambda r: ((r[2] - r[0]) * (r[3] - r[1]), r))
        tray = P.new_tray(plan, "Spacer", [], lid=False, spacer=True)
        tray["color"] = [0.55, 0.57, 0.60]
        plan["places"].append(_place(plan, tray, rect, 0, high, False))
