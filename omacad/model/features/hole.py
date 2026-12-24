"""
Omacad - Hole Feature (Simple, Counterbore, Countersink)
"""

from typing import Dict, Any
import functools
import math
import numpy as np
import manifold3d as m3d
from omacad.model.kernel import CadKernel
from omacad.model.features.base import Feature, _bbox_overlap


def hole_tool(kind: str, diameter: float, depth: float, cb_diameter: float = 0.0, cb_depth: float = 0.0,
              cs_diameter: float = 0.0, cs_angle: float = 90.0, tip: str = "flat", tip_angle: float = 118.0,
              margin: float = 0.5, segments: int = 64, chamfer: float = 0.0,
              chamfer_angle: float = 45.0, chamfer_depth: float = 0.0) -> m3d.Manifold:
    """The drill: top face at z = 0, going down to z = -depth. kind: simple, counterbore, countersink."""
    pts = hole_profile(kind, diameter, depth, cb_diameter, cb_depth, cs_diameter, cs_angle, tip, tip_angle, margin,
                       chamfer, chamfer_angle, chamfer_depth)
    return m3d.Manifold.revolve(m3d.CrossSection([[list(map(float, q)) for q in pts]]), segments)


def drop_pieces(profile, radius: float) -> list:
    """A drill's half cross-section as convex stacks of (radius, height), each from the very top down, so that they
    overlap instead of only touching. The bore, with its tip, comes last."""
    pts = sorted({(round(r, 9), round(h, 9)) for r, h in profile if r > 1e-9}, key=lambda p: (-p[1], -p[0]))
    top, bottom = pts[0][1], pts[-1][1]
    pieces = []
    for a, b in zip(pts, pts[1:]):
        if a[1] - b[1] < 1e-9 or a[0] <= radius + 1e-9:         # a step inwards, or the bore itself
            continue
        pieces.append(([(a[0], top)] if a[1] < top - 1e-9 else []) + [a, b])
    bore = [(radius, top), (radius, bottom)]
    tip = min(h for _, h in profile)
    if tip < bottom - 1e-9:
        bore.append((0.0, tip))
    return pieces + [bore]


def drop_tool(profile, radius: float, segments: int = 64) -> m3d.Manifold:
    """The drill with a 45 degree roof towards +y instead of a round one."""
    from omacad.model.print_holes import drop_outline
    solids = []
    for piece in drop_pieces(profile, radius):
        points = [(x, y, h) for r, h in piece for x, y in (drop_outline(r, segments) if r > 0 else [(0.0, 0.0)])]
        solids.append(m3d.Manifold.hull_points(np.asarray(points, dtype=float)))
    return solids[0] if len(solids) == 1 else m3d.Manifold.batch_boolean(solids, m3d.OpType.Add)


def hole_profile(kind: str, diameter: float, depth: float, cb_diameter: float = 0.0, cb_depth: float = 0.0,
                 cs_diameter: float = 0.0, cs_angle: float = 90.0, tip: str = "flat", tip_angle: float = 118.0,
                 margin: float = 0.5, chamfer: float = 0.0, chamfer_angle: float = 45.0,
                 chamfer_depth: float = 0.0):
    """The drill's half cross-section (x = radius, y = height), counter-clockwise; revolved about y it is the drill."""
    r = diameter / 2.0
    top = margin
    pts = [(0.0, top)]
    chamfer = max(0.0, float(chamfer))
    chamfer_angle = min(89.0, max(1.0, float(chamfer_angle)))
    chamfer_r = r + chamfer
    chamfer_h = chamfer / math.tan(math.radians(chamfer_angle)) if chamfer else 0.0
    chamfer_depth = max(0.0, float(chamfer_depth))
    if kind == "counterbore" and cb_diameter > diameter and cb_depth > 0:
        rc = cb_diameter / 2.0
        cbd = min(cb_depth, depth)
        if chamfer_depth:
            natural_h = chamfer / math.tan(math.radians(chamfer_angle)) if chamfer else chamfer_depth
            h = min(chamfer_depth, natural_h, cbd)
            dr = h * math.tan(math.radians(chamfer_angle))
            pts += [(rc + dr, top), (rc + dr, 0.0), (rc, -h)]
        elif chamfer:
            h = min(chamfer_h, cbd)
            pts += [(rc + chamfer, top), (rc, top - h)]
        else:
            pts += [(rc, top)]
        pts += [(rc, -cbd), (r, -cbd)]
    elif kind == "countersink" and cs_diameter > diameter:
        rs = cs_diameter / 2.0
        t = math.tan(math.radians(max(10.0, min(cs_angle, 170.0))) / 2.0)
        h = (rs - r) / t
        pts += [(rs + top * t, top), (r, -min(h, depth))]
    else:
        if chamfer_depth:
            natural_h = chamfer / math.tan(math.radians(chamfer_angle)) if chamfer else chamfer_depth
            h = min(chamfer_depth, natural_h, depth)
            dr = h * math.tan(math.radians(chamfer_angle))
            pts += [(r + dr, top), (r + dr, 0.0), (r, -h)]
        else:
            pts += [(chamfer_r, top), (r, top - chamfer_h)] if chamfer else [(r, top)]
    pts.append((r, -depth))
    if tip == "angle":
        pts.append((0.0, -depth - r / math.tan(math.radians(tip_angle) / 2.0)))
    else:
        pts.append((0.0, -depth))
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if area < 0:   # a cross-section must run counter-clockwise
        pts.reverse()
    return pts


class HoleFeature(Feature):
    """Drilled holes (Fusion 360 Hole): simple, counterbore or countersink, placed at points on faces.
    points: [{"origin": [x, y, z], "normal": [nx, ny, nz], "plane": {...}, "refs": [...]}], the normal points out of the material."""

    LOAD_DEFAULTS = {"points": []}

    def __init__(self, feature_id: str, name: str, points, hole_type: str = "simple", diameter: float = 6.0,
                 depth: float = 10.0, through: bool = False, cb_diameter: float = 12.0, cb_depth: float = 4.0,
                 cs_diameter: float = 12.0, cs_angle: float = 90.0, tip: str = "flat", tip_angle: float = 118.0,
                 chamfer: float = 0.0, chamfer_angle: float = 45.0, chamfer_depth: float = 0.0,
                 teardrop: bool = False):
        super().__init__(feature_id, "hole", name)
        clean_pts = []
        for p in points:
            pt_dict = {"origin": [float(x) for x in p["origin"]], "normal": [float(x) for x in p["normal"]]}
            if "plane" in p:
                pt_dict["plane"] = dict(p["plane"])
            if "refs" in p:
                pt_dict["refs"] = [dict(r) for r in p["refs"]]
            clean_pts.append(pt_dict)
        self.points = clean_pts
        self.hole_type = hole_type
        self.diameter, self.depth, self.through = float(diameter), float(depth), bool(through)
        self.cb_diameter, self.cb_depth = float(cb_diameter), float(cb_depth)
        self.cs_diameter, self.cs_angle = float(cs_diameter), float(cs_angle)
        self.tip, self.tip_angle = tip, float(tip_angle)
        self.chamfer, self.chamfer_angle = max(0.0, float(chamfer)), float(chamfer_angle)
        self.chamfer_depth = max(0.0, float(chamfer_depth))
        self.teardrop = bool(teardrop)       # lying holes get a 45 degree roof, so they print without support

    def _placements(self):
        """(3x4 matrix, lying) per placed point: the drill's z axis along the point's normal, top at the point; for a
        lying hole that gets a drop shape, y points as straight up as it can."""
        from omacad.model.print_holes import lies_down
        out = []
        for pt in self.points:
            n = np.array(pt["normal"], dtype=float)
            n = n / max(float(np.linalg.norm(n)), 1e-12)
            lying = self.teardrop and lies_down(n)
            u = np.cross([0.0, 0.0, 1.0], n) if lying else np.cross(n, [1.0, 0.0, 0.0])
            if np.linalg.norm(u) < 1e-6:
                u = np.cross(n, [0.0, 1.0, 0.0])
            u = u / np.linalg.norm(u)
            v = np.cross(n, u)
            out.append((np.column_stack([u, v, n, np.array(pt["origin"], dtype=float)]).astype(float), lying))
        return out

    def _depth(self, doc: Any) -> float:
        reach = 1.0
        for b in doc.bodies.values():
            bb = np.array(b.manifold.bounding_box())
            reach = max(reach, float(np.linalg.norm(bb[3:] - bb[:3])))
        return reach + 1.0 if self.through else max(self.depth, 0.01)

    def brep_tool(self, doc: Any):
        """All drills as one exact OpenCascade shape (B-rep bodies): cylinders, cones and flat faces."""
        from shapely.geometry import Polygon
        from omacad.model import brep
        from omacad.model.brep import sketch_solids
        pts = hole_profile(self.hole_type, self.diameter, self._depth(doc), self.cb_diameter, self.cb_depth,
                           self.cs_diameter, self.cs_angle, "flat" if self.through else self.tip, self.tip_angle,
                           chamfer=self.chamfer, chamfer_angle=self.chamfer_angle, chamfer_depth=self.chamfer_depth)
        drills = []
        for m, lying in self._placements():
            if lying:
                pieces = [sketch_solids.drop_stack(piece, m) for piece in drop_pieces(pts, self.diameter / 2.0)]
                drills.append(functools.reduce(lambda a, b: brep.boolean(a, b, "join"), pieces))
            else:
                drills.append(sketch_solids.revolve(Polygon(pts), 360.0, 0.0, m))
        return sketch_solids._compound(drills)

    def tools(self, doc: Any):
        """One drill per placed point, in world space."""
        args = (self.hole_type, self.diameter, self._depth(doc), self.cb_diameter, self.cb_depth,
                self.cs_diameter, self.cs_angle, "flat" if self.through else self.tip, self.tip_angle)
        rim = dict(chamfer=self.chamfer, chamfer_angle=self.chamfer_angle, chamfer_depth=self.chamfer_depth)
        placements = self._placements()
        tool = hole_tool(*args, **rim)
        drop = drop_tool(hole_profile(*args, **rim), self.diameter / 2.0) if any(l for _, l in placements) else None
        return [(drop if lying else tool).transform(m) for m, lying in placements]

    def execute(self, doc: Any) -> None:
        tools = self.tools(doc)
        if not tools:
            return
        cutter = m3d.Manifold.batch_boolean(tools, m3d.OpType.Add) if len(tools) > 1 else tools[0]
        from omacad.model.features.base import feature_bodies
        exact = []
        for body in feature_bodies(doc, self):
            if not _bbox_overlap(body.manifold, cutter):
                continue
            if self._cut_brep(doc, body, exact):
                continue
            result = body.manifold - cutter
            if result.is_empty():
                continue
            body.manifold = CadKernel.drop_slivers(result)
            body.update_render_mesh()

    def _cut_brep(self, doc: Any, body, cache: list) -> bool:
        """A B-rep body (experimental setting) is drilled exactly; False = use the mesh drill."""
        from omacad.model import brep
        if not (brep.active() and body.brep is not None):
            return False
        try:
            if not cache:
                cache.append(self.brep_tool(doc))
            shape = brep.boolean(body.brep, cache[0], "cut")
        except Exception as exc:
            from omacad import applog
            applog.log("INFO", f"{self.name}: B-rep hole in {body.name} not possible ({exc}); using the mesh drill")
            return False
        if not brep.attach(body, shape):
            return False
        body.update_render_mesh()
        return True

    def to_dict(self) -> Dict[str, Any]:
        return {"feature_id": self.feature_id, "feature_type": self.feature_type, "name": self.name, "suppressed": self.suppressed,
                "points": self.points, "hole_type": self.hole_type, "diameter": self.diameter, "depth": self.depth,
                "through": self.through, "cb_diameter": self.cb_diameter, "cb_depth": self.cb_depth,
                "cs_diameter": self.cs_diameter, "cs_angle": self.cs_angle, "tip": self.tip, "tip_angle": self.tip_angle,
                "chamfer": self.chamfer, "chamfer_angle": self.chamfer_angle,
                "chamfer_depth": self.chamfer_depth, "teardrop": self.teardrop}
