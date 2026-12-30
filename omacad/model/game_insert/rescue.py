"""What to do when a game and its insert do not fit in the box together: only ways that were tried and do fit."""
import copy
from typing import List, NamedTuple

from omacad.model.game_insert import design, pack, solids, tokens
from omacad.model.game_insert import plan as P


class Way(NamedTuple):
    text: str
    plan: dict              # arranged, ready to use
    grams: float


def _in_trays(plan) -> list:
    return [t for t in plan["trays"] if t["cells"] and not t["spacer"] and not t.get("bag")]


def _redraw(plan) -> bool:
    own = [t for t in _in_trays(plan) if t.get("layout") and t["layout"] != t.get("made") or t.get("least")]
    for t in own:
        design.reset(t)
    return bool(own)


def _whole_height(plan) -> bool:
    return P.share(plan) > 1 and bool(plan.pop("share"))


def _no_lids(plan) -> bool:
    lids = [t for t in _in_trays(plan) if t["lid"]]
    for t in lids:
        t["lid"] = False
    return bool(lids)


def _walls(wall, floor):
    def change(plan) -> bool:
        thick = plan["wall"] > wall
        plan["wall"], plan["floor"] = min(plan["wall"], wall), min(plan["floor"], floor)
        return thick
    return change


def _lay_flat(plan) -> bool:
    return any([pack._flat(t) for t in _in_trays(plan)])


def _split(plan) -> bool:
    """Decks in as many piles as the height asks for."""
    return any([pack._more_piles(t) for t in _in_trays(plan)])


def shared(plan) -> bool:
    """What was counted for each player is counted for all, in one tray."""
    own = [t for t in _in_trays(plan) if t["per_player"]] if plan["players"] > 1 else []
    for t in own:
        t["per_player"] = False
        for cell in t["cells"]:
            design._scale(cell, plan["players"])
    return bool(own)


def _bag(*ids):
    def change(plan) -> bool:
        found = [t for t in _in_trays(plan) if t["id"] in ids]
        for t in found:
            t["bag"] = True
        return bool(found) and bool(_in_trays(plan))
    return change


def _loose_bag(name):
    """Small parts out of a tray they share with cards."""
    def change(plan) -> bool:
        for t in _in_trays(plan):
            for i, c in enumerate(t["cells"]):
                if c["name"] == name and len(t["cells"]) > 1:
                    new, _ = design.dock(plan, t, design.key_of(t, i), None)
                    new["bag"] = True
                    return True
        return False
    return change


def ways(plan, most: int = 6) -> List[Way]:
    """Changes that make everything fit, the smallest loss first."""
    small = [t for t in _in_trays(plan) if all(c["kind"] != "cards" for c in t["cells"])]
    flat = "no lids (then store the box lying flat)"
    tries = [("Trays that fill the whole height of the box", (_whole_height,)),
             ("Let Omacad draw the trays again, as small as they can be", (_redraw,)),
             *((f"Walls of {size[0]} mm: the trays bend more", (_walls(*size),)) for size in reversed(P.BEFORE.values())),
             ("Cards laid flat instead of on edge", (_lay_flat,)),
             ("More piles for the cards and tokens", (_split,)),
             ("Cards laid flat, in more piles", (_lay_flat, _split)),
             ("A tray for each kind of token", (tokens.apart,)),
             ("Shared trays instead of one for each player", (shared,))]
    mixed = [c["name"] for t in _in_trays(plan) if t not in small for c in t["cells"] if c["kind"] != "cards"]
    if plan.get("single"):                                  # there is no box to put bags in
        tries = [t for t in tries if not {_whole_height, tokens.apart, shared} & set(t[1])] + [("No lid", (_no_lids,)), ("Cards laid flat, and no lid", (_lay_flat, _no_lids))]
        small, mixed, flat = [], [], ""
    tries += [(f"Keep {t['name']} in a flat bag on top of the trays", (_bag(t["id"]),)) for t in small]
    tries += [(f"Keep {name} in a flat bag on top of the trays", (_loose_bag(name),)) for name in mixed]
    tries += [] if not flat else [(flat.capitalize(), (_no_lids,)), (f"Cards laid flat, and {flat}", (_lay_flat, _no_lids)), (f"Shared trays and {flat}", (shared, _no_lids))]
    if len(small) > 1:
        every = _bag(*(t["id"] for t in small))
        tries += [("All small parts in flat bags on top of the trays", (every,)), (f"Small parts in bags, and {flat}", (every, _no_lids)),
                  (f"Small parts in bags, shared trays and {flat}", (every, shared, _no_lids))]
    out = []
    for text, changes in tries:
        trial = copy.deepcopy(plan)
        if not all([change(trial) for change in changes]):
            continue
        tokens.lay_out(trial)
        if pack.arrange(trial, 2500):
            continue
        if any(c.level == "error" for c in P.checks(trial)):
            continue
        out.append(Way(text, trial, solids.grams(solids.build(trial))))
        if len(out) >= most:
            break
    return out


def bulk(plan) -> float:
    """How much of the room under the boards the bare contents take, without any trays: 1.0 fills it."""
    total = 0.0
    for tray in plan["trays"]:
        for cell in map(P.bare, P.contents(tray)):
            a, b, t = P.content_size(cell)
            one = a * b * t * cell["count"] if cell["kind"] in ("cards", "stack") else P.heap_volume(cell) / P.AIR
            total += one * (plan["players"] if tray["per_player"] else 1)
    lx, ly, _ = P.usable(plan)
    return total / max(1.0, lx * ly * (plan["box"][2] - plan["top"]))


def no_way(plan) -> str:
    """Said when nothing helps."""
    if plan.get("single"):
        return "No tray of that height holds this and fits on the printer. Make it higher, or make two trays."
    full = bulk(plan)
    room = P.usable(plan)[2]
    for tray in _in_trays(plan):
        for cell in tray["cells"]:
            low = P.content_size(cell)[2] if cell["kind"] == "pieces" else 0.0
            if low + P.HEAD + plan["floor"] + P.sink() > room:
                return (f"{cell['name']} are {low:.0f} mm high lying down, and there is only {room:.0f} mm under the boards. Let them "
                        "lie beside the boards, or keep them outside the box.")
    if full >= 0.85:
        return (f"The contents alone fill {full * 100:.0f} % of the room under the boards, so no insert can hold them all. "
                "Take out sleeves or an expansion, or give those a box of their own.")
    return (f"The contents fill {full * 100:.0f} % of the room, but their shapes do not go together in trays. Thinner sleeves, "
            "fewer boards on top or one deck kept outside would help.")
