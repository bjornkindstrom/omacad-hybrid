"""
Omacad - Primitive Features (Box, Cylinder, Prism, Sphere) and SketchFeature
"""

import math

from typing import Dict, Any
import numpy as np
import manifold3d as m3d
from omacad.model.kernel import CadKernel
from omacad.model.sketch import Sketch
from omacad.model.features.base import Feature, Body
from omacad import applog


def _rect_cross_section(lx: float, wy: float, r: float, kind: str) -> m3d.CrossSection:
    """2D cross-section centered at (0, 0) of size lx x wy with corner fillet or chamfer `r`."""
    import math
    from omacad.model import quality
    hx, hy = lx / 2.0, wy / 2.0
    r = max(0.0, min(float(r), hx - 0.01, hy - 0.01))
    if r <= 1e-4:
        return m3d.CrossSection.square((lx, wy), center=True)
    if kind == "chamfer":
        pts = [
            (hx - r, -hy), (hx, -hy + r),
            (hx, hy - r), (hx - r, hy),
            (-hx + r, hy), (-hx, hy - r),
            (-hx, -hy + r), (-hx + r, -hy),
        ]
        return m3d.CrossSection([pts])
    n_arc = max(6, quality.circle_segments() // 4)
    pts = []
    corners = [
        (hx - r, -hy + r, -math.pi / 2.0, 0.0),
        (hx - r, hy - r, 0.0, math.pi / 2.0),
        (-hx + r, hy - r, math.pi / 2.0, math.pi),
        (-hx + r, -hy + r, math.pi, 1.5 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for k in range(n_arc + 1):
            a = a0 + (a1 - a0) * k / n_arc
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return m3d.CrossSection([pts])


def _rounded_box(lx: float, wy: float, hz: float, r: float, round_top: bool) -> m3d.Manifold:
    """Straight box with a rolling-ball round `r` on every bottom edge, the vertical corners and (if `round_top`)
    the top edges. Each corner gets a ball, and the hull of the balls is the box: the same shape as the Fillet
    tool gives, as a few thousand smooth triangles instead of a stack of slabs."""
    from omacad.model.kernel import CadKernel
    from omacad.model import quality
    seg = quality.sphere_segments()
    hx, hy = lx / 2.0 - r, wy / 2.0 - r
    parts = []
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            x, y = sx * hx, sy * hy
            parts.append(CadKernel.create_sphere(r, seg).translate((x, y, r)))
            if round_top:
                parts.append(CadKernel.create_sphere(r, seg).translate((x, y, hz - r)))
            else:
                parts.append(m3d.Manifold.cylinder(hz - r, r, r, circular_segments=seg).translate((x, y, r)))
    return m3d.Manifold.batch_hull(parts)


def _rounded_prism(lx: float, wy: float, hz: float, r: float, kind: str, round_top: bool = True, taper: float = 0.0) -> m3d.Manifold:
    """Prism centered in XY, z in [0, hz], with vertical corners and bottom (plus optionally top) edges rounded/chamfered."""
    import math
    from omacad.model import quality
    hx, hy = lx / 2.0, wy / 2.0
    max_r = min(hx - 0.02, hy - 0.02, hx-hz*taper-0.02, hy-hz*taper-0.02,
                (hz / 2.0 if round_top else hz) - 0.02)
    r = max(0.0, min(float(r), max_r))
    if r <= 1e-4:
        return m3d.Manifold.extrude(_rect_cross_section(lx, wy, 0.0, kind), hz,
                                   scale_top=((lx-2*hz*taper)/lx, (wy-2*hz*taper)/wy))
    if kind != "chamfer" and abs(taper) < 1e-12:
        return _rounded_box(lx, wy, hz, r, round_top)
    n_steps = 1 if kind == "chamfer" else max(6, quality.circle_segments() // 4)
    z_levels = [0.0]
    for k in range(1, n_steps + 1):
        if kind == "chamfer":
            z_levels.append(r * k / n_steps)
        else:
            theta = (math.pi / 2.0) * (1.0 - k / n_steps)
            z_levels.append(r * (1.0 - math.sin(theta)))
    if round_top:
        top_start = hz - r
        if top_start > z_levels[-1] + 1e-4:
            z_levels.append(top_start)
        for k in range(1, n_steps + 1):
            if kind == "chamfer":
                z_levels.append(hz - r * (1.0 - k / n_steps))
            else:
                theta = (math.pi / 2.0) * (k / n_steps)
                z_levels.append(hz - r * (1.0 - math.sin(theta)))
    else:
        if hz > z_levels[-1] + 1e-4:
            z_levels.append(hz)

    def inset_at(z: float) -> float:
        if z < r - 1e-6:
            dz = r - z
            return dz if kind == "chamfer" else (r - math.sqrt(max(0.0, r * r - dz * dz)))
        if round_top and z > hz - r + 1e-6:
            dz = z - (hz - r)
            return dz if kind == "chamfer" else (r - math.sqrt(max(0.0, r * r - dz * dz)))
        return 0.0

    # Build via convex hull of consecutive layer slabs for guaranteed watertight manifold
    slabs = []
    eps = 1e-3
    for i in range(len(z_levels) - 1):
        z0, z1 = z_levels[i], z_levels[i + 1]
        if z1 - z0 < 1e-6:
            continue
        ins0, ins1 = inset_at(z0), inset_at(z1)
        if abs(ins0 - ins1) < 1e-6 and abs(taper) < 1e-12:
            cs = _rect_cross_section(lx - 2 * ins0, wy - 2 * ins0, max(0.0, r - ins0), kind)
            slabs.append(m3d.Manifold.extrude(cs, z1 - z0).translate((0.0, 0.0, z0)))
        else:
            cs0 = _rect_cross_section(lx - 2 * ins0 - 2*z0*taper, wy - 2 * ins0 - 2*z0*taper, max(0.0, r - ins0), kind)
            cs1 = _rect_cross_section(lx - 2 * ins1 - 2*z1*taper, wy - 2 * ins1 - 2*z1*taper, max(0.0, r - ins1), kind)
            p0 = m3d.Manifold.extrude(cs0, eps).translate((0.0, 0.0, z0))
            p1 = m3d.Manifold.extrude(cs1, eps).translate((0.0, 0.0, z1 - eps))
            slabs.append((p0 + p1).hull())
    return m3d.Manifold.batch_boolean(slabs, m3d.OpType.Add) if len(slabs) > 1 else slabs[0]



def _tapered_primitive(feat, kind):
    """Inward draft from the bottom, with constant normal wall and floor thickness."""
    angle = feat.taper_angle
    if not math.isfinite(angle) or abs(angle) >= 89:
        raise ValueError("Taper angle must be between -89 and 89 degrees.")
    slope = math.tan(math.radians(angle))
    h = feat.height
    sizes = [feat.length/2, feat.width/2] if kind == "box" else [feat.radius]
    if min(min(sizes), min(size-h*slope for size in sizes)) <= 0.001:
        raise ValueError("Taper closes the top. Reduce the angle or height.")
    hollow = feat.wall_thickness > 1e-4

    def build(half_sizes, height, radius, rounding, top):
        if kind == "box":
            return _rounded_prism(2*half_sizes[0], 2*half_sizes[1], height, radius, rounding, top, taper=slope)
        return _rounded_cylinder(half_sizes[0], height, radius, rounding, top, taper=slope,
                                 sides=getattr(feat, "sides", 0))

    solid = build(sizes, h, feat.outer_round, feat.outer_round_kind, not hollow)
    if hollow:
        t = feat.wall_thickness
        if t >= h:
            raise ValueError("Shell thickness must be smaller than the height.")
        offset = t / math.cos(math.radians(angle))
        inner = [size-t*slope-offset for size in sizes]
        # Extend the cavity just beyond the top to guarantee a clean opening.
        cavity_h = h-t+0.001
        if min(min(inner), min(size-cavity_h*slope for size in inner)) <= 0.001:
            raise ValueError("Shell thickness and taper leave no opening. Reduce the thickness or angle.")
        cavity = build(inner, cavity_h, feat.inner_round, feat.inner_round_kind, False)
        solid -= cavity.translate((0., 0., t))
    return solid


def _lid_xy_mask_poly(x_min, x_max, y_half, r_back, r_front, kind_back="fillet", kind_front="fillet", n_seg=16):
    import numpy as np
    from shapely.geometry import Polygon, box as sbox
    rb = max(0.0, min(r_back, y_half - 0.1, (x_max - x_min) * 0.4))
    rf = max(0.0, min(r_front, y_half - 0.1, (x_max - x_min) * 0.4))
    if rb < 0.05 and rf < 0.05:
        return sbox(x_min, -y_half, x_max, y_half)
    pts = []
    if rf >= 0.05:
        if kind_front == "chamfer":
            pts.extend([(x_max - rf, y_half), (x_max, y_half - rf)])
            pts.extend([(x_max, -y_half + rf), (x_max - rf, -y_half)])
        else:
            for a in np.linspace(np.pi / 2, 0, n_seg):
                pts.append((x_max - rf + rf * np.cos(a), y_half - rf + rf * np.sin(a)))
            for a in np.linspace(0, -np.pi / 2, n_seg):
                pts.append((x_max - rf + rf * np.cos(a), -y_half + rf + rf * np.sin(a)))
    else:
        pts.extend([(x_max, y_half), (x_max, -y_half)])
    if rb >= 0.05:
        if kind_back == "chamfer":
            pts.extend([(x_min + rb, -y_half), (x_min, -y_half + rb)])
            pts.extend([(x_min, y_half - rb), (x_min + rb, y_half)])
        else:
            for a in np.linspace(-np.pi / 2, -np.pi, n_seg):
                pts.append((x_min + rb + rb * np.cos(a), -y_half + rb + rb * np.sin(a)))
            for a in np.linspace(np.pi, np.pi / 2, n_seg):
                pts.append((x_min + rb + rb * np.cos(a), y_half - rb + rb * np.sin(a)))
    else:
        pts.extend([(x_min, -y_half), (x_min, y_half)])
    return Polygon(pts)




def _placement_matrices(feature):
    """The 3x4 matrices build_solid applies after building round the origin: onto the picked plane, then the
    translation (same maths as BoxFeature.build_solid / CylinderFeature._place)."""
    mats = []
    if feature.plane_origin is not None and feature.plane_normal is not None:
        n = np.array(feature.plane_normal, dtype=float)
        n_len = float(np.linalg.norm(n))
        if n_len > 1e-12:
            n = n / n_len
            if feature.plane_u is not None and feature.plane_v is not None:
                u = np.array(feature.plane_u, dtype=float)
                u = u / max(float(np.linalg.norm(u)), 1e-12)
                v = np.array(feature.plane_v, dtype=float)
                v = v / max(float(np.linalg.norm(v)), 1e-12)
            else:
                hint = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
                u = hint - np.dot(hint, n) * n
                u /= np.linalg.norm(u)
                v = np.cross(n, u)
            mats.append(np.column_stack([u, v, n, np.array(feature.plane_origin, dtype=float)]).astype(float))
    if any(abs(x) > 1e-12 for x in feature.translation):
        m = np.eye(4)[:3]
        m[:, 3] = feature.translation
        mats.append(m)
    return mats


def _attach_brep(feature, body, shape, pre_shift) -> None:
    """B-rep version of a plain primitive (setting "brep_bodies"): placed exactly like the mesh. Keeps the mesh if
    the shape can't be built or doesn't match it."""
    from omacad.model import brep
    try:
        shape = brep.translate(shape, pre_shift)
        for m in _placement_matrices(feature):
            shape = brep.transform(shape, m)
        brep.attach(body, shape)
    except Exception as exc:
        applog.log("WARNING", f"{feature.name}: B-rep not built ({exc!r}); keeping the mesh")


class BoxFeature(Feature):
    def __init__(self, feature_id: str, name: str, length: float, width: float, height: float, center: Any = False,
                 plane_origin: Any = None, plane_normal: Any = None, plane_u: Any = None, plane_v: Any = None,
                 wall_thickness: float = 0.0, outer_round: float = 0.0, outer_round_kind: str = "fillet",
                 inner_round: float = 0.0, inner_round_kind: str = "fillet", taper_angle: float = 0.0,
                 translation: Any = None, lip_height: float = 0.0, lip_step: float = 0.0,
                 bottom_thickness: float = 0.0, honeycomb: bool = False, honeycomb_size: float = 4.0,
                 honeycomb_wall: float = 1.2, honeycomb_margin: float = 2.0, is_lid: bool = False,
                 clearance: float = 0.2, lid_top: float = 2.0, tab_size: float = 4.0, snap_size: float = 0.6,
                 slot_length: float = 0.0, slot_width: float = 0.0, lid_lock: bool = False):
        super().__init__(feature_id, "box", name)
        self.length = float(length)
        self.width = float(width)
        self.height = float(height)
        self.center = center  # True (full center), False (corner), or "bottom_center" / "center" / "corner"
        self.plane_origin = [float(x) for x in plane_origin] if plane_origin is not None else None
        self.plane_normal = [float(x) for x in plane_normal] if plane_normal is not None else None
        self.plane_u = [float(x) for x in plane_u] if plane_u is not None else None
        self.plane_v = [float(x) for x in plane_v] if plane_v is not None else None
        self.wall_thickness = float(wall_thickness)
        self.outer_round = float(outer_round)
        self.outer_round_kind = str(outer_round_kind or "fillet")
        self.inner_round = float(inner_round)
        self.inner_round_kind = str(inner_round_kind or "fillet")
        self.taper_angle = float(taper_angle)
        self.translation = [float(x) for x in ((0.0, 0.0, 0.0) if translation is None else translation)]
        self.lip_height = float(lip_height)
        self.lip_step = float(lip_step)
        self.bottom_thickness = float(bottom_thickness)
        self.honeycomb = bool(honeycomb)
        self.honeycomb_size = float(honeycomb_size)
        self.honeycomb_wall = float(honeycomb_wall)
        self.honeycomb_margin = float(honeycomb_margin)
        self.is_lid = bool(is_lid)
        self.clearance = float(clearance)
        self.lid_top = float(lid_top)
        self.tab_size = float(tab_size)
        self.snap_size = float(snap_size)
        self.slot_length = float(slot_length)  # lid finger slot, 0 = automatic
        self.slot_width = float(slot_width)
        self.lid_lock = bool(lid_lock)      # the lid snaps shut; off in files from before 0.9.9.80.362

    def _lid_back_chamfer(self) -> float:
        """Size of the lid's chamfered back corners; the box groove matches it (#161)."""
        r_out = self.outer_round
        return max(1.5, self.inner_round if (self.inner_round > 1e-4 and self.inner_round_kind == "chamfer") else min(2.0, max(1.5, r_out)))

    def build_solid(self) -> m3d.Manifold:
        is_centered = (self.center is True or self.center == "center")
        is_bottom = (self.center == "bottom_center")
        hollow = self.wall_thickness > 1e-4
        has_smart = hollow or self.outer_round > 1e-4 or self.inner_round > 1e-4

        if self.is_lid:
            # Cool small box slide lid (Björn, report 20261101-202026)
            # Sliding plate with side V-grooves matching the triangular wall rails,
            # corner filleting/chamfering matching the box corners,
            # compliant thumb slot
            from shapely.geometry import Polygon, box as sbox
            from omacad.model.features.base import region_cross_section

            t = min(self.wall_thickness if self.wall_thickness > 1e-4 else 2.0, min(self.length, self.width) * 0.45, self.height * 0.9)
            tb = self.bottom_thickness if self.bottom_thickness > 1e-4 else t
            c = self.clearance
            h_lip = self.lip_height if self.lip_height > 1e-4 else 2.2
            t_lid = self.lid_top if self.lid_top > 1e-4 else max(1.2, h_lip - c)
            r_out = self.outer_round
            r_in = self.inner_round if self.inner_round > 1e-4 else max(0.2, r_out - t)
            tab_sz = getattr(self, "tab_size", 4.0) or 4.0

            in_l = max(0.2, self.length - 2.0 * t)
            in_w = max(0.2, self.width - 2.0 * t)

            z_shelf = self.height - h_lip
            z_shelf = max(tb + 1.0, min(self.height - t_lid - 0.2, z_shelf))

            d_shelf = min(self.lip_step if self.lip_step > 1e-4 else 0.75, t * 0.5)
            d_triangle = min(d_shelf * 1.6, t * 0.7)

            h_step = min(0.20, t_lid * 0.15)
            h_tri = max(0.2, t_lid - 2.0 * h_step)
            z_peak = z_shelf + h_step + h_tri / 2.0

            y_shelf = in_w / 2.0 + d_shelf
            y_peak = y_shelf - d_triangle

            lid_z = z_shelf + c / 2.0
            y_shelf_lid = y_shelf - c
            y_peak_lid = y_peak - c / 2.0
            flat = d_triangle / (h_tri / 2.0)       # the rail's slope: on a thin lid so flat that the lid, lifted c/2, would rub on it
            y_low = y_shelf_lid if flat < 1.8 else y_shelf - (flat + 1.0) * c / 2.0

            poly_lid_yz = Polygon([
                (-y_shelf_lid, lid_z),
                (y_shelf_lid, lid_z),
                (y_low, lid_z + h_step),
                (y_peak_lid, z_peak),
                (y_shelf_lid, lid_z + h_step + h_tri),
                (y_shelf_lid, lid_z + t_lid),
                (-y_shelf_lid, lid_z + t_lid),
                (-y_shelf_lid, lid_z + h_step + h_tri),
                (-y_peak_lid, z_peak),
                (-y_low, lid_z + h_step),
            ])
            cs_lid_yz = region_cross_section(poly_lid_yz)
            x_back = -in_l / 2.0
            x_back_lid = x_back + c
            x_front_lid = self.length / 2.0 - c
            lid_len = max(0.2, x_front_lid - x_back_lid)
            lid_plate = m3d.Manifold.extrude(cs_lid_yz, lid_len).rotate((90, 0, 90)).translate((x_back_lid, 0.0, 0.0))

            # XY corner rounding/chamfer mask
            # The back corners are inserted first into the box. A lead-in chamfer
            # facilitates insertion into the tracks without catching (report 20261102-183235).
            r_back = self._lid_back_chamfer()
            kind_back = "chamfer"

            poly_xy_mask = _lid_xy_mask_poly(
                x_back_lid, x_front_lid, y_shelf_lid,
                r_back, r_out - c,
                kind_back, self.outer_round_kind,
            )
            cs_mask = region_cross_section(poly_xy_mask)
            lid_mask = m3d.Manifold.extrude(cs_mask, t_lid + 2.0).translate((0.0, 0.0, lid_z - 1.0))
            lid_plate = lid_plate ^ lid_mask

            # Thumb slot (compliant flexure)
            solid = lid_plate
            lock = None
            if self.lid_lock:
                from omacad.model.features.lid_lock import lid_lock
                lock = lid_lock(x_back, x_back_lid, lid_len, r_back, y_shelf, y_peak,
                                (z_shelf, z_shelf + h_step, z_peak, z_shelf + h_step + h_tri), lid_z + t_lid, c)
                if lock:
                    solid = solid - lock[1]
            if in_l > 12.0 and in_w > 8.0:
                user_w = float(getattr(self, "slot_width", 0.0) or 0.0)
                user_l = float(getattr(self, "slot_length", 0.0) or 0.0)
                slot_w = min(3.5, max(1.5, tab_sz * 0.75), in_l * 0.15)
                slot_l = min(max(6.0, tab_sz * 4.0), in_w * 0.65)
                if user_w > 1e-4:
                    slot_w = min(user_w, in_l * 0.5)
                if user_l > 1e-4:
                    slot_l = min(user_l, in_w - 2.0)
                slot_l = max(slot_l, slot_w)
                r_slot = min(slot_w / 2.0, 1.5)
                if user_w > 1e-4:
                    r_slot = slot_w / 2.0  # a requested slot is a full capsule
                bridge_len = max(2.5, min(8.0, in_l * 0.15))
                slot_x = self.length / 2.0 - t - slot_w - bridge_len
                hw = max(slot_w / 2.0 - r_slot, 1e-6)
                hl = max(slot_l / 2.0 - r_slot, 1e-6)
                slot_poly = sbox(slot_x - hw, -hl, slot_x + hw, hl).buffer(r_slot)
                cs_slot = region_cross_section(slot_poly)
                slot_cutter = m3d.Manifold.extrude(cs_slot, t_lid + 2.0).translate((0.0, 0.0, lid_z - 1.0))
                solid = solid - slot_cutter
            else:
                slot_poly = None

            if self.honeycomb:
                # Honeycomb in the lid too (report #155), kept clear of the thumb slot.
                try:
                    from shapely.ops import unary_union
                    from omacad.model.features.honeycomb import lattice, fit_cells
                    m_hc = max(self.honeycomb_margin, 1.5)
                    room = sbox(x_back_lid + m_hc, -(y_shelf_lid - m_hc), x_front_lid - m_hc, y_shelf_lid - m_hc)
                    if lock:            # whole tongues, and 1.5 mm beside their slits
                        x1, y1 = lock[2][0] + 1.5, lock[2][1] - 1.5
                        for side in (1.0, -1.0):
                            room = room.difference(sbox(x_back_lid - 1.0, min(side * y1, side * self.width), x1, max(side * y1, side * self.width)))
                    if slot_poly is not None:
                        room = room.difference(slot_poly.buffer(m_hc))
                    if not room.is_empty and room.area > self.honeycomb_size ** 2:
                        cells = fit_cells(lattice("hexagon", self.honeycomb_size, self.honeycomb_wall, 0.0, room.bounds, (0.0, 0.0)), room, False)
                        if cells:
                            cs = region_cross_section(unary_union(cells))
                            solid = solid - m3d.Manifold.extrude(cs, t_lid + 2.0).translate((0.0, 0.0, lid_z - 1.0))
                except Exception as exc:
                    applog.log("ERROR", f"Lid honeycomb: {exc}")

            if is_centered:
                solid = solid.translate((0.0, 0.0, -self.height / 2.0))
            elif not is_bottom:
                solid = solid.translate((self.length / 2.0, self.width / 2.0, 0.0))
        elif self.lip_height > 1e-4 and self.lip_step > 1e-4:
            # Cool small box with sliding lid rails (Björn, report 20261101-202026)
            # Outer box with rounded/chamfered corners, inner cavity,
            # triangular rails on side walls, lowered front sill, and solid back wall
            from shapely.geometry import Polygon
            from omacad.model.features.base import region_cross_section
            box_outer = _rounded_prism(self.length, self.width, self.height, self.outer_round, self.outer_round_kind, round_top=False)
            t = min(self.wall_thickness, min(self.length, self.width) * 0.45, self.height * 0.9)
            tb = self.bottom_thickness if self.bottom_thickness > 1e-4 else t
            c = self.clearance
            h_lip = self.lip_height if self.lip_height > 1e-4 else 2.2
            t_lid = self.lid_top if self.lid_top > 1e-4 else max(1.2, h_lip - c)
            r_in = self.inner_round if self.inner_round > 1e-4 else max(0.2, self.outer_round - t)

            in_l = max(0.2, self.length - 2.0 * t)
            in_w = max(0.2, self.width - 2.0 * t)

            z_shelf = self.height - h_lip
            z_shelf = max(tb + 1.0, min(self.height - t_lid - 0.2, z_shelf))

            d_shelf = min(self.lip_step if self.lip_step > 1e-4 else 0.75, t * 0.5)
            d_triangle = min(d_shelf * 1.6, t * 0.7)

            h_step = min(0.20, t_lid * 0.15)
            h_tri = max(0.2, t_lid - 2.0 * h_step)
            z_peak = z_shelf + h_step + h_tri / 2.0
            z_top_rail = z_shelf + h_step + h_tri

            y_shelf = in_w / 2.0 + d_shelf
            y_peak = y_shelf - d_triangle

            cavity = _rounded_prism(in_l, in_w, self.height - tb + 1.0, r_in, self.inner_round_kind, round_top=False).translate((0.0, 0.0, tb))

            poly_rail_cutter_yz = Polygon([
                (-y_shelf, z_shelf),
                (y_shelf, z_shelf),
                (y_shelf, z_shelf + h_step),
                (y_peak, z_peak),
                (y_shelf, z_top_rail),
                (y_shelf, self.height + 1.0),
                (-y_shelf, self.height + 1.0),
                (-y_shelf, z_top_rail),
                (-y_peak, z_peak),
                (-y_shelf, z_shelf + h_step),
            ])
            cs_channel = region_cross_section(poly_rail_cutter_yz)
            x_back = -in_l / 2.0
            x_front = self.length / 2.0 + 1.0
            channel_len = x_front - x_back
            channel_cutter = m3d.Manifold.extrude(cs_channel, channel_len).rotate((90, 0, 90)).translate((x_back, 0.0, 0.0))

            # The groove's back corners are chamfered like the lid's back corners, so the box
            # meets the lid with a chamfer - only up at lid level, not in the whole box (#161).
            d_ch = min(self._lid_back_chamfer() + c * (2.0 - math.sqrt(2.0)), y_shelf, channel_len * 0.4)
            ch_poly = Polygon([
                (x_back + d_ch, -y_shelf), (x_front, -y_shelf), (x_front, y_shelf),
                (x_back + d_ch, y_shelf), (x_back, y_shelf - d_ch), (x_back, -y_shelf + d_ch),
            ])
            ch_mask = m3d.Manifold.extrude(region_cross_section(ch_poly), self.height + 2.0).translate((0.0, 0.0, -1.0))
            channel_cutter = channel_cutter ^ ch_mask

            solid = box_outer - cavity - channel_cutter

            # The rails stop where the front wall starts: left running through the front
            # corners they poke out as a triangular stub (report 20261101-205314).
            r_front = min(r_in, t)
            x_clear = self.length / 2.0 - t - r_front
            front_clear = m3d.Manifold.cube((self.length / 2.0 + 1.0 - x_clear, 2.0 * y_shelf, self.height + 1.0 - z_shelf)).translate((x_clear, -y_shelf, z_shelf))
            solid = solid - front_clear
            if self.lid_lock:
                from omacad.model.features.lid_lock import lid_lock
                lock = lid_lock(x_back, x_back + c, max(0.2, self.length / 2.0 - c - (x_back + c)), self._lid_back_chamfer(), y_shelf, y_peak,
                                (z_shelf, z_shelf + h_step, z_peak, z_top_rail), z_shelf + c / 2.0 + t_lid, c)
                if lock:
                    solid = solid + lock[0]

            if self.honeycomb:
                try:
                    from shapely.geometry import box as sbox
                    from shapely.ops import unary_union
                    from omacad.model.features.honeycomb import lattice, fit_cells
                    margin = self.honeycomb_margin
                    room_l = in_l - 2.0 * margin
                    room_w = in_w - 2.0 * margin
                    if room_l > self.honeycomb_size and room_w > self.honeycomb_size:
                        room = sbox(-room_l / 2.0, -room_w / 2.0, room_l / 2.0, room_w / 2.0)
                        cells = fit_cells(lattice("hexagon", self.honeycomb_size, self.honeycomb_wall, 0.0, room.bounds, (0.0, 0.0)), room, False)
                        if cells:
                            cs = region_cross_section(unary_union(cells))
                            cutter = m3d.Manifold.extrude(cs, tb + 1.0).translate((0.0, 0.0, -0.5))
                            solid = solid - cutter
                except Exception as exc:
                    applog.log("ERROR", f"Box honeycomb floor: {exc}")

                # Honeycomb in the side walls and the back wall, below the lid groove (report #155)
                try:
                    from shapely.geometry import box as sbox
                    from shapely.ops import unary_union
                    from omacad.model.features.honeycomb import lattice, fit_cells
                    m_hc = max(self.honeycomb_margin, 1.5)
                    z0, z1 = tb + m_hc, z_shelf - m_hc
                    if z1 - z0 > self.honeycomb_size:
                        def cells_in(u0, u1):
                            room = sbox(u0, z0, u1, z1)
                            cells = fit_cells(lattice("hexagon", self.honeycomb_size, self.honeycomb_wall, 0.0, room.bounds, (0.0, 0.0)), room, False)
                            return region_cross_section(unary_union(cells)) if cells else None
                        x0, x1 = -in_l / 2.0 + m_hc, x_clear - m_hc
                        if x1 - x0 > self.honeycomb_size:
                            cs = cells_in(x0, x1)
                            if cs is not None:
                                span = self.width + 2.0
                                sides = m3d.Manifold.extrude(cs, span).rotate((90, 0, 0)).translate((0.0, span / 2.0, 0.0))
                                solid = solid - sides
                        y1 = in_w / 2.0 - m_hc
                        if 2.0 * y1 > self.honeycomb_size:
                            cs = cells_in(-y1, y1)
                            if cs is not None:
                                back = m3d.Manifold.extrude(cs, t + 2.0).rotate((90, 0, 90)).translate((-self.length / 2.0 - 1.0, 0.0, 0.0))
                                solid = solid - back
                except Exception as exc:
                    applog.log("ERROR", f"Box honeycomb walls: {exc}")

            if is_centered:
                solid = solid.translate((0.0, 0.0, -self.height / 2.0))
            elif not is_bottom:
                solid = solid.translate((self.length / 2.0, self.width / 2.0, 0.0))
        elif self.taper_angle != 0.0:
            solid = _tapered_primitive(self, "box")
            if is_centered:
                solid = solid.translate((0., 0., -self.height/2))
            elif not is_bottom:
                solid = solid.translate((self.length/2, self.width/2, 0.))
        elif not has_smart:
            solid = CadKernel.create_box(self.length, self.width, self.height, is_centered)
            if is_bottom:
                solid = solid.translate((-self.length / 2.0, -self.width / 2.0, 0.0))
        else:
            # Build in bottom-centered coordinates (XY centered, Z in 0..height), then shift to requested center mode
            solid = _rounded_prism(self.length, self.width, self.height, self.outer_round, self.outer_round_kind,
                                   round_top=not hollow)
            if hollow:
                t = min(self.wall_thickness, min(self.length, self.width) * 0.45, self.height * 0.9)
                tb = self.bottom_thickness if self.bottom_thickness > 1e-4 else t
                in_l = max(0.2, self.length - 2.0 * t)
                in_w = max(0.2, self.width - 2.0 * t)
                in_h = max(0.2, self.height - tb) + 1.0
                cavity = _rounded_prism(in_l, in_w, in_h, self.inner_round, self.inner_round_kind, round_top=False)
                solid = solid - cavity.translate((0.0, 0.0, tb))

                if self.honeycomb:
                    try:
                        from shapely.geometry import box as sbox
                        from shapely.ops import unary_union
                        from omacad.model.features.honeycomb import lattice, fit_cells
                        from omacad.model.features.base import region_cross_section
                        margin = self.honeycomb_margin
                        room_l = in_l - 2.0 * margin
                        room_w = in_w - 2.0 * margin
                        if room_l > self.honeycomb_size and room_w > self.honeycomb_size:
                            room = sbox(-room_l / 2.0, -room_w / 2.0, room_l / 2.0, room_w / 2.0)
                            cells = fit_cells(lattice("hexagon", self.honeycomb_size, self.honeycomb_wall, 0.0, room.bounds, (0.0, 0.0)), room, False)
                            if cells:
                                cs = region_cross_section(unary_union(cells))
                                cutter = m3d.Manifold.extrude(cs, tb + 1.0).translate((0.0, 0.0, -0.5))
                                solid = solid - cutter
                    except Exception as exc:
                        applog.log("ERROR", f"Box honeycomb floor: {exc}")

            if is_centered:
                solid = solid.translate((0.0, 0.0, -self.height / 2.0))
            elif not is_bottom:
                solid = solid.translate((self.length / 2.0, self.width / 2.0, 0.0))

        if self.plane_origin is not None and self.plane_normal is not None:
            n = np.array(self.plane_normal, dtype=float)
            n_len = float(np.linalg.norm(n))
            if n_len > 1e-12:
                n = n / n_len
                if self.plane_u is not None and self.plane_v is not None:
                    u = np.array(self.plane_u, dtype=float)
                    u = u / max(float(np.linalg.norm(u)), 1e-12)
                    v = np.array(self.plane_v, dtype=float)
                    v = v / max(float(np.linalg.norm(v)), 1e-12)
                else:
                    hint = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
                    u = hint - np.dot(hint, n) * n
                    u /= np.linalg.norm(u)
                    v = np.cross(n, u)
                mat = np.column_stack([u, v, n, np.array(self.plane_origin, dtype=float)]).astype(float)
                solid = solid.transform(mat)
        if any(abs(x) > 1e-12 for x in self.translation):
            solid = solid.translate(tuple(self.translation))
        return solid

    def _plain(self) -> bool:
        """No lid, lip, taper, wall or rounding: just a box (the only kind built as B-rep so far)."""
        has_smart = self.wall_thickness > 1e-4 or self.outer_round > 1e-4 or self.inner_round > 1e-4
        return (not self.is_lid and not (self.lip_height > 1e-4 and self.lip_step > 1e-4)
                and self.taper_angle == 0.0 and not has_smart)

    def execute(self, doc: Any) -> None:
        solid = self.build_solid()
        body = Body(body_id=f"body_{self.feature_id}", name=self.name, manifold=solid)
        if self.is_lid:
            body.is_lid = True
            doc.lids.add(body.body_id)
        from omacad.model import brep
        if brep.active() and type(self) is BoxFeature and self._plain():
            l, w, h = self.length, self.width, self.height
            if self.center is True or self.center == "center":
                shift = (-l / 2, -w / 2, -h / 2)
            elif self.center == "bottom_center":
                shift = (-l / 2, -w / 2, 0.0)
            else:
                shift = (0.0, 0.0, 0.0)
            _attach_brep(self, body, brep.box(l, w, h), shift)
        body.update_render_mesh()
        doc.bodies[body.body_id] = body

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "feature_type": self.feature_type,
            "name": self.name,
            "suppressed": self.suppressed,
            "length": self.length,
            "width": self.width,
            "height": self.height,
            "center": self.center,
            "plane_origin": self.plane_origin,
            "plane_normal": self.plane_normal,
            "plane_u": self.plane_u,
            "plane_v": self.plane_v,
            "translation": self.translation,
            "taper_angle": self.taper_angle,
            "wall_thickness": self.wall_thickness,
            "outer_round": self.outer_round,
            "outer_round_kind": self.outer_round_kind,
            "inner_round": self.inner_round,
            "inner_round_kind": self.inner_round_kind,
            "lip_height": self.lip_height,
            "lip_step": self.lip_step,
            "bottom_thickness": self.bottom_thickness,
            "honeycomb": self.honeycomb,
            "honeycomb_size": self.honeycomb_size,
            "honeycomb_wall": self.honeycomb_wall,
            "honeycomb_margin": self.honeycomb_margin,
            "is_lid": self.is_lid,
            "clearance": self.clearance,
            "lid_top": self.lid_top,
            "tab_size": getattr(self, "tab_size", 4.0),
            "snap_size": getattr(self, "snap_size", 0.6),
            "slot_length": getattr(self, "slot_length", 0.0),
            "slot_width": getattr(self, "slot_width", 0.0),
            "lid_lock": self.lid_lock,
        }


def _rounded_cylinder(radius: float, height: float, r: float, kind: str, round_top: bool = True, taper: float = 0.0,
                      sides: int = 0) -> m3d.Manifold:
    """Cylinder of `radius` and `height` (z in 0..height) with bottom (and optionally top) rim rounded/chamfered.
    `sides` >= 3 gives a regular prism instead (hexagon ...), `radius` being centre to flat and a flat facing +X:
    it is revolved with `sides` segments and scaled so every ring's flats sit at the profile's radius, so the wall,
    the rounds and the taper are measured square to the flats."""
    from omacad.model import quality
    if sides < 3:
        return _revolved_cylinder(radius, height, r, kind, round_top, taper, quality.circle_segments())
    k = 1.0 / math.cos(math.pi / sides)
    solid = _revolved_cylinder(radius, height, r, kind, round_top, taper, sides)
    return solid.rotate((0.0, 0.0, 180.0 / sides)).scale((k, k, 1.0))


def _revolved_cylinder(radius: float, height: float, r: float, kind: str, round_top: bool, taper: float,
                       segments: int) -> m3d.Manifold:
    from omacad.model import quality
    max_r = min(radius - 0.02, radius-height*taper-0.02,
                (height / 2.0 if round_top else height) - 0.02)
    r = max(0.0, min(float(r), max_r))
    if r <= 1e-4:
        return m3d.Manifold.cylinder(height, radius, radius-height*taper, circular_segments=segments)
    n_arc = 1 if kind == "chamfer" else max(6, quality.circle_segments() // 4)
    pts = [(0.0, 0.0), (radius - r, 0.0)]
    if kind == "chamfer":
        pts.append((radius, r))
    else:
        for k in range(1, n_arc + 1):
            a = -math.pi / 2.0 + (math.pi / 2.0) * k / n_arc
            pts.append((radius - r + r * math.cos(a), r + r * math.sin(a)))
    if round_top:
        if kind == "chamfer":
            pts.extend([(radius, height - r), (radius - r, height)])
        else:
            for k in range(n_arc + 1):
                a = (math.pi / 2.0) * k / n_arc
                pts.append((radius - r + r * math.cos(a), height - r + r * math.sin(a)))
    else:
        pts.append((radius, height))
    pts.append((0.0, height))
    pts = [(x-z*taper if x > 0 else 0., z) for x, z in pts]
    cs = m3d.CrossSection([pts])
    return m3d.Manifold.revolve(cs, circular_segments=segments)


class CylinderFeature(Feature):
    def __init__(self, feature_id: str, name: str, radius: float, height: float, center: Any = False,
                 plane_origin: Any = None, plane_normal: Any = None, plane_u: Any = None, plane_v: Any = None,
                 wall_thickness: float = 0.0, outer_round: float = 0.0, outer_round_kind: str = "fillet",
                 inner_round: float = 0.0, inner_round_kind: str = "fillet", taper_angle: float = 0.0,
                 translation: Any = None):
        super().__init__(feature_id, "cylinder", name)
        self.radius = float(radius)
        self.height = float(height)
        self.center = center  # True (full center), False / "bottom_center" (bottom centered on origin)
        self.plane_origin = [float(x) for x in plane_origin] if plane_origin is not None else None
        self.plane_normal = [float(x) for x in plane_normal] if plane_normal is not None else None
        self.plane_u = [float(x) for x in plane_u] if plane_u is not None else None
        self.plane_v = [float(x) for x in plane_v] if plane_v is not None else None
        self.wall_thickness = float(wall_thickness)
        self.outer_round = float(outer_round)
        self.outer_round_kind = str(outer_round_kind or "fillet")
        self.inner_round = float(inner_round)
        self.inner_round_kind = str(inner_round_kind or "fillet")
        self.taper_angle = float(taper_angle)
        self.translation = [float(x) for x in ((0.0, 0.0, 0.0) if translation is None else translation)]
        self.sides = 0  # round; PrismFeature sets 3+

    def build_solid(self) -> m3d.Manifold:
        is_centered = (self.center is True or self.center == "center")
        hollow = self.wall_thickness > 1e-4
        has_smart = hollow or self.outer_round > 1e-4 or self.inner_round > 1e-4

        if self.taper_angle != 0.0:
            solid = _tapered_primitive(self, "cylinder")
            if is_centered:
                solid = solid.translate((0., 0., -self.height/2))
        elif not has_smart and not self.sides:
            solid = CadKernel.create_cylinder(self.radius, self.height, center=is_centered)
        else:
            solid = _rounded_cylinder(self.radius, self.height, self.outer_round, self.outer_round_kind,
                                      round_top=not hollow, sides=self.sides)
            if hollow:
                t = min(self.wall_thickness, self.radius * 0.9, self.height * 0.9)
                in_r = max(0.1, self.radius - t)
                in_h = max(0.2, self.height - t) + 1.0
                cavity = _rounded_cylinder(in_r, in_h, self.inner_round, self.inner_round_kind, round_top=False,
                                           sides=self.sides)
                solid = solid - cavity.translate((0.0, 0.0, t))
            if is_centered:
                solid = solid.translate((0.0, 0.0, -self.height / 2.0))
        return self._place(solid)

    def _place(self, solid: m3d.Manifold) -> m3d.Manifold:
        """The solid built round the Z axis moved onto its plane (a picked face) and shifted by the translation."""
        if self.plane_origin is not None and self.plane_normal is not None:
            n = np.array(self.plane_normal, dtype=float)
            n_len = float(np.linalg.norm(n))
            if n_len > 1e-12:
                n = n / n_len
                if self.plane_u is not None and self.plane_v is not None:
                    u = np.array(self.plane_u, dtype=float)
                    u = u / max(float(np.linalg.norm(u)), 1e-12)
                    v = np.array(self.plane_v, dtype=float)
                    v = v / max(float(np.linalg.norm(v)), 1e-12)
                else:
                    hint = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
                    u = hint - np.dot(hint, n) * n
                    u /= np.linalg.norm(u)
                    v = np.cross(n, u)
                mat = np.column_stack([u, v, n, np.array(self.plane_origin, dtype=float)]).astype(float)
                solid = solid.transform(mat)
        if any(abs(x) > 1e-12 for x in self.translation):
            solid = solid.translate(tuple(self.translation))
        return solid

    def execute(self, doc: Any) -> None:
        solid = self.build_solid()
        body = Body(body_id=f"body_{self.feature_id}", name=self.name, manifold=solid)
        from omacad.model import brep
        plain = (self.taper_angle == 0.0 and not self.sides and self.wall_thickness <= 1e-4
                 and self.outer_round <= 1e-4 and self.inner_round <= 1e-4)
        if brep.active() and type(self) is CylinderFeature and plain:
            centred = self.center is True or self.center == "center"
            _attach_brep(self, body, brep.cylinder(self.radius, self.height),
                         (0.0, 0.0, -self.height / 2 if centred else 0.0))
        body.update_render_mesh()
        doc.bodies[body.body_id] = body

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "feature_type": self.feature_type,
            "name": self.name,
            "suppressed": self.suppressed,
            "radius": self.radius,
            "height": self.height,
            "center": self.center,
            "plane_origin": self.plane_origin,
            "plane_normal": self.plane_normal,
            "plane_u": self.plane_u,
            "plane_v": self.plane_v,
            "translation": self.translation,
            "taper_angle": self.taper_angle,
            "wall_thickness": self.wall_thickness,
            "outer_round": self.outer_round,
            "outer_round_kind": self.outer_round_kind,
            "inner_round": self.inner_round,
            "inner_round_kind": self.inner_round_kind,
        }



class ConeFeature(CylinderFeature):
    """A cone or frustum (Björn #46): bottom `radius`, `top_radius` (0 = a point) and height, placed like a Cylinder.
    Shell Wall hollows it with the wall square to the slanted side; the top stays open while there is room for it."""

    def __init__(self, feature_id: str, name: str, radius: float, height: float, center: Any = False,
                 top_radius: float = 0.0, **kw):
        kw.pop("taper_angle", None)
        super().__init__(feature_id, name, radius, height, center, **kw)
        self.feature_type = "cone"
        self.top_radius = max(0.0, float(top_radius))

    def build_solid(self) -> m3d.Manifold:
        r, rt, h = self.radius, self.top_radius, self.height
        if r <= 1e-6 or h <= 1e-6:
            raise ValueError("The cone needs a radius and a height.")
        from omacad.model import quality
        seg = quality.circle_segments()
        solid = m3d.Manifold.cylinder(h, r, rt, circular_segments=seg)
        t = self.wall_thickness
        if t > 1e-4:
            if t >= h or t >= r:
                raise ValueError("Shell wall must be thinner than the radius and the height.")
            slope = (r - rt) / h
            grow = t * math.sqrt(1.0 + slope * slope)        # wall square to the slanted side
            r_in = lambda z: r - z * slope - grow
            if r_in(t) <= 0.05:
                raise ValueError("Shell wall too thick for this cone.")
            if r_in(h) > 0.05:                                # open top, cut a hair past it
                cavity = m3d.Manifold.cylinder(h - t + 1e-3, r_in(t), r_in(h + 1e-3), circular_segments=seg)
            else:                                             # pointed: a closed hollow up to the inner tip
                tip = (r - grow) / slope
                cavity = m3d.Manifold.cylinder(tip - t, r_in(t), 0.0, circular_segments=seg)
            solid = solid - cavity.translate((0.0, 0.0, t))
        if self.center is True or self.center == "center":
            solid = solid.translate((0.0, 0.0, -h / 2.0))
        return self._place(solid)

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d["top_radius"] = self.top_radius
        return d


class PrismFeature(CylinderFeature):
    """A regular prism (hexagon by default) with every Cylinder option: shell, rounds, taper, placement.
    It is sized across flats; `radius` holds centre to flat, so the Cylinder maths measures to the flats."""

    def __init__(self, feature_id: str, name: str, across_flats: float, height: float, center: Any = False,
                 sides: int = 6, **kwargs):
        super().__init__(feature_id, name, float(across_flats) / 2.0, height, center, **kwargs)
        self.feature_type = "prism"
        self.sides = int(sides)
        if self.sides < 3:
            raise ValueError("A prism needs at least 3 sides.")

    @property
    def across_flats(self) -> float:
        return 2.0 * self.radius

    @across_flats.setter
    def across_flats(self, value: float) -> None:
        self.radius = float(value) / 2.0

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.pop("radius")
        d["across_flats"] = self.across_flats
        d["sides"] = self.sides
        return d

class SphereFeature(Feature):
    def __init__(self, feature_id: str, name: str, radius: float, center: Any = "center",
                 plane_origin: Any = None, plane_normal: Any = None, plane_u: Any = None, plane_v: Any = None,
                 wall_thickness: float = 0.0, translation: Any = None):
        super().__init__(feature_id, "sphere", name)
        self.radius = float(radius)
        self.center = center
        self.plane_origin = [float(x) for x in plane_origin] if plane_origin is not None else None
        self.plane_normal = [float(x) for x in plane_normal] if plane_normal is not None else None
        self.plane_u = [float(x) for x in plane_u] if plane_u is not None else None
        self.plane_v = [float(x) for x in plane_v] if plane_v is not None else None
        self.wall_thickness = float(wall_thickness)
        self.translation = [float(x) for x in ((0.0, 0.0, 0.0) if translation is None else translation)]

    def build_solid(self) -> m3d.Manifold:
        solid = CadKernel.create_sphere(self.radius)
        if self.wall_thickness > 1e-4:
            if self.wall_thickness >= self.radius - 0.1:
                raise ValueError(f"Shell Wall ({self.wall_thickness:g} mm) must be smaller than Radius ({self.radius:g} mm).")
            solid = solid - CadKernel.create_sphere(self.radius - self.wall_thickness)
        if self.center in ("bottom_center", "on_face", False):
            solid = solid.translate((0.0, 0.0, self.radius))
        return CylinderFeature._place(self, solid)

    def execute(self, doc: Any) -> None:
        solid = self.build_solid()
        body = Body(body_id=f"body_{self.feature_id}", name=self.name, manifold=solid)
        body.update_render_mesh()
        doc.bodies[body.body_id] = body

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "feature_id": self.feature_id,
            "feature_type": self.feature_type,
            "name": self.name,
            "suppressed": self.suppressed,
            "radius": self.radius,
            "center": self.center,
            "translation": self.translation,
        }
        if self.wall_thickness > 1e-4:
            d["wall_thickness"] = self.wall_thickness
        if self.plane_origin is not None:
            d["plane_origin"] = self.plane_origin
            d["plane_normal"] = self.plane_normal
            if self.plane_u is not None:
                d["plane_u"] = self.plane_u
            if self.plane_v is not None:
                d["plane_v"] = self.plane_v
        return d


class SketchFeature(Feature):
    def __init__(self, feature_id: str, name: str, sketch: Sketch, reference_bodies=None):
        super().__init__(feature_id, "sketch", name)
        self.sketch = sketch
        # Bodies whose face outlines close the profiles; None = every body built so far. A copied object's sketch
        # sees only the copies of what the original saw, not the original body lying in the same place (#108).
        self.reference_bodies = list(reference_bodies) if reference_bodies is not None else None

    def execute(self, doc: Any) -> None:
        # Register sketch in doc; face outlines of the bodies built so far close its profiles
        doc.refresh_sketch_references(self.sketch, self.reference_bodies)
        doc.sketches[self.sketch.sketch_id] = self.sketch

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "feature_type": self.feature_type,
            "name": self.name,
            "suppressed": self.suppressed,
            "sketch": self.sketch.to_dict(),
            **({"reference_bodies": self.reference_bodies} if self.reference_bodies is not None else {}),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SketchFeature":
        return super().from_dict(dict(data, sketch=Sketch.from_dict(data["sketch"])))
