"""Select Similar: from one chosen edge or face, the others on the same body that are alike (Onshape's Create Selection).
Every rule returns the kind of items the view selects: edges, `PlanarFace`s or the triangles of a curved surface."""
import numpy as np

SAME_SIZE, PARALLEL, SAME_HEIGHT, POCKET = "same_size", "parallel", "same_height", "pocket"
LABELS = {SAME_SIZE: "Same size", PARALLEL: "Parallel", SAME_HEIGHT: "Same height", POCKET: "Whole pocket"}
FLAT_DEG = 0.5              # two triangles closer to one plane than this belong to the same flat face


def _close(a, b, rel: float = 1e-3) -> bool:
    return abs(a - b) <= rel * max(1.0, abs(a), abs(b))


def pieces_only(edges) -> list:
    """Without the outlines whose single lines and arcs are edges too: those would count twice."""
    from omacad.model.faces_edges import loop_contains
    pieces = [e for e in edges if e.kind in ("line", "circle")]
    return [e for e in edges if e.kind != "loop" or not any(loop_contains(e, p) for p in pieces)]


# ---- Edges ----------------------------------------------------------------------------------------------------------
def edge_length(edge) -> float:
    pts = np.asarray(edge.polyline(), dtype=np.float64)
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())


def _edge_same_size(a, b) -> bool:
    if a.kind != b.kind or getattr(a, "convex", None) != getattr(b, "convex", None):
        return False
    if a.kind == "circle":
        return _close(a.radius, b.radius) and _close(a.sweep, b.sweep)
    if a.kind == "line" and not _close(float(a.n1 @ a.n2), float(b.n1 @ b.n2)):       # another corner angle
        return False
    return _close(edge_length(a), edge_length(b))


def _direction(edge):
    d = np.asarray(edge.p1, dtype=np.float64) - np.asarray(edge.p0, dtype=np.float64)
    return d / max(float(np.linalg.norm(d)), 1e-12)


def _level(edge):
    """The height of an edge that lies level, else None."""
    z = np.asarray(edge.polyline(), dtype=np.float64)[:, 2]
    return float(z.mean()) if np.ptp(z) < 1e-3 else None


def similar_edges(edge, edges) -> dict:
    """{rule: edges alike, `edge` itself among them}; rules that find nothing more are left out."""
    if edge.kind != "loop":
        edges = pieces_only(edges)
    found = {SAME_SIZE: [e for e in edges if _edge_same_size(edge, e)]}
    if edge.kind == "line":
        d = _direction(edge)
        found[PARALLEL] = [e for e in edges if e.kind == "line" and abs(float(_direction(e) @ d)) > 1 - 1e-6]
    z = _level(edge)
    if z is not None:
        found[SAME_HEIGHT] = [e for e in edges if (h := _level(e)) is not None and abs(h - z) < 1e-3]
    return {rule: items for rule, items in found.items() if len(items) > 1}


# ---- Faces ----------------------------------------------------------------------------------------------------------
def _outline(face):
    """Area and spread of a flat face: equal for equal outlines however they are placed or turned."""
    tris = np.asarray(face.tris, dtype=np.float64).reshape(-1, 3, 3)
    area = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1) / 2.0
    total = max(float(area.sum()), 1e-12)
    centre = (tris.mean(axis=1) * area[:, None]).sum(axis=0) / total
    p = tris - centre
    s = p.sum(axis=1)
    second = (np.einsum("i,ij,ik->jk", area, s, s) + np.einsum("i,inj,ink->jk", area, p, p)) / 12.0 / total
    return total, np.sqrt(np.maximum(np.linalg.eigvalsh(second)[1:], 0.0))


def curved_surfaces(body) -> list:
    """(surface id, triangles) of every curved surface of a body, as a click selects them."""
    mesh = body.render_mesh
    if mesh is None:
        return []
    ids = mesh.curved_surface_ids()
    tris = np.asarray(mesh.vertices, dtype=np.float32).reshape(-1, 3, 3)
    return [(int(i), tris[ids == i]) for i in np.unique(ids[ids >= 0])]


def curved_measure(body, tris) -> tuple:
    """("round", radius, length, inside?) of a pin or hole, else ("area", size)."""
    from omacad.model.faces_hit_tests import detect_cylinder_surface
    all_tris = np.asarray(body.render_mesh.vertices, dtype=np.float32).reshape(-1, 3, 3)
    seed = int(np.argmin(np.abs(all_tris - tris[0]).max(axis=(1, 2))))
    cyl = detect_cylinder_surface(body.render_mesh, seed)
    if cyl is not None:
        return "round", float(cyl["radius"]), float(cyl["length_exact"]), bool(cyl["is_internal"])
    t = np.asarray(tris, dtype=np.float64)
    return "area", float(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum() / 2.0)


def similar_faces(face, body) -> dict:
    """{rule: faces alike, `face` itself among them}; rules that find nothing more are left out."""
    found = {}
    if hasattr(face, "normal"):
        area, spread = _outline(face)
        for f in body.faces:
            other, s = _outline(f) if _close(f.area, face.area, 2e-3) else (0.0, None)
            if s is not None and _close(area, other, 2e-3) and np.allclose(spread, s, atol=2e-3 * max(1.0, float(spread.max()))):
                found.setdefault(SAME_SIZE, []).append(f)
        n = np.asarray(face.normal)
        found[PARALLEL] = [f for f in body.faces if abs(float(np.asarray(f.normal) @ n)) > 1 - 1e-6]
        if abs(float(n[2])) > 1 - 1e-6:
            found[SAME_HEIGHT] = [f for f in body.faces if float(np.asarray(f.normal) @ n) > 1 - 1e-6
                                  and abs(float(f.origin[2] - face.origin[2])) < 1e-3]
    else:
        wanted = curved_measure(body, face)
        for _, tris in curved_surfaces(body):
            got = curved_measure(body, tris)
            if got[0] == wanted[0] and got[3:] == wanted[3:] and all(_close(a, b, 5e-3) for a, b in zip(got[1:3], wanted[1:3])):
                found.setdefault(SAME_SIZE, []).append(tris)
    found[POCKET] = pocket_faces(face, body)
    return {rule: items for rule, items in found.items() if len(items) > 1}


def _connected(n: int, a, b) -> np.ndarray:
    """A label per triangle, equal for triangles joined by the pairs (a, b): every triangle takes the lowest number it
    can reach (scipy, which trimesh would use for this, is not installed with the app)."""
    label = np.arange(n)
    while True:
        low = label.copy()
        np.minimum.at(low, a, label[b])
        np.minimum.at(low, b, label[a])
        low = low[low]                       # and the lowest number of that one: long strips take few rounds
        if np.array_equal(low, label):
            return label
        label = low


def pocket_faces(face, body) -> list:
    """The faces one reaches from `face` without passing an outside corner: floor and walls of a pocket, or a blind
    hole with its bottom."""
    import trimesh
    mesh = body.render_mesh
    if mesh is None or mesh.source is None:
        return []
    v, f, keep = mesh.source
    tm = trimesh.Trimesh(vertices=v, faces=f, process=False)
    drawn = np.arange(len(f)) if keep is None else np.flatnonzero(keep) if np.asarray(keep).dtype == bool else np.asarray(keep)
    surface = np.full(len(f), -1, dtype=np.int64)
    surface[drawn] = mesh.curved_surface_ids()
    a, b = np.asarray(tm.face_adjacency).reshape(-1, 2).T
    passes = ((tm.face_adjacency_angles < np.radians(FLAT_DEG)) | ~tm.face_adjacency_convex
              | ((surface[a] >= 0) & (surface[a] == surface[b])))
    parts = _connected(len(f), a[passes], b[passes])
    centres, normals = tm.triangles_center, tm.face_normals

    def part_of(flat) -> int:
        """The part a flat face lies in: that of the nearest triangle in its plane."""
        tris = np.asarray(flat.tris, dtype=np.float64).reshape(-1, 3, 3)
        size = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
        point = tris[int(size.argmax())].mean(axis=0)
        near = np.flatnonzero((normals @ flat.normal > 1 - 1e-4) & (np.abs((centres - flat.origin) @ flat.normal) < 1e-2))
        if not len(near):
            return -1
        closest = trimesh.triangles.closest_point(tm.triangles[near], np.repeat(point[None], len(near), axis=0))
        distance = np.linalg.norm(closest - point, axis=1)
        return int(parts[near[int(distance.argmin())]])

    curved = curved_surfaces(body)
    if hasattr(face, "normal"):
        part = part_of(face)
    else:
        same = [i for i, tris in curved if len(tris) == len(face) and np.allclose(tris[0], face[0], atol=1e-4)]
        part = int(parts[np.flatnonzero(surface == same[0])[0]]) if same else -1
    if part < 0:
        return []
    return ([flat for flat in body.faces if part_of(flat) == part]
            + [tris for i, tris in curved if parts[np.flatnonzero(surface == i)[0]] == part])
