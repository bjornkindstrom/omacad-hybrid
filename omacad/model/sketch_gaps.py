"""Loose ends of almost-closed outlines in a sketch (sketch plan step 7).

A chain of two or more curves that does not close leaves an end that touches nothing: that is usually the gap that
keeps a profile from forming. A lone line is left alone, since drawing one is not a mistake.
"""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

from omacad.model.sketch_fillet_round import is_round, on_curve_tolerance, points_on

UV = Tuple[float, float]


def _point_segment_distance(p: UV, a: UV, b: UV) -> float:
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 <= 0.0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / length2))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def open_ends(sketch, tol: float = 1e-4) -> List[UV]:
    """The free ends of open chains: an end of a curve that meets no other curve, on a curve whose other end does."""
    curves: List[Tuple[UV, UV, Sequence[Tuple[UV, UV]]]] = []
    for ent in sketch.entities:
        if getattr(ent, "is_construction", False) or getattr(ent, "entity_type", "") == "point":
            continue
        try:
            segs = ent.to_lines()
        except Exception:
            continue
        if not segs:
            continue
        start, end = tuple(segs[0][0]), tuple(segs[-1][1])
        curves.append((start, end, segs))
    if len(curves) < 2:
        return []

    # Query only nearby segments; long curves do not require a cell-size heuristic.
    from shapely.geometry import LineString, box
    from shapely.strtree import STRtree
    segments = [(i, a, b) for i, (_, _, segs) in enumerate(curves) for a, b in segs]
    tree = STRtree([LineString([a, b]) for _, a, b in segments])

    # an end on the true circle or ellipse lies just off its drawn chords, but the outline closes there
    rounds = [e for e in sketch.entities if not getattr(e, "is_construction", False) and is_round(e)]

    def touches(p: UV, own: int) -> bool:
        if any(points_on(e, [p], on_curve_tolerance(e)) for e in rounds):
            return True
        for index in tree.query(box(p[0] - tol, p[1] - tol, p[0] + tol, p[1] + tol)):
            j, a, b = segments[int(index)]
            if j != own and _point_segment_distance(p, a, b) <= tol:
                return True
        return False

    out: List[UV] = []
    for i, (start, end, _segs) in enumerate(curves):
        if math.dist(start, end) <= tol:
            continue  # closed curves join other ends but have no loose ends of their own
        free_start, free_end = not touches(start, i), not touches(end, i)
        if free_start != free_end:                     # joined at one end only: the other is a gap
            out.append(start if free_start else end)
    return out
