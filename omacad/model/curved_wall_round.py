"""
Omacad - Rounding an outside edge beside a curved wall

`CadKernel.edge_round_tool` takes both faces next to a straight edge as flat. Where one of them is a curved wall (the
edge a flat cut leaves in a round hole) its tangent point lies beside the wall, and a thin shard of the old corner
stays behind. Here the cross-section of the body itself says where the faces run.
"""

import math
import numpy as np
import manifold3d as m3d
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient

MAX_TURN = math.radians(25.0)     # a bigger bend between two pieces of a wall is a corner, not a curve
MIN_TURN = math.radians(0.05)
ARC_SEGMENTS = 24                 # pieces per quarter turn, as fine as edge_round_tool


def _region(manifold, z: float):
    """The section of `manifold` at height `z` as one shapely area."""
    area = Polygon()
    for ring in manifold.slice(z).to_polygons():
        if len(ring) > 2:
            area = area.symmetric_difference(Polygon(ring).buffer(0))
    return area


def _wall(ring: np.ndarray, start: int, step: int, reach: float):
    """The wall from corner `start` as points past 1.5 * `reach` away, and whether it bends before `reach`. None when
    it ends in another corner on the way."""
    n = len(ring)
    pts, bends = [ring[start]], False
    for k in range(1, n):
        p = ring[(start + step * k) % n]
        pts.append(p)
        away = np.linalg.norm(p - pts[0])
        if away >= 1.5 * reach:
            return pts, bends
        a, b = p - pts[-2], ring[(start + step * (k + 1)) % n] - p
        turn = abs(math.atan2(a[0] * b[1] - a[1] * b[0], a @ b))
        if turn > MAX_TURN:
            return None
        bends = bends or (turn > MIN_TURN and away < 0.999 * reach)
    return None


def _at_distance(pts, dist: float) -> np.ndarray:
    """The point on the wall `pts` that lies `dist` from its first point."""
    p0 = pts[0]
    for a, b in zip(pts, pts[1:]):
        if np.linalg.norm(b - p0) >= dist:
            d, m = b - a, a - p0
            qa, qb, qc = d @ d, 2.0 * (d @ m), m @ m - dist * dist
            return a + d * (-qb + math.sqrt(max(qb * qb - 4.0 * qa * qc, 0.0))) / (2.0 * qa)
    return pts[-1]


def curved_wall_tool(manifold, edge, size: float, kind: str, extend=(0.0, 0.0), size2=None):
    """What a fillet/chamfer takes off the convex straight `edge` when a face beside it is curved: the corner of the
    section that a ball of radius `size` cannot reach, or that lies outside the bevel. None when both faces are flat
    as far as the rounding goes (edge_round_tool is exact then) or the rounding does not fit on the walls."""
    length = float(np.linalg.norm(edge.p1 - edge.p0))
    half = math.acos(float(np.clip(edge.d1 @ edge.d2, -1.0, 1.0))) / 2.0
    if length < 1e-6 or size <= 1e-6 or not 1e-3 < half < math.pi / 2.0 - 1e-3:
        return None
    t, origin = (edge.p1 - edge.p0) / length, edge.p0
    before, after = extend
    e1 = edge.d1
    e2 = edge.d2 - (edge.d2 @ e1) * e1
    e2 = e2 / np.linalg.norm(e2)
    if np.cross(e1, e2) @ t < 0:
        t, origin, before, after = -t, edge.p1, after, before
    axes = np.vstack([e1, e2, t])
    section = _region(manifold.transform(np.column_stack([axes, -axes @ origin])), length / 2.0).simplify(1e-5)

    second = size if size2 is None else float(size2)
    reach = max(size, second) if kind == "chamfer" else size / math.tan(half)
    here = Point(0.0, 0.0)
    part = min(getattr(section, "geoms", [section]), key=here.distance)
    if part.is_empty:
        return None
    outline = min((part.exterior, *part.interiors), key=here.distance)
    ring = np.asarray(outline.coords)[:-1]
    start = int(np.argmin(np.linalg.norm(ring, axis=1)))
    if np.linalg.norm(ring[start]) > 1e-2:
        return None
    walls = [_wall(ring, start, step, reach) for step in (1, -1)]
    if None in walls or not any(bends for _pts, bends in walls):
        return None

    if kind == "chamfer":
        first, other = (pts for pts, _bends in walls)
        if (first[1] - first[0]) @ (1.0, 0.0) < (other[1] - other[0]) @ (1.0, 0.0):
            first, other = other, first                     # `size` belongs to face 1, which runs along x
        a, b = _at_distance(first, size), _at_distance(other, second)
        along = (b - a) / np.linalg.norm(b - a)
        out = np.array([along[1], -along[0]])
        if out @ (ring[start] - a) < 0:
            out = -out
        far = 4.0 * reach
        kept = part.difference(Polygon([a - far * along, b + far * along, b + far * (along + out), a + far * (out - along)]))
    else:
        kept = part.buffer(-size, quad_segs=ARC_SEGMENTS).buffer(size, quad_segs=ARC_SEGMENTS)
    if kept.is_empty or any(kept.distance(Point(_at_distance(pts, 1.5 * reach))) > 0.01 * reach for pts, _bends in walls):
        return None              # material too thin for the ball: it rests on neither wall past the corner
    corner = Point(ring[start])
    removed = part.difference(kept).buffer(-1e-6, join_style="mitre").buffer(1e-6, join_style="mitre")
    piece = min(getattr(removed, "geoms", [removed]), key=corner.distance)
    if piece.is_empty or piece.distance(corner) > 1e-3 or piece.hausdorff_distance(corner) > 3.0 * reach:
        return None
    # a hair out of the body, so the cut leaves no skin on the walls
    piece = piece.buffer(1e-3 * max(1.0, size), join_style="mitre").difference(kept)
    piece = min(getattr(piece, "geoms", [piece]), key=corner.distance)
    outer = np.asarray(orient(piece).exterior.coords)[:-1]
    solid = m3d.Manifold.extrude(m3d.CrossSection([outer.tolist()]), length + before + after)
    return solid.transform(np.column_stack([axes.T, origin - t * before]))
