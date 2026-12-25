"""Sketch fillet where a line meets a whole circle or ellipse. The curve stays whole (its size, centre and relations
are untouched): only the line is trimmed, and the arc runs from it onto the curve. `turn` says which way along the
curve the arc goes from the corner: +1 counter-clockwise, -1 clockwise.

The arc's centre lies `radius` from the line and `radius` from the curve. An ellipse has no simple parallel curve,
so the touching point is searched for along the curve; a circle is the ellipse with equal axes."""

import math
import numpy as np
from omacad.model.sketch_entities import SketchCircle, SketchEllipse, SketchLine

GAP = 0.5           # mm: a line that ends this near the curve ends on it (it is often snapped to the drawn chords)
REACH = 0.995       # the fillet may use this much of the line, as for two lines
STEPS = 720
TOO_LARGE = "The radius is too large for this corner."


def is_round(ent) -> bool:
    return (isinstance(ent, SketchCircle) and ent.radius > 1e-6
            or isinstance(ent, SketchEllipse) and min(ent.major, ent.minor) > 1e-6)


def _frame(curve):
    """(centre, half axis vectors A and B): the curve is centre + A cos t + B sin t, counter-clockwise."""
    if isinstance(curve, SketchCircle):
        return np.array(curve.center), np.array([curve.radius, 0.0]), np.array([0.0, curve.radius])
    c, s = math.cos(curve.angle), math.sin(curve.angle)
    return np.array(curve.center), curve.major * np.array([c, s]), curve.minor * np.array([-s, c])


def _local(frame, p):
    """The point(s) with the curve as the unit circle."""
    C, A, B = frame
    w = np.asarray(p, dtype=float) - C
    return np.stack([w @ A / (A @ A), w @ B / (B @ B)], axis=-1)


def _at(frame, t):
    """(point, unit tangent counter-clockwise, unit normal outward) at parameter(s) t."""
    C, A, B = frame
    c, s = np.cos(t)[..., None], np.sin(t)[..., None]
    T = B * c - A * s
    T = T / np.linalg.norm(T, axis=-1, keepdims=True)
    return C + A * c + B * s, T, np.stack([T[..., 1], -T[..., 0]], axis=-1)


def _param(frame, p) -> float:
    x, y = _local(frame, p)
    return math.atan2(y, x)


def on_curve_tolerance(curve) -> float:
    """How near the curve an end lies that closes an outline against it."""
    return 1e-3 * max(1.0, curve.radius if isinstance(curve, SketchCircle) else curve.major)


def points_on(curve, points, tol: float) -> list:
    """Those of the points that lie within about tol of the circle or ellipse."""
    if not points:
        return []
    frame, P = _frame(curve), np.array(points, dtype=float)
    x = _local(frame, P)
    off = np.linalg.norm(_at(frame, np.arctan2(x[:, 1], x[:, 0]))[0] - P, axis=1)
    return [points[i] for i in np.flatnonzero(off < tol)]


def tangent(curve, p):
    """Unit direction of the curve at p, counter-clockwise."""
    frame = _frame(curve)
    return _at(frame, np.float64(_param(frame, p)))[1]


def line_meets(line: SketchLine, curve) -> list:
    """[(distance from the line's p1, point)] where the line, carried on both ways, crosses the curve."""
    L = math.dist(line.p1, line.p2)
    if L < 1e-9:
        return []
    frame = _frame(curve)
    p, q = _local(frame, line.p1), _local(frame, line.p2)
    d = q - p
    a, b, c = float(d @ d), float(p @ d), float(p @ p) - 1.0
    disc = b * b - a * c
    if disc <= 1e-12 * a:                                # misses it, or only touches: no corner
        return []
    out = []
    for f in ((-b - math.sqrt(disc)) / a, (-b + math.sqrt(disc)) / a):
        out.append((f * L, (line.p1[0] + f * (line.p2[0] - line.p1[0]), line.p1[1] + f * (line.p2[1] - line.p1[1]))))
    return out


def _gap(line) -> float:
    return min(GAP, math.dist(line.p1, line.p2) / 4.0)


def crossings(line, curve) -> list:
    """Points where the drawn line crosses the curve or ends on it."""
    gap, L = _gap(line), math.dist(line.p1, line.p2)
    return [p for t, p in line_meets(line, curve) if -gap <= t <= L + gap]


def end_at(line, pt):
    """The end of the line that stops at the crossing, or None where the line runs on past it."""
    return next((e for e in ("p1", "p2") if math.dist(getattr(line, e), pt) <= _gap(line)), None)


def corner(line, curve, near):
    """Where the line, carried on, meets the curve nearest `near` (None if it misses)."""
    return min((p for _t, p in line_meets(line, curve)), key=lambda p: math.dist(p, near), default=None)


def fillet_points(line, end: str, curve, turn: int, V, radius: float):
    """((Ta on the line, middle, Tb on the curve), "OK") of the fillet arc, or (None, reason)."""
    V = np.array(V, dtype=float)
    away = np.array(line.p2 if end == "p1" else line.p1, dtype=float) - V
    reach = float(np.linalg.norm(away))
    if reach < 1e-5:
        return None, "The line is too short."
    u = away / reach
    frame = _frame(curve)
    t0 = _param(frame, V)
    _q, tan, normal = _at(frame, np.float64(t0))
    if abs(float(u @ tan)) > 0.9999:
        return None, "The elements already meet tangentially."
    side = 1.0 if float(u @ normal) > 0 else -1.0        # the line runs outside or inside the curve
    m = np.array([-u[1], u[0]])
    if float(m @ tan) * turn < 0:
        m = -m

    def centre(t):
        q, _tan, n = _at(frame, t)
        return q + side * radius * n

    def short(t):                                        # how much farther than the radius the centre is from the line
        return (centre(t) - V) @ m - radius

    ts = t0 + turn * np.linspace(0.0, 2.0 * math.pi, STEPS + 1)
    hit = np.flatnonzero(short(ts) >= 0.0)
    if not len(hit) or hit[0] == 0:
        return None, TOO_LARGE
    lo, hi = ts[hit[0] - 1], ts[hit[0]]
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if short(mid) >= 0.0 else (mid, hi)
    O = centre(hi)
    along = float((O - V) @ u)
    if not 1e-9 < along < REACH * reach:
        return None, TOO_LARGE
    if side < 0 and np.linalg.norm(_at(frame, ts)[0] - O, axis=1).min() < radius * (1.0 - 1e-6):
        return None, TOO_LARGE                           # inside, the arc would cut through the curve elsewhere
    Ta, Tb = V + along * u, _at(frame, hi)[0]
    d = (Ta + Tb) / 2.0 - O
    if float(np.linalg.norm(d)) < 1e-9 * radius:
        d = V - O
    d = d / np.linalg.norm(d) * (1.0 if float(d @ (V - O)) >= 0 else -1.0)
    return tuple(tuple(float(x) for x in p) for p in (Ta, O + radius * d, Tb)), "OK"


def open_side(sketch, line, sign: int, curve, pt):
    """+1 or -1: the way along the curve whose corner lies outside every closed shape, when only one of them does
    (the notch between two shapes); else None."""
    u = (np.array(line.p2) - np.array(line.p1)) * sign
    u, t = u / np.linalg.norm(u), tangent(curve, pt)
    step = min(1.0, 0.05 * math.dist(line.p1, line.p2))
    empty = []
    for turn in (1, -1):
        d = u + turn * t
        q = np.array(pt) + step * d / max(float(np.linalg.norm(d)), 1e-9)
        if not any(p.contains_point(float(q[0]), float(q[1])) for p in sketch.profiles):
            empty.append(turn)
    return empty[0] if len(empty) == 1 else None
