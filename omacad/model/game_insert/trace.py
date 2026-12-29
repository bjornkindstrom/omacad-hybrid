"""The outline of a token: found in a photo of it, straightened, and kept with its width as 1."""
import math
from typing import List, Optional, Sequence, Tuple

import numpy as np
from shapely import affinity
from shapely.geometry import MultiPoint, Point, Polygon, box
from shapely.ops import unary_union

Points = List[Tuple[float, float]]


def _apart(rgb: np.ndarray) -> np.ndarray:
    """How much each pixel differs from the surface around the token. The surface may be lit unevenly: a slope in each colour
    is fitted to the picture's edge. Colour counts for more than light, which also a shadow changes."""
    high, wide = rgb.shape[:2]
    y, x = np.mgrid[0:high, 0:wide]
    rim = max(2, min(high, wide) // 25)
    edge = (x < rim) | (y < rim) | (x >= wide - rim) | (y >= high - rim)
    terms = np.stack([np.ones_like(x), x / wide, y / high], axis=-1).astype(float)
    pixels = rgb.astype(float)
    keep = np.linalg.norm(pixels[edge] - np.median(pixels[edge], axis=0), axis=1)
    keep = keep <= np.percentile(keep, 80) + 1e-9               # something else may reach in over the edge
    slope, *_ = np.linalg.lstsq(terms[edge][keep], pixels[edge][keep], rcond=None)
    off = pixels - terms @ slope
    light = off.mean(axis=2, keepdims=True)
    apart = np.sqrt(((off - light) ** 2).sum(axis=2) * 2.0 + light[..., 0] ** 2)
    padded = np.pad(apart, 1, mode="edge")                      # 3 x 3 mean: less noise
    return sum(padded[i:i + high, j:j + wide] for i in range(3) for j in range(3)) / 9.0


def _between(values: np.ndarray) -> float:
    """Otsu's limit: where surface and token are parted best."""
    counts, edges = np.histogram(values, 256)
    middle = (edges[:-1] + edges[1:]) / 2
    below = np.cumsum(counts)
    above = below[-1] - below
    total = np.cumsum(counts * middle)
    with np.errstate(divide="ignore", invalid="ignore"):
        spread = below * above * (total / below - (total[-1] - total) / above) ** 2
    return float(middle[int(np.argmax(np.nan_to_num(spread)))])


def trace(rgb: np.ndarray, more: float = 0.0, smooth: float = 0.3) -> Optional[Points]:
    """The token's outline in pixels, y downwards. `more` from -1 to 1 takes less or more of the picture, `smooth` from 0 to 1
    leaves out small bumps. None: nothing stands out."""
    high, wide = rgb.shape[:2]
    apart = _apart(rgb)
    if apart.max() < 12.0:
        return None
    inside = apart > _between(apart) * 2.0 ** (-1.5 * more)
    change = np.diff(np.pad(inside, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    rows, start = np.nonzero(change == 1)
    end = np.nonzero(change == -1)[1]
    blocks = [box(a, r, b, r + 1) for r, a, b in zip(rows.tolist(), start.tolist(), end.tolist()) if b - a > 1]
    found = unary_union(blocks)
    parts = [Polygon(p.exterior) for p in getattr(found, "geoms", [found]) if not p.is_empty]
    if not parts:
        return None
    centre, frame = Point(wide / 2, high / 2), box(1, 1, wide - 1, high - 1)

    def rank(p):                                                # the token lies about in the middle, all of it in the picture
        return p.area * (2.0 if p.contains(centre) else 1.0) * (1.0 if frame.contains(p) else 0.2)
    best = max(parts, key=rank)
    if best.area < 0.002 * wide * high:
        return None
    size = math.sqrt(best.area)
    r = size * (0.008 + 0.05 * smooth)
    even = best.buffer(r).buffer(-2 * r).buffer(r)              # fills small dents, then takes off small bumps
    return clean(list(even.simplify(size * (0.004 + 0.012 * smooth)).exterior.coords)) if even.geom_type == "Polygon" else clean(
        list(best.simplify(size * 0.01).exterior.coords))


def clean(points: Sequence) -> Optional[Points]:
    """The points around one whole area without crossings, counter clockwise when y is up. None: there is no area."""
    if len(points) < 3:
        return None
    shape = Polygon(points).buffer(0)
    parts = [p for p in getattr(shape, "geoms", [shape]) if p.area > 1e-6]
    if not parts:
        return None
    ring = Polygon(max(parts, key=lambda p: p.area).exterior)
    ring = ring if ring.exterior.is_ccw else Polygon(list(ring.exterior.coords)[::-1])
    return [(float(x), float(y)) for x, y in list(ring.exterior.coords)[:-1]]


def _mirrored(shape: Polygon, angle: float) -> float:
    """How much of the shape, turned by `angle`, is the same left and right: 1 for all of it."""
    turned = affinity.rotate(shape, angle, origin="centroid")
    return turned.intersection(affinity.scale(turned, -1.0, 1.0, origin=turned.centroid)).area / shape.area


def lean(points: Sequence) -> float:
    """How many degrees to turn the outline so that it stands straight, at most 45: a shape that is the same on both sides stands
    or lies along its middle line, any other in the smallest box around it."""
    shape = Polygon(points)
    found = [(_mirrored(shape, a), a) for a in range(-88, 91, 4)]
    best = max(found)[0]
    if best > 0.88:
        ways = []
        for value, a in found:
            if value > best - 0.05:                             # a circle or a square has several: the nearest will do
                fine = max((_mirrored(shape, a + b / 2), -abs(b), a + b / 2) for b in range(-6, 7))
                ways.append((round(fine[0], 2), -abs((fine[2] + 45.0) % 90.0 - 45.0), (fine[2] + 45.0) % 90.0 - 45.0))
        top = max(ways)[0]
        if top > 0.93:
            return max((way for way in ways if way[0] >= top - 0.01), key=lambda way: way[1])[2]
    ring = np.asarray(MultiPoint(points).minimum_rotated_rectangle.exterior.coords)
    along = ring[1] - ring[0]
    angle = math.degrees(math.atan2(along[1], along[0])) % 90.0
    return -(angle if angle <= 45.0 else angle - 90.0)


def outline(points: Sequence, turn: float = 0.0, down: bool = True) -> Optional[Points]:
    """The outline turned by `turn` degrees, y up, with its middle at 0, 0 and its width 1: as a cell keeps it. `down`: y of
    `points` is downwards, as in a picture."""
    got = clean([(x, -y if down else y) for x, y in points])
    if got is None:
        return None
    shape = affinity.rotate(Polygon(got), turn, origin=(0, 0))
    x0, y0, x1, y1 = shape.bounds
    if min(x1 - x0, y1 - y0) < 1e-6:
        return None
    k = 1.0 / (x1 - x0)
    return [(round((x - (x0 + x1) / 2) * k, 5), round((y - (y0 + y1) / 2) * k, 5)) for x, y in list(shape.exterior.coords)[:-1]]
