"""What a loose heap looks like in the preview: mixed tokens and cubes tumbled on top of each other. Only the ones that are seen
are drawn, on a plain core, and never more than MANY: a large heap gets larger tokens instead."""
import math
import random
from functools import lru_cache
from typing import List, Tuple

import manifold3d as m3d

MANY = 120
SIZE = 11.0                 # mm, a usual token
COLORS = ((0.80, 0.30, 0.27), (0.93, 0.76, 0.30), (0.36, 0.63, 0.40), (0.33, 0.52, 0.78), (0.80, 0.62, 0.42))
CORE = (0.42, 0.33, 0.26)   # in the shade between them


def _token(kind: int, size: float, thick: float, high: float) -> m3d.Manifold:
    """A disc, a hexagon, a square tile or a cube around 0, 0, 0."""
    if kind == 3:
        return m3d.Manifold.cube([min(size * 0.55, 3 * thick, high * 0.6)] * 3, True)
    if kind == 2:
        return m3d.Manifold.cube([size * 0.8, size * 0.8, thick], True)
    return m3d.Manifold.cylinder(thick, size / 2, size / 2, 14 if kind == 0 else 6, True)


@lru_cache(maxsize=64)
def heap(w: float, d: float, high: float) -> List[Tuple[m3d.Manifold, tuple]]:
    """[(tokens of one colour, the colour)] in the middle of w x d, from z = 0 to no higher than `high`."""
    dice = random.Random(5)                                 # the same heap every time
    size = min(SIZE, w * 0.6, d * 0.6)
    size = max(size, math.sqrt(2 * w * d / MANY) / 0.72)    # two layers, 0.72 of a token apart
    nx, ny = (max(1, math.floor(v / (0.72 * size))) for v in (w, d))
    thick = min(0.17 * size, high / 2)
    fall = min(high * 0.3, size * 0.5)                      # lower along the walls than in the middle
    tilt = math.degrees(math.asin(min(0.2, high * 0.2 / size)))
    colored = {}
    for layer in (1, 0):
        for i in range(nx):
            for j in range(ny):
                x, y = (((k + 0.5 + dice.uniform(-0.2, 0.2)) / n - 0.5) * 2 for k, n in ((i, nx), (j, ny)))
                step = (i + 2 * j) % 3 + 3 * layer              # neighbours lie on each other, not through each other
                top = high - fall * max(x * x, y * y) - (step + dice.uniform(0.0, 0.3)) * thick
                one = _token(dice.choice((0, 0, 1, 2, 3)), size * dice.uniform(0.85, 1.0), thick, high)
                one = one.rotate([dice.uniform(-tilt, tilt), dice.uniform(-tilt, tilt), 0]).rotate([0, 0, dice.uniform(0, 360)])
                x0, y0, z0, x1, y1, z1 = one.bounding_box()
                inside = lambda at, lo, hi, room: max(-room / 2 - lo, min(room / 2 - hi, at))
                at = (inside(x * w / 2, x0, x1, w), inside(y * d / 2, y0, y1, d), max(-z0, min(high, top) - z1))
                colored.setdefault(dice.choice(COLORS), []).append(one.translate(at))
    low, up = max(0.1, high - fall - 4 * thick), max(0.2, high - 4 * thick)
    core = m3d.Manifold.hull_points([(sx * w / 2 * k, sy * d / 2 * k, z) for sx in (-1, 1) for sy in (-1, 1)
                                     for k, z in ((1.0, 0.0), (1.0, low), (0.5, up))])
    return [(core, CORE), *((m3d.Manifold.compose(some), color) for color, some in colored.items())]
