"""Arc-length wrapping over an extruded contour, including joined arcs and walls."""
import numpy as np
import manifold3d as m3d
from shapely.geometry import LineString, Point, Polygon
from shapely import segmentize, points, distance

from .base import region_cross_section


def wrap_extruded_contour(doc, M, region, depth):
    # Section coordinates are (sketch u, sketch normal), with sketch v
    # as the extrusion axis. This is a proper rotation, including for back planes.
    frame = np.column_stack((M[:, 0], -M[:, 2], M[:, 1]))
    inv = np.column_stack((frame.T, -frame.T @ M[:, 3]))
    x0, y0, x1, y1 = region.bounds
    middle = (y0 + y1) / 2
    candidates = []
    for body in doc.bodies.values():
        if not body.visible or body.manifold is None:
            continue
        solid = body.manifold.transform(inv)
        sections = [solid.slice(y).to_polygons() for y in (y0, middle, y1)]
        if any(not sec for sec in sections):
            continue
        # Validate the part carrying the letters below: existing relief on
        # the opposite side must not disqualify this wall.
        outlines = [max((Polygon(p) for p in sec), key=lambda p: p.area) for sec in sections]
        outline = outlines[1]
        ring = LineString(outline.exterior.coords)
        # Anchor at sketch u=0, on the side closest to the sketch plane.
        hits = ring.intersection(LineString([(0, -1e6), (0, 1e6)]))
        hit_points = [g for g in getattr(hits, 'geoms', [hits]) if isinstance(g, Point)]
        if not hit_points:
            continue
        anchor = min(hit_points, key=lambda p: abs(p.y))
        origin = ring.project(anchor)
        probe = ring.interpolate((origin + 0.01) % ring.length)
        direction = 1 if probe.x >= anchor.x else -1
        samples = [ring.interpolate((origin + direction * x) % ring.length)
                   for x in np.linspace(x0, x1, max(2, int((x1 - x0) / 0.5) + 1))]
        xy = points([[p.x, p.y] for p in samples])
        if any(np.max(distance(xy, p.exterior)) > 1e-4 for p in outlines):
            continue
        candidates.append((abs(anchor.y), ring, anchor))
    if not candidates:
        return None
    _, ring, anchor = min(candidates, key=lambda c: c[0])
    coords = np.asarray(ring.coords)
    delta = np.diff(coords, axis=0)
    lengths = np.linalg.norm(delta, axis=1)
    keep = lengths > 1e-9
    starts, delta, lengths = coords[:-1][keep], delta[keep], lengths[keep]
    cumulative = np.r_[0., np.cumsum(lengths)]
    tangent = delta / lengths[:, None]
    # Polygon orientation may vary between Manifold versions.
    area = np.sum(coords[:-1, 0] * coords[1:, 1] - coords[1:, 0] * coords[:-1, 1])
    normals = np.column_stack((tangent[:, 1], -tangent[:, 0])) * np.sign(area)
    origin = ring.project(anchor)
    idx = min(np.searchsorted(cumulative, origin, side='right') - 1, len(lengths) - 1)
    direction = 1 if tangent[idx, 0] >= 0 else -1
    if x1 - x0 >= ring.length:
        return None
    step = 0.5
    cs = region_cross_section(segmentize(region, max_segment_length=step))
    prism = m3d.Manifold.extrude(cs, 1.).refine_to_length(step)
    lo, hi = (-0.02, depth) if depth > 0 else (depth, 0.02)

    def warp(pts):
        s = (origin + direction * pts[:, 0]) % cumulative[-1]
        i = np.clip(np.searchsorted(cumulative, s, side='right') - 1, 0, len(lengths) - 1)
        xy = starts[i] + tangent[i] * (s - cumulative[i])[:, None]
        xy += normals[i] * (lo + pts[:, 2] * (hi - lo))[:, None]
        return np.column_stack((xy[:, 0], pts[:, 1], -xy[:, 1]))

    return prism.warp_batch(warp).transform(M)
