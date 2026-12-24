"""
Omacad - how a sketch can still move: the directions its loose points can go (shown as arrows), and letting go of the
relations that hold a figure the user wants somewhere else (Inventor's Relax Mode, but only when asked).
"""
import math
import random
from typing import List, Tuple

from omacad.model.sketch_entities import SketchCircle, point_names, point_of
from omacad.model.sketch_relations import GROUND

NUDGE = 0.01              # mm: how far points are pushed to feel which way they give
SHAKES = 8
ENOUGH = 4
STILL = 0.02              # share of a push below which a point counts as held
MAX_POINTS = 60           # beyond this the arrows would be a hedgehog


def _names(ent):
    return ("center",) if isinstance(ent, SketchCircle) else point_names(ent)


def _without_doubles(sketch) -> None:
    """Turns dimensions that say what other relations already say (two equal circles, both with a diameter) into
    reference ones: with them a shaken sketch does not settle."""
    from omacad.model.sketch_solver import sketch_freedom
    sketch_freedom(sketch)
    dof = sketch.dof
    for d in sketch.dimensions:
        if d.is_reference:
            continue
        d.is_reference = True
        sketch_freedom(sketch)
        if sketch.dof != dof:
            d.is_reference = False


def free_directions(sketch) -> List[Tuple[Tuple[float, float], list]]:
    """[(point, directions)] for the points that can move: two directions when it can go anywhere, one unit vector
    when it can only slide along it. The sketch is left as it was."""
    from omacad.model.sketch_solver import sketch_freedom, solve_sketch
    if not sketch.entities:
        return []
    start = sketch.to_dict()
    sketch_freedom(sketch)
    free = set(sketch.free_ids or ())
    spots, seen = [], set()
    for ent in sketch.entities:
        if ent.entity_id not in free:
            continue
        for name in _names(ent):
            p = point_of(ent, name)
            key = p and (round(p[0], 3), round(p[1], 3))
            if p and key not in seen:                    # ends that meet move together: one arrow
                seen.add(key)
                spots.append((ent.entity_id, name, p))
    spots = spots[:MAX_POINTS]
    moved = [[] for _ in spots]
    rng = random.Random(1)               # the same arrows every time
    out = []
    try:
        # Everything loose is shaken at once and settles where the relations allow: pushing a single point is lost
        # when the solver treats it as the same point as its neighbour.
        _without_doubles(sketch)
        calm = sketch.to_dict()
        for _ in range(SHAKES):
            for ent in sketch.entities:
                if ent.entity_id in free:
                    for name in _names(ent):
                        p = point_of(ent, name)
                        if p:
                            setattr(ent, name, (p[0] + rng.uniform(-NUDGE, NUDGE), p[1] + rng.uniform(-NUDGE, NUDGE)))
            if solve_sketch(sketch).ok:
                for (eid, name, p), moves in zip(spots, moved):
                    q = point_of(sketch.get_entity(eid), name)
                    if q:
                        moves.append(((q[0] - p[0]) / NUDGE, (q[1] - p[1]) / NUDGE))
            sketch.restore_from_dict(calm)
        for (_eid, _name, p), moves in zip(spots, moved):
            if len(moves) < ENOUGH:      # too few settled to tell a direction from chance
                continue
            u = max(moves, key=lambda m: math.hypot(*m), default=(0.0, 0.0))
            size = math.hypot(*u)
            if size < STILL:
                continue
            u = (u[0] / size, u[1] / size)
            across = max(abs(a * u[1] - b * u[0]) for a, b in moves)      # square to the way it slides
            out.append((p, [(1.0, 0.0), (0.0, 1.0)] if across > STILL else [u]))
    finally:
        sketch.restore_from_dict(start)
        sketch_freedom(sketch)
        sketch.solve_profiles()
    return out


def let_go(sketch, ids) -> int:
    """Solves with the elements `ids` where they are now, dropping only the relations between them and the rest that
    stand in the way; dimensions in the way become reference dimensions. How many, or -1 when it still does not solve."""
    from omacad.model.sketch_solver import solve_sketch
    ids = set(ids)

    def ties(refs) -> bool:
        return bool(ids & set(refs)) and not set(refs) <= ids

    links = [c for c in sketch.constraints if ties(c.refs) or (c.ctype in GROUND + ("CENTERED", "FIX") and ids & set(c.refs))]
    dims = [d for d in sketch.dimensions if not d.is_reference and ties([d.target_entity_id, *d.refs])]
    link_ids, dim_ids = [c.cid for c in links], [d.dim_id for d in dims]
    kept = {c.cid: c for c in links}
    sketch.constraints = [c for c in sketch.constraints if c.cid not in kept]
    for d in dims:
        d.is_reference = True
    if not solve_sketch(sketch, fixed_ids=ids).ok:
        return -1
    lost = 0
    for cid in link_ids:                     # back again, one at a time: only what is truly in the way goes
        before = sketch.to_dict()
        sketch.constraints.append(kept[cid])
        if not solve_sketch(sketch, fixed_ids=ids).ok:
            sketch.restore_from_dict(before)
            lost += 1
    for dim_id in dim_ids:
        before = sketch.to_dict()
        dim = next(d for d in sketch.dimensions if d.dim_id == dim_id)
        dim.is_reference, dim.value = False, next(d.value for d in dims if d.dim_id == dim_id)
        if not solve_sketch(sketch, fixed_ids=ids).ok:
            sketch.restore_from_dict(before)
            lost += 1
    return lost
