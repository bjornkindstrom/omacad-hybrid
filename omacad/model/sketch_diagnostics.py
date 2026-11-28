"""Read-only checks of sketch geometry. A finding is not an instruction to repair it."""
from dataclasses import dataclass
import math

from shapely.geometry import box
from shapely.strtree import STRtree

from omacad.model.sketch_entities import SketchLine, SketchCircle, SketchArc


@dataclass(frozen=True)
class SketchIssue:
    kind: str
    entity_ids: tuple
    message: str
    points: tuple


def _line_overlap(a, b, tol):
    length = math.dist(a.p1, a.p2)
    if length <= tol or math.dist(b.p1, b.p2) <= tol:
        return None
    ux, uy = (a.p2[0]-a.p1[0])/length, (a.p2[1]-a.p1[1])/length
    if any(abs((p[0]-a.p1[0])*uy - (p[1]-a.p1[1])*ux) > tol for p in (b.p1, b.p2)):
        return None
    vals = sorted((p[0]-a.p1[0])*ux + (p[1]-a.p1[1])*uy for p in (b.p1, b.p2))
    overlap = min(length, vals[1]) - max(0, vals[0])
    if overlap <= tol:
        return None  # endpoint contact or crossing is not an overlap
    duplicate = (math.dist(a.p1, b.p1) <= tol and math.dist(a.p2, b.p2) <= tol or
                 math.dist(a.p1, b.p2) <= tol and math.dist(a.p2, b.p1) <= tol)
    return "duplicate" if duplicate else "overlap"


def _round_data(ent):
    if isinstance(ent, SketchCircle):
        return ent.center, ent.radius, [(0, math.tau)]
    if isinstance(ent, SketchArc):
        params = ent.get_circle_params()
        if params:
            center, radius, start, end, ccw = params
            if not ccw:
                start, end = end, start
            span = (end - start) % math.tau
            end = start + span
            intervals = [(start, min(end, math.tau))]
            if end > math.tau:
                intervals.append((0, end - math.tau))
            return center, radius, intervals
    return None


def _round_overlap(a, b, tol):
    if a is None or b is None or math.dist(a[0], b[0]) > tol or abs(a[1]-b[1]) > tol:
        return None
    overlap = sum(max(0, min(y, v)-max(x, u)) for x, y in a[2] for u, v in b[2]) * a[1]
    if overlap <= tol:
        return None
    la, lb = (sum(y-x for x, y in c[2])*c[1] for c in (a, b))
    return "duplicate" if abs(la-overlap) <= tol and abs(lb-overlap) <= tol else "overlap"


def scan_sketch(sketch, tolerance=0.01, include_construction=False):
    """Find coincident/overlapping lines, circles/arcs and short line/arc segments.

    Tolerance is in millimetres. STRtree limits comparisons to nearby bounds.
    Nonmatching curve types and spline self-intersections are not diagnosed.
    """
    tol = float(tolerance)
    if not math.isfinite(tol) or tol <= 0:
        raise ValueError("Tolerance must be a positive finite distance.")
    entities, bounds, round_data, issues = [], [], [], []
    for ent in sketch.entities:
        if ent.is_construction and not include_construction:
            continue
        if not isinstance(ent, (SketchLine, SketchCircle, SketchArc)):
            continue
        data = _round_data(ent)
        if isinstance(ent, SketchLine):
            points = (ent.p1, ent.p2)
            length = math.dist(*points)
            extent = box(min(p[0] for p in points)-tol, min(p[1] for p in points)-tol,
                         max(p[0] for p in points)+tol, max(p[1] for p in points)+tol)
        elif data:
            (x, y), radius, intervals = data
            points = (ent.p_start, ent.p_end) if isinstance(ent, SketchArc) else ((x-radius, y), (x+radius, y))
            length = sum(end-start for start, end in intervals)*radius
            extent = box(x-radius-tol, y-radius-tol, x+radius+tol, y+radius+tol)
        else:
            issues.append(SketchIssue("degenerate", (ent.entity_id,), "Degenerate arc", (ent.p_start, ent.p_mid, ent.p_end)))
            continue
        if length <= tol:
            issues.append(SketchIssue("short", (ent.entity_id,), f"Short {ent.entity_type}: {length:.4g} mm", tuple(points)))
        entities.append(ent)
        bounds.append(extent)
        round_data.append(data)
    tree = STRtree(bounds)
    for i, a in enumerate(entities):
        for j in sorted(int(n) for n in tree.query(bounds[i]) if int(n) > i):
            b = entities[j]
            kind = (_line_overlap(a, b, tol) if isinstance(a, SketchLine) and isinstance(b, SketchLine)
                    else _round_overlap(round_data[i], round_data[j], tol))
            if kind:
                points = tuple(p for ent in (a, b) for pair in ent.to_lines() for p in pair)
                label = "Duplicate geometry" if kind == "duplicate" else "Overlapping geometry"
                issues.append(SketchIssue(kind, (a.entity_id, b.entity_id), label, points))
    return issues
