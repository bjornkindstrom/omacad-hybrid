"""Arc-length wrapping over an extruded contour, including joined arcs and walls."""
import math
import numpy as np
import manifold3d as m3d
from shapely.geometry import LineString, Point, Polygon
from shapely import segmentize, points, distance

from .base import region_cross_section

SHARP_CORNER_RAD = math.radians(12.0)


def _corner_wedges(region, x_c, y0, y1, corner_pt, n1, n2, radius):
    """Fill the angular gap at a sharp contour corner with a constant-depth sector."""
    a1 = math.atan2(n1[1], n1[0])
    a2 = math.atan2(n2[1], n2[0])
    da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
    if abs(radius) <= 1e-6 or abs(da) <= 1e-6:
        return []
    steps = max(2, int(math.ceil(abs(da) / math.radians(5.0))))
    angs = np.linspace(a1, a1 + da, steps + 1)
    arc_pts = corner_pt + radius * np.column_stack((np.cos(angs), np.sin(angs)))
    poly_pts = np.vstack([corner_pt[None, :], arc_pts])
    p_area = np.sum(poly_pts[:, 0] * np.roll(poly_pts[:, 1], -1) - np.roll(poly_pts[:, 0], -1) * poly_pts[:, 1])
    if p_area < 0:
        poly_pts = poly_pts[::-1]
    wedge_cs = m3d.CrossSection([poly_pts.tolist()])
    slice_line = region.intersection(LineString([(x_c, y0 - 1.0), (x_c, y1 + 1.0)]))
    segs = [g for g in getattr(slice_line, 'geoms', [slice_line]) if isinstance(g, LineString)]
    wedges = []
    for seg in segs:
        ys = [c[1] for c in seg.coords]
        ya, yb = min(ys), max(ys)
        if yb - ya > 1e-6:
            w3 = m3d.Manifold.extrude(wedge_cs, yb - ya).translate((0.0, 0.0, ya))
            wedges.append(w3.warp_batch(lambda pts: np.column_stack((pts[:, 0], pts[:, 2], -pts[:, 1]))))
    return wedges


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
    L = cumulative[-1]
    n_segs = len(lengths)
    area_sign = np.sign(area)

    next_n = np.roll(normals, -1, axis=0)
    angles = np.arccos(np.clip(np.sum(normals * next_n, axis=1), -1.0, 1.0))
    s0 = origin + direction * x0
    corners_x = []
    for k in np.where(angles > SHARP_CORNER_RAD)[0]:
        s_c = cumulative[(k + 1) % n_segs]
        x_c = x0 + ((s_c - s0) * direction) % L
        if x0 + 1e-4 < x_c < x1 - 1e-4:
            corners_x.append((float(x_c), int(k)))
    corners_x.sort()

    def warp_piece(px0, px1, piece):
        if piece.is_empty():
            return None

        def warp(pts):
            eps = min(1e-5, 0.25 * (px1 - px0))   # pick the segment robustly: split vertices may sit a hair past the plane
            x_clamped = np.clip(pts[:, 0], px0 + eps, px1 - eps)
            s = (origin + direction * x_clamped) % L
            i = np.clip(np.searchsorted(cumulative, s, side='right') - 1, 0, n_segs - 1)
            s_exact = (origin + direction * pts[:, 0]) % L
            ds = s_exact - cumulative[i]
            ds = np.where(ds < -L / 2, ds + L, np.where(ds > L / 2, ds - L, ds))
            xy = starts[i] + tangent[i] * ds[:, None]
            xy += normals[i] * (lo + pts[:, 2] * (hi - lo))[:, None]
            return np.column_stack((xy[:, 0], pts[:, 1], -xy[:, 1]))

        return piece.warp_batch(warp)

    if not corners_x:
        warped = warp_piece(x0, x1, prism)
        return warped.transform(M) if warped is not None else None

    pieces = []
    rem = prism
    prev_x = x0
    for x_c, _ in corners_x:
        rem, left = rem.split_by_plane((1.0, 0.0, 0.0), x_c)
        pieces.append((prev_x, x_c, left))
        prev_x = x_c
    pieces.append((prev_x, x1, rem))

    parts = [w for px0, px1, piece in pieces if (w := warp_piece(px0, px1, piece)) is not None and not w.is_empty()]
    for x_c, k in corners_x:
        k_next = (k + 1) % n_segs
        cross = tangent[k, 0] * tangent[k_next, 1] - tangent[k, 1] * tangent[k_next, 0]
        is_convex = (cross * area_sign) > 0
        if (is_convex and hi > 0) or (not is_convex and lo < 0):
            parts.extend(_corner_wedges(
                region, x_c, y0, y1, starts[k_next], normals[k], normals[k_next],
                hi if is_convex else lo,
            ))

    if not parts:
        return None
    combined = parts[0]
    for p in parts[1:]:
        combined = combined + p
    return combined.transform(M)
