"""
Omacad - Move, Scale and Import Mesh Features
"""

from typing import Dict, Any, Optional, List
import numpy as np
import manifold3d as m3d
from omacad.model.features.base import Feature, Body


class MoveFeature(Feature):
    """Translates and/or rotates a 3D solid body.

    Rotation is about the body's centre, the origin, or a picked point on the body (`pivot` = "point").
    Point to point: `from_point` (on the body) is carried onto `to_point` (on another body, or a fixed spot),
    and dx/dy/dz are added on top. A picked point is stored as {"body", "kind", "xyz"} and found again on
    the rebuilt body (the snap point of that kind nearest the stored spot), so the move follows when a
    radius or a size before it changes."""

    PIVOTS = ("center", "origin", "point")

    def __init__(
        self,
        feature_id: str,
        name: str,
        target_body_id: str,
        dx: float = 0.0,
        dy: float = 0.0,
        dz: float = 0.0,
        rx: float = 0.0,
        ry: float = 0.0,
        rz: float = 0.0,
        pivot: str = "center",
        from_point: Optional[dict] = None,
        to_point: Optional[dict] = None,
        copy_body: bool = False,
    ):
        super().__init__(feature_id, "move", name)
        self.target_body_id = target_body_id
        self.dx = float(dx)
        self.dy = float(dy)
        self.dz = float(dz)
        self.rx = float(rx)
        self.ry = float(ry)
        self.rz = float(rz)
        self.pivot = pivot if pivot in self.PIVOTS else "center"
        self.from_point = from_point
        self.to_point = to_point
        self.copy_body = bool(copy_body)

    @staticmethod
    def resolve_point(doc: Any, ref: Optional[dict]) -> Optional[np.ndarray]:
        """Where a stored point is now: the nearest snap point of its kind on its body, or the stored spot."""
        if not ref:
            return None
        xyz = np.asarray(ref["xyz"], dtype=float)
        body = doc.bodies.get(ref.get("body")) if ref.get("body") else None
        from omacad.model.body_points import KINDS, nearest_point
        if body is not None and ref.get("kind") in KINDS:
            found = nearest_point(body, xyz, ref["kind"])
            if found is not None:
                return found.xyz
        return xyz

    @staticmethod
    def body_center(body: Body) -> np.ndarray:
        if body.render_mesh is not None and len(body.render_mesh.vertices) > 0:
            return (np.asarray(body.render_mesh.bounds_min, dtype=float) + np.asarray(body.render_mesh.bounds_max, dtype=float)) * 0.5
        bb = body.manifold.bounding_box()
        return (np.array(bb[:3], dtype=float) + np.array(bb[3:], dtype=float)) * 0.5

    @staticmethod
    def _rotate_point(p, r, pivot_xyz) -> np.ndarray:
        from omacad.model.geometry import euler_xyz_matrix
        pivot_xyz = np.asarray(pivot_xyz, dtype=float)
        return pivot_xyz + euler_xyz_matrix(*r) @ (np.asarray(p, dtype=float) - pivot_xyz)

    @classmethod
    def _shift(cls, d, r, pivot_xyz, from_xyz, to_xyz) -> np.ndarray:
        """d, plus (to - rotated from) for point to point: the rotated from-point lands on the to-point."""
        shift = np.asarray(d, dtype=float)
        if from_xyz is not None and to_xyz is not None:
            shift = shift + np.asarray(to_xyz, dtype=float) - cls._rotate_point(from_xyz, r, pivot_xyz)
        return shift

    @classmethod
    def transform(cls, m: m3d.Manifold, d, r, pivot_xyz, from_xyz=None, to_xyz=None) -> m3d.Manifold:
        """Rotate by r = (rx, ry, rz) degrees about pivot_xyz, then shift (see _shift)."""
        pivot_xyz = np.asarray(pivot_xyz, dtype=float)
        if any(abs(a) > 1e-4 for a in r):
            m = m.translate(-pivot_xyz).rotate(list(r)).translate(pivot_xyz)
        shift = cls._shift(d, r, pivot_xyz, from_xyz, to_xyz)
        if np.any(np.abs(shift) > 1e-9):
            m = m.translate(list(shift))
        return m

    @classmethod
    def transform_point(cls, p, d, r, pivot_xyz, from_xyz=None, to_xyz=None) -> np.ndarray:
        """Where the same move takes a single point (e.g. the gizmo at the pivot)."""
        return cls._rotate_point(p, r, pivot_xyz) + cls._shift(d, r, pivot_xyz, from_xyz, to_xyz)

    @classmethod
    def matrix(cls, d, r, pivot_xyz, from_xyz=None, to_xyz=None) -> np.ndarray:
        """The 4x4 matrix of `transform` (rotate about the pivot, then shift)."""
        from omacad.model.geometry import euler_xyz_matrix
        rot = euler_xyz_matrix(*r) if any(abs(a) > 1e-4 for a in r) else np.eye(3)
        pivot_xyz = np.asarray(pivot_xyz, dtype=float)
        m = np.eye(4)
        m[:3, :3] = rot
        m[:3, 3] = pivot_xyz - rot @ pivot_xyz + cls._shift(d, r, pivot_xyz, from_xyz, to_xyz)
        return m

    def pivot_xyz(self, doc: Any, body: Body, from_xyz=None) -> np.ndarray:
        if self.pivot == "origin":
            return np.zeros(3)
        if self.pivot == "point" and from_xyz is not None:
            return np.asarray(from_xyz, dtype=float)
        return self.body_center(body)

    def execute(self, doc: Any) -> None:
        self.applied = None
        target = doc.bodies.get(self.target_body_id)
        if not target:
            return
        from_xyz = self.resolve_point(doc, self.from_point)
        to_xyz = self.resolve_point(doc, self.to_point)
        d, r = (self.dx, self.dy, self.dz), (self.rx, self.ry, self.rz)
        pivot = self.pivot_xyz(doc, target, from_xyz)
        moved = self.transform(target.manifold, d, r, pivot, from_xyz, to_xyz)
        # where this step put the body, as a 4x4 matrix: what was drawn on it before (its sketches, the edges a
        # Fillet rounds) is shown moved along (Document.placement_after)
        self.applied = self.matrix(d, r, pivot, from_xyz, to_xyz)
        shape = None
        if target.brep is not None:             # a B-rep body moves its exact shape along (rigid: same tessellation)
            from omacad.model import brep
            if brep.active():
                try:
                    shape = brep.transform(target.brep, self.applied)
                except Exception as exc:
                    from omacad import applog
                    applog.log("INFO", f"{self.name}: B-rep move failed ({exc!r}); the body becomes a mesh body")
        if self.copy_body:
            body = Body(f"body_{self.feature_id}", f"{target.name} Copy", moved)
            if shape is not None:
                body.set_brep(shape, moved)
            body.update_render_mesh()
            doc.bodies[body.body_id] = body
        else:
            if shape is not None:
                target.set_brep(shape, moved)
            else:
                target.manifold = moved
            target.update_render_mesh()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "feature_type": self.feature_type,
            "name": self.name,
            "suppressed": self.suppressed,
            "target_body_id": self.target_body_id,
            "copy_body": self.copy_body,
            "dx": self.dx,
            "dy": self.dy,
            "dz": self.dz,
            "rx": self.rx,
            "ry": self.ry,
            "rz": self.rz,
            "pivot": self.pivot,
            "from_point": self.from_point,
            "to_point": self.to_point,
        }


class ScaleFeature(Feature):
    """Makes a body larger or smaller by a factor, the same in all directions (`uniform`: fx counts) or per direction.
    `pivot` stays where it is: the middle of the underside, the centre of the body, or the origin."""

    PIVOTS = ("bottom", "center", "origin")
    SMALLEST, LARGEST = 0.001, 1000.0

    def __init__(self, feature_id: str, name: str, target_body_id: str, fx: float = 1.0, fy: float = 1.0,
                 fz: float = 1.0, uniform: bool = True, pivot: str = "bottom"):
        super().__init__(feature_id, "scale", name)
        self.target_body_id = target_body_id
        self.fx, self.fy, self.fz = float(fx), float(fy), float(fz)
        self.uniform = bool(uniform)
        self.pivot = pivot if pivot in self.PIVOTS else "bottom"

    def factors(self) -> tuple:
        return (self.fx,) * 3 if self.uniform else (self.fx, self.fy, self.fz)

    def matrix(self, solid: m3d.Manifold) -> np.ndarray:
        """The 4x4 matrix that scales `solid`."""
        f = np.array(self.factors())
        if not np.all((f >= self.SMALLEST) & (f <= self.LARGEST)):
            raise ValueError(f"The scale must be between {self.SMALLEST:g} and {self.LARGEST:g}.")
        still = np.zeros(3)
        if self.pivot != "origin":
            lo, hi = np.split(np.array(solid.bounding_box(), dtype=float), 2)
            still = (lo + hi) / 2.0
            if self.pivot == "bottom":
                still[2] = lo[2]
        m = np.diag([*f, 1.0])
        m[:3, 3] = still - f * still
        return m

    def scaled(self, solid: m3d.Manifold) -> m3d.Manifold:
        return solid.transform(self.matrix(solid)[:3])

    def execute(self, doc: Any) -> None:
        self.applied = None
        target = doc.bodies.get(self.target_body_id)
        if not target:
            return
        applied = self.matrix(target.manifold)
        solid, shape = target.manifold.transform(applied[:3]), None
        if target.brep is not None:
            from omacad.model import brep
            if brep.active():
                try:
                    shape = brep.transform(target.brep, applied)
                except Exception as exc:
                    from omacad import applog
                    applog.log("INFO", f"{self.name}: B-rep scale failed ({exc!r}); the body becomes a mesh body")
        if shape is not None:
            target.set_brep(shape, solid)
        else:
            target.manifold = solid
        target.update_render_mesh()
        self.applied = applied          # what earlier steps drew is shown scaled along (Document.placement_after)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "feature_type": self.feature_type,
            "name": self.name,
            "suppressed": self.suppressed,
            "target_body_id": self.target_body_id,
            "fx": self.fx,
            "fy": self.fy,
            "fz": self.fz,
            "uniform": self.uniform,
            "pivot": self.pivot,
        }


class ImportMeshFeature(Feature):
    """Imports a 3D solid mesh from external files (e.g. 3MF, STL)."""

    LOAD_DEFAULTS = {"vertices": [], "triangles": []}
    preview_solid: Optional[m3d.Manifold] = None        # the finished solid, in a live script preview (never saved)

    def __init__(
        self,
        feature_id: str,
        name: str,
        vertices: List[List[float]],
        triangles: List[List[int]],
        source_file: str = "",
        created_body_id: Optional[str] = None,
    ):
        super().__init__(feature_id, "import_mesh", name)
        self.vertices = vertices
        self.triangles = triangles
        self.source_file = source_file
        self.created_body_id = created_body_id or f"body_{feature_id}"

    def execute(self, doc: Any) -> None:
        if self.preview_solid is not None:
            body = Body(body_id=self.created_body_id, name=self.name, manifold=self.preview_solid)
            body.update_render_mesh()
            doc.bodies[body.body_id] = body
            return
        # float64: in float32 a part placed ~500 mm out gets ~3e-5 mm noise, enough to split the facets of a
        # tessellated wall into separate "flat faces" with tangent lines down their sides
        verts = np.ascontiguousarray(self.vertices, dtype=np.float64).reshape(-1, 3)
        tris = np.ascontiguousarray(self.triangles, dtype=np.uint64).reshape(-1, 3)
        mesh = m3d.Mesh64(vert_properties=verts, tri_verts=tris)
        mesh.merge()
        solid = m3d.Manifold(mesh)
        body = Body(body_id=self.created_body_id, name=self.name, manifold=solid)
        if not solid.is_empty() or len(tris) == 0:
            body.update_render_mesh()
        else:
            from omacad.model.kernel import RenderMesh
            tri_verts = verts[tris]  # (T, 3, 3)
            e1 = tri_verts[:, 1] - tri_verts[:, 0]
            e2 = tri_verts[:, 2] - tri_verts[:, 0]
            fn = np.cross(e1, e2)
            norms = np.linalg.norm(fn, axis=1, keepdims=True)
            norms[norms < 1e-12] = 1.0
            fn = (fn / norms).astype(np.float32)
            b_min = verts.min(axis=0).astype(np.float32)
            b_max = verts.max(axis=0).astype(np.float32)
            body.render_mesh = RenderMesh(
                vertices=np.ascontiguousarray(tri_verts.reshape(-1, 3), dtype=np.float32),
                normals=np.ascontiguousarray(np.repeat(fn, 3, axis=0), dtype=np.float32),
                sharp_lines=np.empty((0, 3), dtype=np.float32),
                bounds_min=b_min,
                bounds_max=b_max,
                center=((b_min + b_max) * 0.5).astype(np.float32),
            )
            body.faces = []
            body.edges = []
        doc.bodies[body.body_id] = body

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "feature_type": self.feature_type,
            "name": self.name,
            "suppressed": self.suppressed,
            "vertices": self.vertices,
            "triangles": self.triangles,
            "source_file": self.source_file,
            "created_body_id": self.created_body_id,
        }
