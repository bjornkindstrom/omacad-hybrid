"""The outline of a token between the points one moves by hand: soft curves, straight lines and corners, and the half (or quarter)
that follows by itself when the token is the same on both sides."""
import math
from dataclasses import dataclass, replace
from typing import List, Optional, Sequence, Tuple

import numpy as np
from shapely import affinity
from shapely.geometry import Polygon

XY = Tuple[float, float]
CORNER = 50.0                       # degrees: a sharper turn is a corner
LONG, LEVEL = 0.42, 0.12            # part of the size: a line this long is straight, an exactly level or upright one sooner
STEPS = 12                          # pieces of the finest curve between two points
MODES = ("x", "y", "xy")            # the same left and right, above and below, both


def _angle(a: np.ndarray, b: np.ndarray) -> float:
    return math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])


def _turned(v: np.ndarray, a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([c * v[0] - s * v[1], s * v[0] + c * v[1]])


def _read(points, corners, size=None):
    """The ways between the points with their lengths and directions, which of them are straight lines, and which points are corners."""
    q = np.asarray(points, float)
    n = len(q)
    corners = corners or [None] * n
    way = np.roll(q, -1, axis=0) - q                            # way[i]: from i to i + 1
    long = np.linalg.norm(way, axis=1)
    unit = way / np.maximum(long, 1e-12)[:, None]
    turn = [abs(math.degrees(_angle(unit[i - 1], unit[i]))) for i in range(n)]
    size = size or max(np.ptp(q, axis=0))
    straight = []
    for i in range(n):                                          # a point on a line does not make two short ones of it
        whole, a, b = long[i], i, (i + 1) % n
        for _ in range(n):
            if turn[a] > 1.0:
                break
            a = (a - 1) % n
            whole += long[a]
        for _ in range(n):
            if turn[b] > 1.0:
                break
            whole += long[b]
            b = (b + 1) % n
        straight.append(whole >= LONG * size or whole >= LEVEL * size and min(abs(unit[i])) < 1e-4)
    sharp = [turn[i] > CORNER or straight[i - 1] and straight[i] and turn[i] > 1.0 if corners[i] is None else corners[i] for i in range(n)]
    return q, long, unit, straight, sharp


def sharp(points: Sequence[XY], corners=None) -> List[bool]:
    """Which points are corners."""
    return [bool(v) for v in _read(points, corners)[4]] if len(points) >= 3 else [True] * len(points)


def bend(points: Sequence[XY], corners: Optional[Sequence[Optional[bool]]] = None, size: Optional[float] = None) -> List[List[XY]]:
    """The way from each point to the next one around, without that next point. `corners`: True for a corner, False for a soft
    turn, None to go by the shape: sharp turns and two long lines that meet are corners. An even curve becomes arcs of a circle.
    `size`: of the whole outline, when these are only some of its points."""
    n = len(points)
    if n < 3:
        return [[tuple(p)] for p in points]
    corners = corners or [None] * n
    q, long, unit, straight, sharp = _read(points, corners, size)
    along = []                                                  # the curve's direction through each soft point
    for i in range(n):
        if straight[i] != straight[i - 1]:
            v = unit[i] if straight[i] else unit[i - 1]
        else:
            v = unit[i - 1] * long[i] + unit[i] * long[i - 1]   # as the circle through the three
        along.append(v / max(np.linalg.norm(v), 1e-12))
    out = []
    for i in range(n):
        j = (i + 1) % n
        a = None if sharp[i] else _angle(unit[i], along[i])
        b = None if sharp[j] else _angle(unit[i], along[j])
        soft_line = straight[i] and corners[i] is not False and corners[j] is not False
        a, b = (-b if b is not None else 0.0) if a is None else a, (-a if a is not None else 0.0) if b is None else b
        if soft_line or max(abs(a), abs(b)) < 0.01 or max(abs(a), abs(b)) > 1.4:
            out.append([tuple(q[i].tolist())])
            continue
        p1 = q[i] + _turned(unit[i], a) * long[i] / (3 * math.cos(a / 2) ** 2)
        p2 = q[j] - _turned(unit[i], b) * long[i] / (3 * math.cos(b / 2) ** 2)
        steps = max(3, min(STEPS, math.ceil(math.degrees(abs(a) + abs(b)) / 5)))
        t = np.arange(steps)[:, None] / steps
        out.append([tuple(p) for p in ((1 - t) ** 3 * q[i] + 3 * t * (1 - t) ** 2 * p1 + 3 * t * t * (1 - t) * p2 + t ** 3 * q[j]).tolist()])
    return out


def smooth(points: Sequence[XY], corners=None) -> List[XY]:
    return [p for piece in bend(points, corners) for p in piece]


@dataclass(frozen=True)
class Mirror:
    """One line, or two that cross, with the same on both sides. At angle 0 they are upright ("x") and level ("y"); y is downwards.
    `sides` says which side of each line is drawn: -1 is left of it, or above."""
    mode: str
    x: float
    y: float
    angle: float = 0.0              # degrees
    sides: Tuple[int, ...] = (-1, -1)

    @property
    def across(self) -> List[np.ndarray]:
        """For each line the direction straight across it."""
        a = math.radians(self.angle)
        both = {"x": np.array([math.cos(a), math.sin(a)]), "y": np.array([-math.sin(a), math.cos(a)])}
        return [both[m] for m in self.mode]

    def side(self, i: int) -> int:
        return self.sides["xy".index(self.mode[i])]

    def off(self, i: int, p: XY) -> float:
        """How far on the drawn side of line i."""
        n = self.across[i]
        return ((p[0] - self.x) * n[0] + (p[1] - self.y) * n[1]) * self.side(i)

    def reflect(self, p: XY, copy: Tuple[int, ...]) -> XY:
        for i in copy:
            n, d = self.across[i], 2 * self.off(i, p) * self.side(i)
            p = (p[0] - n[0] * d, p[1] - n[1] * d)
        return (float(p[0]), float(p[1]))

    def onto(self, p: XY, i: int) -> XY:
        n, d = self.across[i], self.off(i, p) * self.side(i)
        return (float(p[0] - n[0] * d), float(p[1] - n[1] * d))

    def keep(self, p: XY) -> XY:
        """A point on the wrong side comes back to the line."""
        for i in range(len(self.mode)):
            if self.off(i, p) < 0:
                p = self.onto(p, i)
        return p

    def fold(self, p: XY) -> XY:
        """The point of the drawn side that this one is, or is the image of."""
        return self.reflect(p, tuple(i for i in range(len(self.mode)) if self.off(i, p) < 0))

    def facing(self, p: XY) -> "Mirror":
        """The same lines, with the side that `p` is on as the drawn one."""
        sides = list(self.sides)
        for i, m in enumerate(self.mode):
            if self.off(i, p) < 0:
                sides["xy".index(m)] *= -1
        return replace(self, sides=tuple(sides))

    def other(self) -> "Mirror":
        """The next side; with two lines the next quarter."""
        sides = list(self.sides)
        if self.mode == "xy":
            sides["xy".index("x" if sides[0] == sides[1] else "y")] *= -1
        else:
            sides["xy".index(self.mode)] *= -1
        return replace(self, sides=tuple(sides))

    def whole(self, points: Sequence[XY]) -> List[Tuple[XY, int, Tuple[int, ...]]]:
        """All around: each point, which of the drawn ones it is, and the lines it was reflected in."""
        got = [(tuple(p), i, ()) for i, p in enumerate(points)]
        if not got:
            return []
        if len(self.mode) == 1:
            order = [0]
        else:                                                   # first the line that the drawn part ends at
            a, b = points[0], points[-1]
            order = [0, 1] if abs(self.off(0, b)) + abs(self.off(1, a)) <= abs(self.off(1, b)) + abs(self.off(0, a)) else [1, 0]
        for line in order:
            got = got + [(self.reflect(p, (line,)), i, copy + (line,)) for p, i, copy in reversed(got)]
        out = []
        for item in got:                                        # a point on a line is its own image
            if not out or math.dist(item[0], out[-1][0]) > 1e-6:
                out.append(item)
        while len(out) > 1 and math.dist(out[0][0], out[-1][0]) <= 1e-6:
            out.pop()
        return out

    def cut(self, points: Sequence[XY], corners=None) -> Optional[Tuple[List[XY], List[Optional[bool]]]]:
        """The part of a whole outline on the drawn side, from line to line. None when the lines do not go through it."""
        corners = list(corners or [None] * len(points))
        count, lines = len(points), range(len(self.mode))
        size = max(np.ptp(np.asarray(points, float), axis=0))
        near, pointed = 0.02 * size, sharp(points, corners)
        put, new = [set() for _ in points], [[] for _ in points]    # the lines each point is put on, and new points after it
        for k, p in enumerate(points):
            for i in lines:
                if abs(self.off(i, p)) < near and self.off(i, points[k - 1]) * self.off(i, points[(k + 1) % count]) < 0:
                    put[k].add(i)
        for k, piece in enumerate(bend(points, corners)):
            j = (k + 1) % count
            dense = piece + [tuple(points[j])]
            for a, b in zip(dense, dense[1:]):
                hits = []
                for i in lines:
                    da, db = self.off(i, a), self.off(i, b)
                    if da * db < 0 and i not in put[k] | put[j]:
                        t = da / (da - db)
                        hits.append((t, i, self.onto((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), i)))
                for _, i, p in sorted(hits):                    # a point close by is put on the line, a corner from further away
                    beside = [(math.dist(p, points[m]), m) for m in (k, j) if math.dist(p, points[m]) < near * (3.0 if pointed[m] else 1.5)]
                    if beside:
                        put[min(beside)[1]].add(i)
                    else:
                        new[k].append((p, i))
        q, kinds, on = [], [], []
        for k, p in enumerate(points):
            for i in put[k]:
                p = self.onto(p, i)
            q += [tuple(p)] + [p for p, _ in new[k]]
            kinds += [corners[k]] + [None] * len(new[k])
            on += [put[k]] + [{i} for _, i in new[k]]
        n = np.array([self.across[i] for i in lines])
        along = [float((p[0] - self.x) * -n[0][1] + (p[1] - self.y) * n[0][0]) for p in q]
        if len(self.mode) == 1:
            ends = [k for k in range(len(q)) if on[k]]
            if len(ends) < 2:
                return None
            a, b = min(ends, key=lambda k: along[k]), max(ends, key=lambda k: along[k])
        else:
            first = [k for k in range(len(q)) if 0 in on[k] and self.off(1, q[k]) > 0]
            last = [k for k in range(len(q)) if 1 in on[k] and self.off(0, q[k]) > 0]
            if not first or not last:
                return None
            a, b = max(first, key=lambda k: self.off(1, q[k])), max(last, key=lambda k: self.off(0, q[k]))
        if a == b:
            return None

        def path(a, b):
            return [(a + s) % len(q) for s in range((b - a) % len(q) + 1)]

        def inside(way):
            return sum(math.dist(q[i], q[j]) * (1 if min(self.off(m, ((q[i][0] + q[j][0]) / 2, (q[i][1] + q[j][1]) / 2)) for m in lines) >= -1e-9
                                                else -1) for i, j in zip(way, way[1:]))
        way = max(path(a, b), path(b, a), key=inside)
        way = [k for k in way if min(self.off(i, q[k]) for i in lines) >= -1e-6]
        return ([q[k] for k in way], [kinds[k] for k in way]) if len(way) >= 2 else None


def best(mode: str, points: Sequence[XY], angle: float = 0.0, turn: bool = False) -> Mirror:
    """The lines that fit the outline best. `turn`: the angle may also be a few degrees off."""
    shape = Polygon(points).buffer(0)
    size, middle = max(shape.bounds[2] - shape.bounds[0], shape.bounds[3] - shape.bounds[1]), shape.centroid
    x, y = middle.x, middle.y

    def alike(a, m, at):
        turned = affinity.rotate(shape, -a, origin=(x, y))
        other = affinity.scale(turned, -1.0 if m == "x" else 1.0, 1.0 if m == "x" else -1.0, origin=(x + at, y + at))
        return turned.intersection(other).area
    if turn:
        angle = max((angle + d / 2 for d in range(-6, 7)), key=lambda a: (sum(alike(a, m, 0.0) for m in mode), -abs(a - angle)))
    move = {"x": 0.0, "y": 0.0}
    for m in mode:
        for step in (0.01, 0.0025):
            start = move[m]
            move[m] = max((start + d * step * size for d in range(-4, 5)), key=lambda v: (round(alike(angle, m, v), 6), -abs(v)))
    a = math.radians(angle)
    return Mirror(mode, x + move["x"] * math.cos(a) - move["y"] * math.sin(a), y + move["x"] * math.sin(a) + move["y"] * math.cos(a), angle)
