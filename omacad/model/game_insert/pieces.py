"""Trays and lids too large for the build plate, cut in pieces that go together again with a dovetail and glue.

The cut goes straight down with a flat tongue beside it, so every piece still prints as it stands."""
import math
from functools import lru_cache
from typing import List, Optional, Tuple

import manifold3d as m3d

from omacad.model.game_insert import plan as P

DEEP = 8.0                  # how far the tongue reaches into the other piece
FLARE = 2.2                 # how much wider it gets on each side
PLAY = 0.12                 # around the tongue
WIDEST = 40.0


def _tongue(at, y, wide, grow) -> m3d.CrossSection:
    """The tongue from the cut x = at towards larger x."""
    half = wide / 2
    shape = m3d.CrossSection([[(at - 0.01, y - half), (at + DEEP, y - half - FLARE), (at + DEEP, y + half + FLARE), (at - 0.01, y + half)]])
    return shape.offset(grow, m3d.JoinType.Miter, 3.0) if grow else shape


def _cut(solid, at, y, wide) -> Optional[Tuple[m3d.Manifold, m3d.Manifold]]:
    """The two sides of the cut, None when something would come loose. Without `wide` the cut is plain."""
    left, right = solid.split_by_plane((-1.0, 0.0, 0.0), -at)
    if wide:
        prism = lambda grow: _tongue(at, y, wide, grow).extrude(2000).translate([0, 0, -1000])
        left, right = left + (solid ^ prism(0.0)), right - prism(PLAY)
    whole = lambda m: sum(p.volume() > 0.01 for p in m.decompose()) == 1
    return (left, right) if whole(left) and whole(right) else None


def _halves(solid, room) -> Tuple[m3d.Manifold, m3d.Manifold]:
    """A cut across x near the middle, where the floor is whole all around the tongue. `room`: the longest a piece may be."""
    x0, y0, z0, x1, y1, _ = solid.bounding_box()
    long, deep = x1 - x0, y1 - y0
    many = max(2, math.ceil(long / max(1.0, room - DEEP)))
    middle, floor = x0 + long / many, solid.slice(z0 + 0.45)
    low, high = max(x0 + 12.0, x1 - (many - 1) * (room - DEEP)), min(x1 - DEEP - 12.0, x0 + room - DEEP)
    spots = [x for i in range(41) for x in {middle + i * 2.0, middle - i * 2.0} if low - 1e-6 <= x <= high + 1e-6] or [middle]
    wide = min(WIDEST, deep / 3)
    found = []
    for n, at in enumerate(spots):
        for m, share in enumerate((0.5, 0.35, 0.65, 0.2, 0.8)):
            for size in (wide, wide / 2):
                y = y0 + deep * share
                if size < 8.0 or not y0 + size / 2 + FLARE + 3 < y < y1 - size / 2 - FLARE - 3:
                    continue
                shape = _tongue(at, y, size, 1.5)
                missing = 1.0 - (shape ^ floor).area() / shape.area()
                found.append((round(missing, 2), n + 3 * m + (0 if size == wide else 6), at, y, size))
    for missing, _, at, y, size in sorted(found)[:12]:
        got = _cut(solid, at, y, size) if missing < 0.15 else None
        if got:
            return got
    return next((got for at in spots if (got := _cut(solid, at, 0.0, 0.0))), None) or solid.split_by_plane((-1.0, 0.0, 0.0), -middle)


@lru_cache(maxsize=64)
def split(solid: m3d.Manifold, bed: Tuple[float, float, float]) -> List[m3d.Manifold]:
    """The solid in pieces that all lie on the build plate, each still in its place. One piece when it fits."""
    x0, y0, _, x1, y1, _ = solid.bounding_box()
    w, d = x1 - x0, y1 - y0
    plan = {"bed": bed}
    if P.fits_bed(plan, w, d) or min(w, d) < 1.0:
        return [solid]
    long, short = sorted((v - P.BED_EDGE for v in bed[:2]), reverse=True)
    if min(long, short) < 4 * DEEP:                         # no printer is that small: not worth endless pieces
        return [solid]
    across_y = d > w
    room = long if min(w, d) <= short else short
    if across_y:
        solid = solid.rotate([0, 0, -90])
    halves = _halves(solid, room)
    if across_y:
        halves = tuple(h.rotate([0, 0, 90]) for h in halves)
    return [piece for half in halves for piece in split(half, bed)]
