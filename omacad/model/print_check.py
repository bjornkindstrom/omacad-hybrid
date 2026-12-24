"""Inspect > Print Check: what can go wrong when the bodies are 3D printed the way they stand in the model.

Each body is judged on its own, standing on its lowest point. Found: a body that is no closed solid, one that is larger
than the printer, loose pieces, overhangs steeper than the limit, walls thinner than the limit, and bodies that run
into each other. Nothing in the document changes."""
import math
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import manifold3d as m3d
import numpy as np

OVERHANG_DEG = 45.0          # measured from a vertical wall: 0 = upright, 90 = a flat ceiling
MIN_WALL = 0.8               # two lines of a 0.4 mm nozzle
BED = (256.0, 256.0, 256.0)
BED_CONTACT = 0.05           # faces this close to the lowest point lie on the bed
MIN_OVERHANG_AREA = 2.0      # mm²: smaller patches print fine
MIN_THIN_AREA = 0.5
OPPOSITE = -0.98             # two faces within about 11° of parallel are the two sides of one wall
MIN_OVERLAP = 0.01           # mm³: touching bodies share no more than rounding
ANGLE_SLACK = 0.5            # degrees: a cone drawn at exactly the limit is not an overhang
SAMPLE_EDGE = 3.0            # large triangles are measured at points about this far apart (mm)
MAX_SAMPLES = 40000

COLORS = {"overhang": (0.96, 0.55, 0.10), "thin": (0.86, 0.15, 0.55), "overlap": (0.90, 0.15, 0.12)}


@dataclass
class Issue:
    kind: str                    # solid, size, loose, overhang, thin, overlap
    body_ids: Tuple[str, ...]
    text: str
    triangles: Optional[np.ndarray] = None      # (N, 3, 3) to colour in the view
    value: float = 0.0           # mm² overhang, thinnest wall in mm, mm³ overlap, number of pieces


def body_triangles(solid: m3d.Manifold) -> np.ndarray:
    mesh = solid.to_mesh64()
    return np.asarray(mesh.vert_properties, dtype=float)[:, :3][np.asarray(mesh.tri_verts)]


def _areas_normals(tris: np.ndarray):
    cross = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    length = np.linalg.norm(cross, axis=1)
    return length * 0.5, cross / np.where(length > 1e-12, length, 1.0)[:, None]


def patches(tris: np.ndarray) -> List[np.ndarray]:
    """Index arrays of the triangles that hang together (they share a corner), largest group first."""
    if len(tris) == 0:
        return []
    _, corner = np.unique(np.round(tris.reshape(-1, 3), 4), axis=0, return_inverse=True)
    corner = corner.reshape(-1, 3)
    parent = list(range(int(corner.max()) + 1))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for a, b, c in corner.tolist():
        ra = root(a)
        parent[root(b)] = ra
        parent[root(c)] = ra
    roots = np.array([root(a) for a in corner[:, 0].tolist()])
    groups = [np.flatnonzero(roots == r) for r in np.unique(roots)]
    return sorted(groups, key=len, reverse=True)


def overhangs(tris: np.ndarray, limit_deg: float = OVERHANG_DEG) -> np.ndarray:
    """Mask of the triangles that lean out more than `limit_deg` from upright and do not lie on the bed."""
    areas, normals = _areas_normals(tris)
    steep = normals[:, 2] < -math.sin(math.radians(min(limit_deg + ANGLE_SLACK, 89.9)))
    on_bed = tris[:, :, 2].max(axis=1) <= tris[:, :, 2].min() + BED_CONTACT
    return steep & ~on_bed & (areas > 1e-9)


def _sample_points(tris: np.ndarray, areas: np.ndarray):
    """(points, triangle index): every triangle's centre, and more points on the large ones."""
    points, owner = [tris.mean(axis=1)], [np.arange(len(tris))]
    spacing = max(SAMPLE_EDGE, math.sqrt(float(areas.sum()) / MAX_SAMPLES))
    for i in np.flatnonzero(areas > spacing ** 2):
        n = min(60, int(math.ceil(math.sqrt(2.0 * areas[i]) / spacing)))
        u, v = np.meshgrid((np.arange(n) + 1 / 3) / n, (np.arange(n) + 1 / 3) / n)
        inside = (u + v) < 1.0
        u, v = u[inside], v[inside]
        a, b, c = tris[i]
        points.append(a + u[:, None] * (b - a) + v[:, None] * (c - a))
        owner.append(np.full(len(u), i))
    return np.vstack(points), np.concatenate(owner)


def thin_walls(solid: m3d.Manifold, tris: np.ndarray, limit: float = MIN_WALL):
    """(mask of triangles over a wall thinner than `limit`, the thinnest wall found). A wall is two faces that look
    away from each other; the wedge at a sharp edge or a chamfer is not one."""
    areas, normals = _areas_normals(tris)
    mask = np.zeros(len(tris), dtype=bool)
    thinnest = math.inf
    points, owner = _sample_points(tris, areas)
    good = areas[owner] > 1e-9
    reach = limit * 1.01
    for p, i in zip(points[good], owner[good].tolist()):
        n = normals[i]
        start = p - n * 1e-4
        for hit in solid.ray_cast(tuple(start), tuple(p - n * reach)):
            if float(np.dot(hit.normal, n)) < OPPOSITE:
                depth = float(np.linalg.norm(np.asarray(hit.position) - p))
                if 1e-3 < depth < limit - 1e-3:
                    mask[i] = True
                    thinnest = min(thinnest, depth)
                break
    return mask, thinnest


def _boxes_meet(a: m3d.Manifold, b: m3d.Manifold) -> bool:
    p, q = a.bounding_box(), b.bounding_box()
    return all(p[i] < q[i + 3] and q[i] < p[i + 3] for i in range(3))


def fits(size: Sequence[float], bed: Sequence[float]) -> bool:
    """Whether a body of this size stands on the bed, turned a quarter if need be."""
    (x, y, z), (bx, by, bz) = size, bed
    return z <= bz + 1e-6 and ((x <= bx + 1e-6 and y <= by + 1e-6) or (y <= bx + 1e-6 and x <= by + 1e-6))


def check_bodies(bodies, overhang_deg: float = OVERHANG_DEG, min_wall: float = MIN_WALL,
                 bed: Sequence[float] = BED) -> List[Issue]:
    """What to look at before printing `bodies`, the serious things first."""
    issues: List[Issue] = []
    solids = []
    for body in bodies:
        solid = body.manifold
        if solid is None or solid.is_empty() or solid.volume() <= 0:
            issues.append(Issue("solid", (body.body_id,), f"{body.name}: not a closed solid, a slicer may skip it"))
            continue
        solids.append((body, solid))
        box = solid.bounding_box()
        size = [box[i + 3] - box[i] for i in range(3)]
        if not fits(size, bed):
            issues.append(Issue("size", (body.body_id,), f"{body.name}: {size[0]:.0f} × {size[1]:.0f} × {size[2]:.0f} mm "
                                f"does not fit the printer", value=max(size)))
        pieces = sum(part.volume() > 0 for part in solid.decompose())     # a closed cavity is a part with negative volume
        if pieces > 1:
            issues.append(Issue("loose", (body.body_id,), f"{body.name}: {pieces} pieces that do not touch", value=pieces))
        tris = body_triangles(solid)
        areas, normals = _areas_normals(tris)
        steep = tris[overhangs(tris, overhang_deg)]
        steep_area = _areas_normals(steep)[0]
        kept = [g for g in patches(steep) if steep_area[g].sum() >= MIN_OVERHANG_AREA]
        if kept:
            chosen = np.concatenate(kept)
            area = float(steep_area[chosen].sum())
            flat = bool((_areas_normals(steep[chosen])[1][:, 2] < -0.9999).all())
            what = "flat ceiling (bridge or support)" if flat else f"overhang over {overhang_deg:g}°"
            where = f" in {len(kept)} places" if len(kept) > 1 else ""
            issues.append(Issue("overhang", (body.body_id,), f"{body.name}: {what}, {area:.0f} mm²{where}", steep[chosen], area))
        if min_wall > 0:
            mask, thinnest = thin_walls(solid, tris, min_wall)
            if areas[mask].sum() >= MIN_THIN_AREA:
                issues.append(Issue("thin", (body.body_id,), f"{body.name}: wall down to {thinnest:.2f} mm "
                                    f"(limit {min_wall:g} mm)", tris[mask], thinnest))
    for i, (a, sa) in enumerate(solids):
        for b, sb in solids[i + 1:]:
            if not _boxes_meet(sa, sb):
                continue
            common = sa ^ sb
            volume = common.volume()
            if volume > MIN_OVERLAP:
                issues.append(Issue("overlap", (a.body_id, b.body_id), f"{a.name} and {b.name} run into each other, "
                                    f"{volume:.2f} mm³", body_triangles(common), volume))
    order = ("solid", "size", "overlap", "loose", "thin", "overhang")
    return sorted(issues, key=lambda issue: order.index(issue.kind))


def highlight_mesh(issues: Sequence[Issue]):
    """The marked faces of `issues` as one coloured mesh for the view, lifted a hair off the bodies; None if none."""
    from omacad.model.kernel import RenderMesh
    parts = []
    for issue in issues:
        if issue.triangles is None or not len(issue.triangles):
            continue
        normals = np.repeat(_areas_normals(issue.triangles)[1], 3, axis=0)
        points = issue.triangles.reshape(-1, 3) + normals * 0.02
        low, high = points.min(axis=0), points.max(axis=0)
        parts.append((RenderMesh(points.astype(np.float32), normals.astype(np.float32), np.zeros((0, 3), np.float32),
                                 low, high, (low + high) * 0.5), COLORS[issue.kind]))
    return RenderMesh.merged(parts) if parts else None
