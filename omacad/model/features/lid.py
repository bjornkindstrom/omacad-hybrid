"""A removable slip-over lid from the projected envelope of a body's end."""
import math
import numpy as np
import manifold3d as m3d
from shapely.geometry import Polygon
from omacad.model.features.base import Feature, Body


class LidFeature(Feature):
    PARAMS = ("clearance", "thickness", "overlap", "direction", "edge_kind", "edge_size",
              "grip", "grip_size", "grip_height", "groove", "grip_count", "grip_length", "grip_points",
              "follow_edges")
    # Ways of holding the lid on when the part is turned upside down. They reach `grip_size` past the body's wall
    # and flex the skirt. With `groove`, a matching groove is cut into the source body (barbs and bead), so they
    # click in instead of only pressing on a smooth wall.
    GRIPS = ("none", "barbs", "bead", "ribs")
    GRIP_START = 0.4   # land between the skirt's open edge and the grip, so the lid starts on squarely
    GRIP_STEP = 0.1    # height of one step of a sloped grip face (about one printed layer)
    GRIP_ROOT = 0.05   # grips reach this far into the skirt wall, so they fuse with it
    FOLLOW_STEP = 0.1  # height of one step where the cavity follows a rounded or chamfered rim
    SKIN = 0.3         # wall that must be left behind a groove for a new lid: less than a line breaks
    RIB_WIDTH = 1.0
    RIB_SPACING = 15.0
    DIRECTIONS = {"+Z": (0, 0, 1), "-Z": (0, 0, -1), "+X": (1, 0, 0),
                  "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0)}

    def __init__(self, feature_id, name, target_body_id, clearance=0.25,
                 thickness=2.0, overlap=5.0, direction="+Z", edge_kind="none", edge_size=0.5,
                 grip="none", grip_size=0.3, grip_height=2.0, groove=False,
                 grip_count=0, grip_length=0.0, grip_points=(), follow_edges=False):
        super().__init__(feature_id, "lid", name)
        self.target_body_id = target_body_id
        self.clearance, self.thickness, self.overlap = map(float, (clearance, thickness, overlap))
        self.direction = direction
        self.edge_kind = edge_kind
        self.edge_size = float(edge_size)
        self.grip = grip
        self.grip_size, self.grip_height = float(grip_size), float(grip_height)
        self.groove = bool(groove)
        # 0 = automatic: barbs one per side a third of its length, ribs about every RIB_SPACING mm, RIB_WIDTH wide
        self.grip_count, self.grip_length = int(grip_count), float(grip_length)
        # world points clicked on the body: one grip at each, on the nearest place of the outline (replaces count)
        self.grip_points = [[float(c) for c in p] for p in grip_points]
        # the cavity hugs a filleted or chamfered rim (clearance kept) instead of leaving a gap over it
        self.follow_edges = bool(follow_edges)

    def build(self, source):
        """The lid alone; `parts` also gives the groove cut into the source."""
        return self.parts(source)[0]

    def checked(self, source):
        """(lid, where the grips go) for a preview, after making sure the groove (if any) can be cut into the
        source; the second solid is the groove when there is one, else the grips themselves."""
        lid, groove, grips = self.parts(source)
        if groove is not None:
            self.cut_groove(source, groove)
            self.cut_groove(source, self._deeper)
        return lid, (groove if groove is not None else grips)

    def parts(self, source):
        """(lid, groove tool or None, grips or None), all in world coordinates."""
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
        if self.grip_count < 0 or not math.isfinite(self.grip_length) or self.grip_length < 0:
            raise ValueError("Grip count and length cannot be negative.")
        n = np.array(self.DIRECTIONS[self.direction], dtype=float)
        u = np.cross((0, 1, 0) if abs(n[1]) < .9 else (1, 0, 0), n)
        v = np.cross(n, u)
        rotation = np.array([u, v, n])
        local = source.transform(np.column_stack((rotation, np.zeros(3))))
        self._local_points = [tuple((rotation @ np.asarray(p))[:2]) for p in self.grip_points]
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
        if self.follow_edges:
            fill = self._follow(local, inside, bottom, bounds[5])
            if fill is not None:
                lid = lid + fill
        if self.edge_kind != "none":
            from omacad.model.faces import compute_planar_edges
            from omacad.model.kernel import CadKernel
            # Planar edges come from float32 mesh vertices. Match their precision.
            top = float(np.float32(lid.bounding_box()[5]))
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
        groove = grips = deeper = None
        if self.grip != "none":
            grips = self._grips(inside, bottom)
            lid = lid + grips
            if self.cuts_groove():
                groove = self._groove(profile, inside, bottom)
                deeper = self._groove(profile, inside, bottom, self.SKIN)
        if lid.is_empty() or lid.status() != m3d.Error.NoError or len(lid.decompose()) != 1:
            raise ValueError("Cannot create a connected lid with these dimensions.")
        back = np.column_stack((rotation.T, np.zeros(3)))
        world = lambda solid: solid.transform(back) if solid is not None else None
        self._deeper = world(deeper)            # the groove with SKIN more, for `checked`
        return world(lid), world(groove), world(grips)

    @staticmethod
    def _outline(solid):
        """The filled outline of `solid` seen along the lid direction (holes closed)."""
        out = m3d.CrossSection()
        for ring in solid.project().to_polygons():
            if Polygon(ring).exterior.is_ccw:
                out = out + m3d.CrossSection([ring])
        return out

    def _follow(self, local, inside, bottom, top):
        """Material that fills the cavity over a rounded or chamfered rim, lofted smoothly down from the roof so the
        cavity wall is continuous instead of terraced. Each section keeps the clearance from everything of the body
        above `z - clearance`, so the lid still slides straight on; stops where the body's outline is full."""
        c, band = self.clearance, local.trim_by_plane((0, 0, 1), bottom)
        cache = {}

        def section_at(zk):
            if zk not in cache:
                cs = self._outline(band.trim_by_plane((0, 0, 1), min(zk - c, top - 1e-5))).offset(
                    c, m3d.JoinType.Miter)
                cache[zk] = (cs, [p for p in cs.to_polygons() if Polygon(p).area > 1e-6])
            return cache[zk]

        zs, z = [top + c], top + c
        while True:
            cs, polys = section_at(z)
            if not polys or (inside - cs).area() < 1e-5 or z <= bottom + 1e-9:
                break
            z = max(bottom, z - self.FOLLOW_STEP / 2)
            zs.append(z)
        for _ in range(4):   # subdivide where a rounded rim turns horizontally near its top
            refined = [zs[0]]
            for za, zb in zip(zs, zs[1:]):
                csa, _ = section_at(za)
                csb, _ = section_at(zb)
                if za - zb > 0.005 and not csa.is_empty() and not csb.is_empty():
                    if max(abs(a - b) for a, b in zip(csa.bounds(), csb.bounds())) > self.FOLLOW_STEP / 2:
                        refined.append(0.5 * (za + zb))
                refined.append(zb)
            if len(refined) == len(zs):
                break
            zs = refined
        sections = [(zk, *section_at(zk)) for zk in zs if section_at(zk)[1]]
        if len(sections) < 2 or (inside - sections[0][1]).area() < 1e-5:
            return None
        from omacad.model.sweep_geometry import loft_solid
        outer = inside.offset(self.GRIP_ROOT, m3d.JoinType.Miter)
        parts, i, eps = [], 0, 1e-4
        while i < len(sections) - 1:
            if len(sections[i][2]) == 1 and len(sections[i + 1][2]) == 1:
                j = i + 1
                while j + 1 < len(sections) and len(sections[j + 1][2]) == 1:
                    j += 1
                span = sections[i:j + 1]
                counts = [len(p[0]) for _, _, p in span]
                n_pts = counts[0] if len(set(counts)) == 1 else max(128, max(counts))
                rings = [np.column_stack((p[0], np.full(len(p[0]), zk))) for zk, _, p in span]
                z_hi, z_lo = span[0][0], span[-1][0]
                if i == 0:
                    rings = [np.column_stack((span[0][2][0], np.full(len(span[0][2][0]), z_hi + 2 * self.GRIP_ROOT)))] + rings
                else:
                    rings[0][:, 2] += 2 * eps
                rings[-1][:, 2] -= 2 * eps
                cav = loft_solid(rings, [span[0][2][0], span[-1][2][0]], n=n_pts)
                if not cav.is_empty() and cav.status() == m3d.Error.NoError:
                    top_pad = self.GRIP_ROOT if i == 0 else eps
                    parts.append(outer.extrude(z_hi - z_lo + top_pad).translate((0, 0, z_lo)) - cav)
                    i = j
                    continue
            fill = outer - sections[i + 1][1]
            if fill.area() > 1e-6:
                top_pad = self.GRIP_ROOT if i == 0 else eps
                parts.append(fill.extrude(sections[i][0] - sections[i + 1][0] + top_pad).translate((0, 0, sections[i + 1][0])))
            i += 1
        return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add) if parts else None

    def cuts_groove(self):
        # ribs run straight up to the roof: a groove for them would be a channel that holds nothing
        return self.groove and self.grip in ("barbs", "bead")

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

    def groove_profile(self):
        """How deep the groove reaches into the body's wall, as (height from the grip's start, mm) points: the
        grip's own profile grown by the fit clearance all round. Below the grip's peak the groove keeps its full
        depth (a flat floor); above it, it follows the grip's face toward the roof, which is at most 45 degrees, so
        the groove's ceiling prints without support with the body standing on its base."""
        c = self.clearance
        depth = c + self.grip_size
        points = self.grip_profile()
        peak = next(i for i, (_, f) in enumerate(points) if f == 1.0)
        full = self.grip_size + c
        out = [(-c, full), (points[peak][0] + c, full)]
        out += [(z + c, depth * f) for z, f in points[peak + 1:]]
        return out

    def _staircase(self, outline, points, root):
        """A smooth mitered ring reaching `reach(z)` mm inward from `outline` (and `root` mm outward, to fuse with the
        wall it stands on), swept continuously along each outline segment instead of terraced steps."""
        z0, top = points[0][0], points[-1][0]
        max_r = max(r for _, r in points)
        if max_r <= 1e-6 or top - z0 <= 1e-9:
            return m3d.Manifold()
        poly = [(-root, top), (-root, z0)] + [(r, z) for z, r in points]
        clean = []
        for p in poly:
            if not clean or math.hypot(p[0] - clean[-1][0], p[1] - clean[-1][1]) > 1e-9:
                clean.append(p)
        if len(clean) > 1 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) <= 1e-9:
            clean.pop()
        if len(clean) < 3:
            return m3d.Manifold()
        sec = m3d.CrossSection([clean])
        max_u = max(root, max_r)
        eps = 1e-5

        def trim_unit(solid, normal, offset):
            n = np.asarray(normal, dtype=float)
            ln = float(np.linalg.norm(n))
            return solid.trim_by_plane(tuple(n / ln), float(offset) / ln)

        pieces = []
        for ring in outline.to_polygons():
            pts = np.asarray(ring, dtype=float)
            d_all = np.roll(pts, -1, axis=0) - pts
            pts = pts[np.hypot(d_all[:, 0], d_all[:, 1]) > 1e-9]
            m = len(pts)
            if m < 3:
                continue
            tangents, lengths = [], []
            for i in range(m):
                d = pts[(i + 1) % m] - pts[i]
                L = float(np.hypot(d[0], d[1]))
                tangents.append(d / L)
                lengths.append(L)
            normals = [np.array([-t[1], t[0]]) for t in tangents]
            for i in range(m):
                n_prev, n_cur, n_next = normals[i - 1], normals[i], normals[(i + 1) % m]
                t_cur, L = tangents[i], lengths[i]
                k0 = float(np.dot(n_prev, t_cur)) / max(1.0 + float(np.dot(n_prev, n_cur)), 0.25)
                k1 = float(np.dot(n_next, t_cur)) / max(1.0 + float(np.dot(n_cur, n_next)), 0.25)
                pad0, pad1 = abs(k0) * max_u + 0.1, abs(k1) * max_u + 0.1
                prism = sec.extrude(L + pad0 + pad1).translate((0.0, 0.0, -pad0))
                prism = trim_unit(prism, (-k0, 0.0, 1.0), -eps)
                prism = trim_unit(prism, (k1, 0.0, -1.0), -L - eps)
                if not prism.is_empty():
                    a = pts[i]
                    pieces.append(prism.transform(np.array([
                        [n_cur[0], 0.0, t_cur[0], a[0]],
                        [n_cur[1], 0.0, t_cur[1], a[1]],
                        [0.0, 1.0, 0.0, 0.0],
                    ])))
        if not pieces:
            return m3d.Manifold()
        out = m3d.Manifold.batch_boolean(pieces, m3d.OpType.Add)
        outer = outline.offset(root, m3d.JoinType.Miter)
        inner = outline.offset(-max_r, m3d.JoinType.Miter)
        return out ^ (outer - inner).extrude(top - z0 + 0.2).translate((0, 0, z0 - 0.1))

    def _masked(self, solid, inside, widen, z0, z1):
        mask = self._grip_mask(inside, widen)
        if mask is not None:
            solid = solid ^ mask.extrude(z1 - z0 + 2).translate((0, 0, z0 - 1))
        return solid

    def _grips(self, inside, bottom):
        """The grip solid in the lid's local frame (open edge at `bottom`, roof up)."""
        depth = self.clearance + self.grip_size
        points = self.grip_profile()
        top = points[-1][0]
        if self.GRIP_START + top > self.overlap + self.clearance + 1e-9:
            raise ValueError(f"The grip needs {self.GRIP_START + top:.2f} mm of overlap. Make the overlap larger "
                             "or the grip lower.")
        grips = self._staircase(inside, [(z, depth * f) for z, f in points], self.GRIP_ROOT)
        grips = self._masked(grips, inside, 0.0, 0.0, top)
        if grips.is_empty():
            raise ValueError("The grip does not fit on this outline.")
        return grips.translate((0, 0, bottom + self.GRIP_START))

    def _groove(self, profile, inside, bottom, deeper=0.0):
        """The groove tool in the lid's local frame: the body's wall is at `profile`."""
        points = [(z, r + deeper) for z, r in self.groove_profile()]
        tool = self._staircase(profile, points, self.clearance + self.GRIP_ROOT)
        tool = self._masked(tool, inside, self.clearance, points[0][0], points[-1][0])
        return tool.translate((0, 0, bottom + self.GRIP_START))

    def cut_groove(self, source, groove):
        """The source body with the groove cut in; refuses a groove that would break through its wall."""
        result = source - groove
        if (result.status() != m3d.Error.NoError or len(result.decompose()) != len(source.decompose())
                or result.genus() != source.genus()):
            raise ValueError(f"The body's wall is too thin for a {self.grip_size + self.clearance:.2f} mm deep "
                             "groove. Make the grip smaller or turn the groove off.")
        return result

    def _grip_mask(self, inside, widen=0.0):
        """Where along the outline the grips sit (None = all round, the bead). Clicked points: one grip on the
        outline nearest each. Otherwise `grip_count` per side, evenly spaced, as strips through the outline (a
        rectangle gets them in matching places on opposite sides): barbs short pieces (they flex more easily than
        a ring), ribs narrow. `widen` lengthens each at both ends (the groove, by the clearance)."""
        if self.grip == "bead":
            return None
        x0, y0, x1, y1 = inside.bounds()
        if self._local_points:
            return self._point_mask(inside, widen, min(x1 - x0, y1 - y0))
        pad = self.thickness + self.GRIP_ROOT + 1
        strips = []
        for lo, hi, along_x in ((x0, x1, True), (y0, y1, False)):
            side = hi - lo
            if self.grip == "barbs":
                count = self.grip_count or 1
                length = self.grip_length or side / (2 * count + 1)
            else:
                count = self.grip_count or max(1, int(side // self.RIB_SPACING))
                length = self.grip_length or self.RIB_WIDTH
            for i in range(count):
                c = lo + side * (i + 1) / (count + 1)
                strips.append((c - length / 2 - widen, c + length / 2 + widen, along_x))
        mask = m3d.CrossSection()
        for lo, hi, along_x in strips:
            if along_x:
                box = m3d.CrossSection.square((hi - lo, y1 - y0 + 2 * pad)).translate((lo, y0 - pad))
            else:
                box = m3d.CrossSection.square((x1 - x0 + 2 * pad, hi - lo)).translate((x0 - pad, lo))
            mask = mask + box
        return mask

    def _point_mask(self, inside, widen, short_side):
        """A disc around the outline point nearest each clicked point; its chord across the thin grip ring is about
        the grip's length on a side of any direction."""
        from shapely.geometry import Point
        from shapely.ops import unary_union
        outline = unary_union([Polygon(r) for r in inside.to_polygons()]).boundary
        length = self.grip_length or (short_side / 3 if self.grip == "barbs" else self.RIB_WIDTH)
        mask = m3d.CrossSection()
        for x, y in self._local_points:
            near = outline.interpolate(outline.project(Point(x, y)))
            mask = mask + m3d.CrossSection.circle(length / 2 + widen, 48).translate((near.x, near.y))
        return mask

    def execute(self, doc):
        if self.target_body_id not in doc.bodies:
            raise ValueError("The source body for this lid is missing.")
        source = doc.bodies[self.target_body_id]
        lid, groove, _ = self.parts(source.manifold)
        if groove is not None:   # checked before anything changes, so a refused groove leaves the body whole
            grooved = self.cut_groove(source.manifold, groove)
            source.manifold = grooved
            source.update_render_mesh()
        body = Body("body_" + self.feature_id, self.name, lid)
        body.is_lid = True
        body.update_render_mesh()
        doc.bodies[body.body_id] = body

    def to_dict(self):
        return dict(feature_id=self.feature_id, feature_type=self.feature_type, name=self.name,
                    suppressed=self.suppressed, target_body_id=self.target_body_id,
                    **{key: getattr(self, key) for key in self.PARAMS})
