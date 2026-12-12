"""A removable slip-over lid from the projected envelope of a body's end."""
import math
import numpy as np
import manifold3d as m3d
from shapely.geometry import Polygon
from omacad.model.features.base import Feature, Body


class LidFeature(Feature):
    PARAMS = ("clearance", "thickness", "overlap", "direction", "edge_kind", "edge_size",
              "grip", "grip_size", "grip_height")
    # Ways of holding the lid on when the part is turned upside down; all are on the lid only, so the source body
    # stays intact. They reach `grip_size` past the body's wall (interference) and flex the skirt.
    GRIPS = ("none", "barbs", "bead", "ribs")
    GRIP_START = 0.4   # land between the skirt's open edge and the grip, so the lid starts on squarely
    GRIP_STEP = 0.1    # height of one step of a sloped grip face (about one printed layer)
    GRIP_ROOT = 0.05   # grips reach this far into the skirt wall, so they fuse with it
    RIB_WIDTH = 1.0
    RIB_SPACING = 15.0
    DIRECTIONS = {"+Z": (0, 0, 1), "-Z": (0, 0, -1), "+X": (1, 0, 0),
                  "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0)}

    def __init__(self, feature_id, name, target_body_id, clearance=0.25,
                 thickness=2.0, overlap=5.0, direction="+Z", edge_kind="none", edge_size=0.5,
                 grip="none", grip_size=0.3, grip_height=2.0):
        super().__init__(feature_id, "lid", name)
        self.target_body_id = target_body_id
        self.clearance, self.thickness, self.overlap = map(float, (clearance, thickness, overlap))
        self.direction = direction
        self.edge_kind = edge_kind
        self.edge_size = float(edge_size)
        self.grip = grip
        self.grip_size, self.grip_height = float(grip_size), float(grip_height)

    def build(self, source):
        if (not all(math.isfinite(v) for v in (self.clearance, self.thickness, self.overlap))
                or self.clearance < 0 or self.thickness <= 0 or self.overlap <= 0):
            raise ValueError("Clearance must be nonnegative; thickness and overlap must be positive.")
        if self.direction not in self.DIRECTIONS:
            raise ValueError("Choose a valid lid direction.")
        if self.edge_kind not in ("none", "chamfer", "fillet"):
            raise ValueError("Choose None, Chamfer or Fillet for the top edge.")
        if not math.isfinite(self.edge_size) or self.edge_size < 0:
            raise ValueError("Edge size must be finite and nonnegative.")
        if self.edge_kind != "none" and not 0 < self.edge_size < self.thickness:
            raise ValueError("Edge size must be positive and smaller than the lid thickness.")
        if self.grip not in self.GRIPS:
            raise ValueError("Choose None, Barbs, Bead or Ribs for the grip.")
        if self.grip != "none" and not (math.isfinite(self.grip_size) and math.isfinite(self.grip_height)
                                         and self.grip_size > 0 and self.grip_height > 0):
            raise ValueError("Grip size and height must be positive.")
        n = np.array(self.DIRECTIONS[self.direction], dtype=float)
        u = np.cross((0, 1, 0) if abs(n[1]) < .9 else (1, 0, 0), n)
        v = np.cross(n, u)
        rotation = np.array([u, v, n])
        local = source.transform(np.column_stack((rotation, np.zeros(3))))
        bounds = local.bounding_box()
        if self.overlap >= bounds[5] - bounds[2]:
            raise ValueError("Overlap must be smaller than the body height in the lid direction.")
        bottom = bounds[5] - self.overlap
        band = local.trim_by_plane((0, 0, 1), bottom)
        # Project the entire overlap, not just one slice: tapered/curved walls must clear too.
        rings = band.project().to_polygons()
        profile = m3d.CrossSection()
        for ring in rings:
            poly = Polygon(ring)
            if poly.exterior.is_ccw:
                profile = profile + m3d.CrossSection([ring])
        if profile.is_empty() or len(profile.decompose()) != 1:
            raise ValueError("The selected end must have one connected outline. Choose another direction or overlap.")
        inside = profile.offset(self.clearance, m3d.JoinType.Miter)
        outside = profile.offset(self.clearance + self.thickness, m3d.JoinType.Miter)
        skirt = (outside - inside).extrude(self.overlap + self.clearance)
        roof = outside.extrude(self.thickness).translate((0, 0, self.overlap + self.clearance))
        lid = (skirt + roof).translate((0, 0, bottom))
        if self.edge_kind != "none":
            from omacad.model.faces import compute_planar_edges
            from omacad.model.kernel import CadKernel
            top = bounds[5] + self.clearance + self.thickness
            tools = []
            for edge in compute_planar_edges(lid):
                kind = getattr(edge, "kind", "line")
                if kind == "line":
                    points = np.array([edge.p0, edge.p1])
                elif kind == "circle":
                    if abs(edge.axis[2]) < .999:
                        continue
                    points = np.array([edge.center])
                elif kind == "loop":
                    points = np.asarray(edge.pts)
                else:
                    continue
                if edge.convex and np.allclose(points[:, 2], top, atol=1e-6, rtol=0):
                    tools.append(CadKernel.round_tool(edge, self.edge_size, self.edge_kind))
            if not tools:
                raise ValueError("Cannot finish this lid's top edge.")
            for tool in tools:
                if tool.is_empty():
                    raise ValueError("Cannot finish this lid's top edge at the requested size.")
                lid = lid - tool
        if self.grip != "none":
            lid = lid + self._grips(inside, bottom)
        if lid.is_empty() or lid.status() != m3d.Error.NoError or len(lid.decompose()) != 1:
            raise ValueError("Cannot create a connected lid with these dimensions.")
        return lid.transform(np.column_stack((rotation.T, np.zeros(3))))

    def grip_profile(self):
        """Inward reach (fraction of the full reach) of a grip, as (height from its start, fraction) points; up is
        toward the roof. Printed roof down, a face that grows going toward the open end is an overhang, so the
        faces toward the roof never rise steeper than 45 degrees (height >= reach)."""
        depth = self.clearance + self.grip_size
        if self.grip == "barbs":  # long lead-in from the open edge, short 45-degree catch toward the roof
            lead = max(self.grip_height - depth, depth)
            return [(0.0, 0.0), (lead, 1.0), (lead + depth, 0.0)]
        if self.grip == "bead":   # symmetric ridge
            half = max(self.grip_height / 2, depth)
            return [(0.0, 0.0), (half, 1.0), (2 * half, 0.0)]
        lead = max(self.grip_height, depth)  # ribs: lead-in, then full reach up to the roof
        return [(0.0, 0.0), (lead, 1.0), (self.overlap + self.clearance - self.GRIP_START, 1.0)]

    def _grips(self, inside, bottom):
        """The grip solid in the lid's local frame (open edge at `bottom`, roof up)."""
        depth = self.clearance + self.grip_size
        points = self.grip_profile()
        top = points[-1][0]
        if self.GRIP_START + top > self.overlap + self.clearance + 1e-9:
            raise ValueError(f"The grip needs {self.GRIP_START + top:.2f} mm of overlap. Make the overlap larger "
                             "or the grip lower.")
        heights, fractions = zip(*points)
        steps = max(4, math.ceil(top / self.GRIP_STEP))
        root = inside.offset(self.GRIP_ROOT, m3d.JoinType.Miter)
        layers, z = [], 0.0
        while z < top - 1e-9:
            # merge equal neighbouring steps (a rib's straight part becomes one extrusion)
            h = top / steps

            def step_reach(a):  # a step covers the profile over its height, so the peak reaches the full size
                return depth * max(float(np.interp(a, heights, fractions)),
                                   float(np.interp(min(a + h, top), heights, fractions)))
            reach = step_reach(z)
            end = z + h
            while end < top - 1e-9 and abs(step_reach(end) - reach) < 1e-9:
                end += h
            if reach > 1e-4:
                ring = root - inside.offset(-reach, m3d.JoinType.Miter)
                layers.append(ring.extrude(end - z).translate((0, 0, z)))
            z = end
        grips = m3d.Manifold.batch_boolean(layers, m3d.OpType.Add)
        mask = self._grip_mask(inside)
        if mask is not None:
            grips = grips ^ mask.extrude(top + 2).translate((0, 0, -1))
        if grips.is_empty():
            raise ValueError("The grip does not fit on this outline.")
        return grips.translate((0, 0, bottom + self.GRIP_START))

    def _grip_mask(self, inside):
        """Where along the outline the grips sit: barbs in the middle third of each side (short pieces flex more
        easily than a ring), ribs as narrow strips about every RIB_SPACING mm, the bead all the way round."""
        x0, y0, x1, y1 = inside.bounds()
        pad = self.thickness + self.GRIP_ROOT + 1
        if self.grip == "barbs":
            strips = [(x0 + (x1 - x0) / 3, x1 - (x1 - x0) / 3, True), (y0 + (y1 - y0) / 3, y1 - (y1 - y0) / 3, False)]
        elif self.grip == "ribs":
            strips = []
            for lo, hi, along_x in ((x0, x1, True), (y0, y1, False)):
                count = max(1, int((hi - lo) // self.RIB_SPACING))
                for i in range(count):
                    c = lo + (hi - lo) * (i + 1) / (count + 1)
                    strips.append((c - self.RIB_WIDTH / 2, c + self.RIB_WIDTH / 2, along_x))
        else:
            return None
        mask = m3d.CrossSection()
        for lo, hi, along_x in strips:
            if along_x:
                box = m3d.CrossSection.square((hi - lo, y1 - y0 + 2 * pad)).translate((lo, y0 - pad))
            else:
                box = m3d.CrossSection.square((x1 - x0 + 2 * pad, hi - lo)).translate((x0 - pad, lo))
            mask = mask + box
        return mask

    def execute(self, doc):
        if self.target_body_id not in doc.bodies:
            raise ValueError("The source body for this lid is missing.")
        body = Body("body_" + self.feature_id, self.name, self.build(doc.bodies[self.target_body_id].manifold))
        body.is_lid = True
        body.update_render_mesh()
        doc.bodies[body.body_id] = body

    def to_dict(self):
        return dict(feature_id=self.feature_id, feature_type=self.feature_type, name=self.name,
                    suppressed=self.suppressed, target_body_id=self.target_body_id,
                    **{key: getattr(self, key) for key in self.PARAMS})
