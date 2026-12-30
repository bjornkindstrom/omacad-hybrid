"""The outline of a token: found in a photo of it, straightened, and kept with its width as 1."""
import math
from typing import List, Optional, Sequence, Tuple

import numpy as np
from shapely import affinity
from shapely.geometry import MultiPoint, Point, Polygon, box
from shapely.ops import unary_union

from omacad.model.game_insert import curves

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
    """The points of `find`."""
    got = find(rgb, more, smooth)
    return got and got[0]


def find(rgb: np.ndarray, more: float = 0.0, smooth: float = 0.3) -> Optional[Tuple[Points, List[Optional[bool]]]]:
    """The token's outline in pixels, y downwards. `more` from -1 to 1 takes less or more of the picture, `smooth` from 0 to 1
    leaves out small bumps. With it which points are corners, as `curves.bend` takes them. None: nothing stands out."""
    high, wide = rgb.shape[:2]
    apart = _apart(rgb)
    if apart.max() < 12.0:
        return None
    limit = _between(apart) * 2.0 ** (-1.5 * more)
    inside = apart > limit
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
    shape = even if even.geom_type == "Polygon" else best
    edge = _finer(apart, limit, shape, max(1.5, 0.5 * r))
    if edge is None:
        return clean(list(shape.exterior.coords)), [None] * len(clean(list(shape.exterior.coords)))
    return _fitted(edge, size, max(0.5, size * (0.003 + 0.010 * smooth)))


def _finer(apart: np.ndarray, limit: float, shape: Polygon, reach: float) -> Optional[np.ndarray]:
    """Points about a pixel apart along the token's edge, put between the pixels where the picture passes `limit`."""
    ring = shape.exterior if shape.exterior.is_ccw else Polygon(list(shape.exterior.coords)[::-1]).exterior
    n = int(ring.length)
    if n < 24:
        return None
    q = np.array([ring.interpolate(i / n, normalized=True).coords[0] for i in range(n)])
    along = np.roll(q, -2, axis=0) - np.roll(q, 2, axis=0)
    out = np.column_stack([along[:, 1], -along[:, 0]]) / np.maximum(np.linalg.norm(along, axis=1), 1e-9)[:, None]
    steps = np.arange(-reach, reach + 0.01, 0.25)
    high, wide = apart.shape
    x = np.clip(q[:, :1] + out[:, :1] * steps - 0.5, 0, wide - 1.001)
    y = np.clip(q[:, 1:] + out[:, 1:] * steps - 0.5, 0, high - 1.001)
    i, j = x.astype(int), y.astype(int)
    u, v = x - i, y - j
    seen = (apart[j, i] * (1 - u) + apart[j, i + 1] * u) * (1 - v) + (apart[j + 1, i] * (1 - u) + apart[j + 1, i + 1] * u) * v - limit
    falls = (seen[:, :-1] > 0) & (seen[:, 1:] <= 0)             # from the token out to the surface
    at = steps[:-1] + 0.25 * seen[:, :-1] / np.where(falls, seen[:, :-1] - seen[:, 1:], 1.0)
    at = np.where(falls, at, np.inf)
    best = at[np.arange(n), np.argmin(np.abs(at), axis=1)]
    q = q + out * np.where(np.isfinite(best), best, 0.0)[:, None]
    return _calm(q, 1.5)


def _calm(q: np.ndarray, wide: float) -> np.ndarray:
    """The ring without its noise: each point the mean of those around it."""
    reach = int(3 * wide)
    weight = np.exp(-0.5 * (np.arange(-reach, reach + 1) / wide) ** 2)
    return sum(w * np.roll(q, k, axis=0) for w, k in zip(weight / weight.sum(), range(-reach, reach + 1)))


def _fitted(edge: np.ndarray, size: float, most: float) -> Tuple[Points, List[Optional[bool]]]:
    """As few points as possible whose curves stay within `most` of the edge, and which of them are corners."""
    n, w = len(edge), max(4, int(0.045 * size))

    def turns(w):
        before, after = edge - np.roll(edge, w, axis=0), np.roll(edge, -w, axis=0) - edge
        return np.abs(np.degrees(np.arctan2(before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0], (before * after).sum(axis=1))))
    turn = turns(w)
    turn = np.where((turn > 55.0) | (turns(2 * w) < 1.45 * turn), turn, 0.0)    # a curve turns twice as much over twice the way
    knots = {}
    for i in np.argsort(-turn):
        if turn[i] < 30.0:
            break
        if all(min((i - k) % n, (k - i) % n) > w for k in knots):
            knots[int(i)] = _tip(edge, int(i), w)
    corner = set(knots)
    step = max(3, int(0.04 * size))
    marks = sorted(corner) or [0]
    for a, b in zip(marks, marks[1:] + [marks[0] + n]):
        parts = max(1, round((b - a) / step)) if corner else max(8, round((b - a) / step))
        for k in range(1 if corner else 0, parts):
            i = (a + (b - a) * k // parts) % n
            knots.setdefault(i, tuple(edge[i].tolist()))
    order = sorted(knots)

    def miss(order, i):
        """How far the curve gets from the edge without knot number i."""
        m = len(order)
        if m <= max(4, len(corner)) or order[i] in corner:
            return math.inf
        with_it = off([order[(i + s) % m] for s in range(-4, 5)] if m > 9 else order, m > 9)
        # where the points could not follow the edge anyway, one less is no worse
        return off([order[(i + s) % m] for s in range(-4, 5) if s] if m > 9 else order[:i] + order[i + 1:], m > 9) - max(0.0, with_it - most)

    def off(near, part):
        worst = 0.0
        for a, (piece, k) in enumerate(zip(curves.bend([knots[k] for k in near], [k in corner for k in near], size), near)):
            if part and not 1 <= a <= len(near) - 3:            # further away nothing changes
                continue
            to = near[(a + 1) % len(near)]
            mine = edge[[(k + t) % n for t in range(0, (to - k) % n + 1)]]
            if k in corner:                                     # the edge is rounded there, the corner is not
                mine = mine[w // 2:]
            if to in corner:
                mine = mine[:len(mine) - w // 2]
            if len(mine):
                worst = max(worst, _between_lines(mine, np.array(piece + [knots[to]])))
        return worst
    cost = [miss(order, i) for i in range(len(order))]
    while order and min(cost) <= most:
        i = int(np.argmin(cost))
        del order[i], cost[i]
        for s in range(-5, 5):
            cost[(i + s) % len(order)] = miss(order, (i + s) % len(order))
    return [knots[k] for k in order], [k in corner for k in order]


def _between_lines(q: np.ndarray, way: np.ndarray) -> float:
    """The largest distance from any of the points to the way through `way`."""
    a, d = way[:-1], np.diff(way, axis=0)
    t = np.clip(((q[:, None] - a) * d).sum(axis=2) / np.maximum((d * d).sum(axis=1), 1e-12), 0, 1)
    return float(np.linalg.norm(q[:, None] - a - t[..., None] * d, axis=2).min(axis=1).max())


def _tip(edge: np.ndarray, i: int, w: int) -> Tuple[float, float]:
    """The corner at point i: where the sides before and after it would meet. The picture itself rounds it a little."""
    n, sides = len(edge), []
    for way in (-1, 1):
        part = edge[[(i + way * k) % n for k in range(w // 2, 2 * w)]]
        mean = part.mean(axis=0)
        sides.append((mean, np.linalg.svd(part - mean, full_matrices=False)[2][0]))
    (a, u), (b, v) = sides
    across = u[0] * v[1] - u[1] * v[0]
    if abs(across) > 0.3:
        tip = a + u * (((b - a)[0] * v[1] - (b - a)[1] * v[0]) / across)
        if np.linalg.norm(tip - edge[i]) < 0.6 * w:
            return tuple(tip.tolist())
    return tuple(edge[i].tolist())


def kinds_of(points: Sequence, old: Sequence, corners: Sequence) -> List[Optional[bool]]:
    """The corners of an outline whose points have been moved a little, or taken away."""
    return [corners[min(range(len(old)), key=lambda i: math.dist(old[i], p))] for p in points]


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
    return placed(points, points, turn, down)


def placed(points: Sequence, others: Sequence, turn: float = 0.0, down: bool = True) -> Optional[Points]:
    """`others` moved, turned and scaled as `outline` does it with `points`."""
    got = clean([(x, -y if down else y) for x, y in points])
    if got is None:
        return None
    shape = affinity.rotate(Polygon(got), turn, origin=(0, 0))
    x0, y0, x1, y1 = shape.bounds
    if min(x1 - x0, y1 - y0) < 1e-6:
        return None
    k = 1.0 / (x1 - x0)
    if others is points:
        others = list(shape.exterior.coords)[:-1]
    else:
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        others = [(x * c - y * s, x * s + y * c) for x, y in ((x, -y if down else y) for x, y in others)]
    return [(round((x - (x0 + x1) / 2) * k, 5), round((y - (y0 + y1) / 2) * k, 5)) for x, y in others]


# ---- a photo that is not taken straight from above ------------------------------------------------------------------------
LINE, NEARLY = 0.12, 8.0            # a line is this part of the token's size, and at most this many degrees from upright or level
MOSTLY = 0.35                       # part of the way around that must be such lines, or the shape is only turned


def _to(matrix: np.ndarray, points) -> np.ndarray:
    q = np.asarray(points, float)
    q = np.column_stack([q, np.ones(len(q))]) @ matrix.T
    return q[:, :2] / q[:, 2:]


def _lines(q: np.ndarray, most: float) -> List[Tuple[int, int, int]]:
    """The lines that are nearly level (1) or upright (0), as (first point, second point, the coordinate they should share)."""
    size, found = max(np.ptp(q, axis=0)), []
    for i in range(len(q)):
        j = (i + 1) % len(q)
        way = np.abs(q[j] - q[i])
        if math.hypot(*way) >= LINE * size and min(way) <= math.tan(math.radians(most)) * max(way):
            found.append((i, j, 1 if way[0] > way[1] else 0))
    return found


def _share(q: np.ndarray, lines) -> float:
    around = np.linalg.norm(np.roll(q, -1, axis=0) - q, axis=1).sum()
    return sum(np.linalg.norm(q[j] - q[i]) for i, j, _ in lines) / around


def straighten(points: Sequence) -> Tuple[np.ndarray, Points]:
    """The 3 x 3 matrix that makes the outline (pixels, y downwards) stand straight, and the outline moved by it. When enough of
    the outline is level and upright lines, the slant of the camera is taken away too, and those lines become exactly straight."""
    q = np.asarray(points, float)
    low, high = q.min(axis=0), q.max(axis=0)
    middle, half = (low + high) / 2, max(high - low) / 2
    there = np.array([[1 / half, 0, -middle[0] / half], [0, 1 / half, -middle[1] / half], [0, 0, 1]])
    unit = _to(there, q)

    def turning(degrees):
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        return np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.0]])

    def level(m):
        at = _to(m, unit)
        return _share(at, _lines(at, NEARLY))
    up = [(x, -y) for x, y in q]
    first = lean(up)                                            # it may stand on a corner, where it is just as much the same on both sides
    turned, other, shape = turning(first), first - 45.0 if first > 0 else first + 45.0, Polygon(up)
    if level(turning(other)) > max(MOSTLY, level(turned) + 0.1) and _mirrored(shape, other) > max(0.9, _mirrored(shape, first) - 0.05):
        turned = turning(other)
    at = _to(turned, unit)
    lines = _lines(at, NEARLY)
    if _share(at, lines) < MOSTLY:                              # a round or free shape: nothing to go by but its middle line
        whole = np.linalg.inv(there) @ turned @ there
        return whole, [tuple(p) for p in _to(whole, q).tolist()]
    fix = turned
    for _ in range(8):
        # x' = (x + a y) / (1 + p x + q y), y' = (y + b x) / (1 + p x + q y): the a, b, p, q that make the lines straight
        at = _to(fix, unit)
        rows, off = [], []
        for i, j, k in lines:
            (x0, y0), (x1, y1) = at[i], at[j]
            long = math.hypot(x1 - x0, y1 - y0)
            miss = at[j][k] - at[i][k]
            weight = 1 / math.sqrt(long) / (1 + (miss / long / 0.03) ** 2)      # one that is not meant to be straight counts less
            row = [0, x1 - x0, y0 * x0 - y1 * x1, y0 * y0 - y1 * y1] if k else [y1 - y0, 0, x0 * x0 - x1 * x1, x0 * y0 - x1 * y1]
            rows.append([v * weight for v in row])
            off.append(-miss * weight)
        rows += [[0.15, 0.15, 0, 0], [0, 0, 0.15, 0], [0, 0, 0, 0.15]]          # rather turned than pulled out of shape
        a, b, p, r = np.linalg.lstsq(np.array(rows), np.array(off + [0, 0, 0]), rcond=None)[0]
        fix = np.array([[1, a, 0], [b, 1, 0], [p, r, 1]]) @ fix
    at = _to(fix, unit)
    grown = math.sqrt(Polygon(unit).area / Polygon(at).area)
    fix = np.diag([grown, grown, 1.0]) @ fix
    whole = np.linalg.inv(there) @ fix @ there
    return whole, _even(_to(whole, q))


def even(points: Sequence) -> Points:
    """An outline from a photo that is straightened already: only its lines are made exact."""
    q = np.asarray(points, float)
    return _even(q) if _share(q, _lines(q, NEARLY)) >= MOSTLY else [tuple(p) for p in q.tolist()]


def _even(q: np.ndarray) -> Points:
    """Lines that are nearly level or upright become exactly so, lines nearly in a row come in a row, and the small cut that the
    tracing leaves at a corner between two of them goes away."""
    size, lines, out = max(np.ptp(q, axis=0)), _lines(q, 5.0), q.copy()
    for k in (0, 1):
        mine = sorted((q[[i, j], k].mean(), float(np.linalg.norm(q[j] - q[i])), i, j) for i, j, way in lines if way == k)
        while mine:
            row = [m for m in mine if m[0] - mine[0][0] <= 0.01 * size]
            mine = mine[len(row):]
            value = sum(m[0] * m[1] for m in row) / sum(m[1] for m in row)
            for _, _, i, j in row:
                out[[i, j], k] = value
    kind_to, kind_from = {j: k for _, j, k in lines}, {i: k for i, _, k in lines}
    around = Polygon(q).exterior.is_ccw
    gone = set()
    for i in range(len(q)):
        j = (i + 1) % len(q)
        if kind_to.get(i, -1) + kind_from.get(j, -1) != 1 or i not in kind_to or j not in kind_from:
            continue
        if np.linalg.norm(out[j] - out[i]) > 0.05 * size:
            continue
        before, after = q[i] - q[i - 1], q[(j + 1) % len(q)] - q[j]
        if (before[0] * after[1] - before[1] * after[0] > 0) == around:         # outwards: the hole only gets larger
            out[i][1 - kind_to[i]] = out[j][1 - kind_to[i]]
            gone.add(j)
    return [tuple(p) for i, p in enumerate(out.tolist()) if i not in gone]


def warp(rgb: np.ndarray, matrix: np.ndarray, points: Sequence) -> Tuple[np.ndarray, Tuple[float, float]]:
    """The photo moved by the matrix, and where its new corner is. It keeps its size, or grows to hold all of `points` (already
    moved). Outside the photo its edge goes on, so that the surface has no hole."""
    high, wide = rgb.shape[:2]
    q = np.asarray(points, float)
    room = 0.04 * max(np.ptp(q, axis=0))
    x0, y0 = (int(math.floor(min(0.0, v))) for v in q.min(axis=0) - room)
    x1, y1 = (int(math.ceil(max(size, v))) for size, v in zip((wide, high), q.max(axis=0) + room))
    x, y = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    back = np.linalg.inv(matrix)
    back = back / back[2, 2]
    deep = np.maximum(back[2, 0] * x + back[2, 1] * y + 1.0, 0.05)
    u = np.clip((back[0, 0] * x + back[0, 1] * y + back[0, 2]) / deep - 0.5, 0, wide - 1)
    v = np.clip((back[1, 0] * x + back[1, 1] * y + back[1, 2]) / deep - 0.5, 0, high - 1)
    i, j = np.minimum(u.astype(int), max(wide - 2, 0)), np.minimum(v.astype(int), max(high - 2, 0))
    fu, fv = (u - i)[..., None], (v - j)[..., None]
    i1, j1 = np.minimum(i + 1, wide - 1), np.minimum(j + 1, high - 1)
    top = rgb[j, i] * (1 - fu) + rgb[j, i1] * fu
    low = rgb[j1, i] * (1 - fu) + rgb[j1, i1] * fu
    return np.rint(top * (1 - fv) + low * fv).astype(np.uint8), (float(x0), float(y0))


def moved(matrix: np.ndarray, points: Sequence) -> Points:
    return [tuple(p) for p in _to(matrix, points).tolist()]


def fewer(points: Sequence, part: float) -> Points:
    """The outline without the points it can do without, at most `part` of its size away."""
    shape = Polygon(points)
    x0, y0, x1, y1 = shape.bounds
    return list(shape.simplify(part * max(x1 - x0, y1 - y0)).exterior.coords)[:-1]


def turned(degrees: float) -> np.ndarray:
    """The matrix that turns a picture, y downwards, as `outline` turns points with y up."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.0]])


def across(points: Sequence, turn: float) -> Tuple[float, float]:
    """Width and height of points in a picture when it is turned like that."""
    q = _to(turned(turn), points)
    return tuple(np.ptp(q, axis=0).tolist())


# ---- measured on the token itself -----------------------------------------------------------------------------------------
Measure = Tuple[float, float, float, float, float]              # from x, y to x, y in the picture: so many mm
MOST = 0.4                                                      # a photo is not pulled further out of shape than this


def per_pixel(measures: Sequence[Measure]) -> float:
    """mm for a pixel, as the measurements agree on best."""
    long = [math.dist(m[:2], m[2:4]) for m in measures]
    return sum(m[4] * n for m, n in zip(measures, long)) / sum(n * n for n in long)


def correct(measures: Sequence[Measure]) -> Optional[Tuple[np.ndarray, float]]:
    """(matrix, mm): the picture moved by the matrix has the lengths that were measured, and the worst of them is `mm` off. One
    length only gives the scale, two its proportions, more the slant of the camera. What is not measured is changed as little as
    possible. None: no slant explains them."""
    m = np.asarray(measures, float)
    a, b, mm = m[:, :2], m[:, 2:4], m[:, 4]
    ends = np.vstack([a, b])
    middle, half = (ends.min(axis=0) + ends.max(axis=0)) / 2, np.ptp(ends, axis=0).max() / 2
    if half <= 0 or mm.min() <= 0 or np.linalg.norm(b - a, axis=1).min() <= 0:
        return None
    a, b = (a - middle) / half, (b - middle) / half
    start = math.log(per_pixel(measures))

    def matrix(v):
        return np.array([[1 + v[1], v[2], 0], [v[2], 1 - v[1], 0], [v[3], v[4], 1]])

    def miss(v):
        one = matrix(v)
        for q in (a, b):
            if (q @ one[2, :2] + 1).min() < 0.2:
                return None
        long = np.linalg.norm(_to(one, a) - _to(one, b), axis=1) * half * math.exp(start + v[0])
        return np.concatenate([long / mm - 1, v[1:] * (0.01, 0.015, 0.02, 0.02)])
    v = np.zeros(5)
    now = miss(v)
    for _ in range(40):
        slope = np.column_stack([(miss(v + step) - now) / 1e-6 for step in np.eye(5) * 1e-6])
        go = np.linalg.lstsq(slope, -now, rcond=None)[0]
        for part in (1.0, 0.5, 0.25, 0.1, 0.02):
            then = miss(v + go * part)
            if then is not None and (then ** 2).sum() < (now ** 2).sum():
                v, now = v + go * part, then
                break
        else:
            break
    if np.abs(v[1:]).max() > MOST:
        return None
    there = np.array([[1 / half, 0, -middle[0] / half], [0, 1 / half, -middle[1] / half], [0, 0, 1]])
    whole = np.linalg.inv(there) @ matrix(v) @ there
    off = np.abs(now[:len(mm)]) * mm
    return whole, float(off.max())
