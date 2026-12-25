"""QPainter 2D overlay mixin for Viewport3D: dimensions, HUD, ViewCube, measurements."""

import math
from typing import Tuple
import numpy as np
from omacad.ui.viewport import camera_ease
from PySide6.QtCore import Qt, QPoint, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QPolygonF
from omacad.ui import theme, theme_icons
from omacad.ui.theme import qcolor
from omacad.ui import dyn_input
from omacad.ui.viewport.body_dims import draw_body_dimensions
from omacad.model.sketch import SketchCircle, SketchArc

SEEN_DEG = 30.0              # turn_to leaves the view alone when the side is seen this well


class OverlayMixin:
    """Mixin providing 2D QPainter overlays (dimensions, badges, HUD) for Viewport3D."""

    def _draw_curve_centres(self, painter, sketch):
        """A small hollow centre point on every circle and arc of the active sketch, so the centre can be seen,
        snapped to and dimensioned (#225). Construction curves get a dimmer dot."""
        plane = sketch.plane
        for ent in sketch.entities:
            centre = None
            if isinstance(ent, SketchCircle) or getattr(ent, "entity_type", "") == "ellipse":
                centre = ent.center
            elif isinstance(ent, SketchArc):
                params = ent.get_circle_params()
                centre = params[0] if params else None
            if centre is None:
                continue
            scr = self.world_to_screen(plane.uv_to_world(float(centre[0]), float(centre[1])))
            if not scr:
                continue
            selected = ent.entity_id in getattr(self, "selected_entities", ())
            ring = qcolor(56, 189, 248) if selected else qcolor(120, 128, 140, 150 if ent.is_construction else 235)
            painter.setPen(QPen(ring, 1.4))
            painter.setBrush(QBrush(qcolor(255, 255, 255, 235)))
            painter.drawEllipse(QPointF(*scr), 3.2, 3.2)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def sketch_open_ends(self, sketch):
        """Loose ends of the open sketch's almost-closed chains (`sketch_gaps.open_ends`), recomputed when the
        sketch re-solves its profiles (a new list each time its geometry changes) or gains or loses elements."""
        from omacad.model.sketch_gaps import open_ends
        key = (sketch, sketch.profiles, len(sketch.entities))
        cached = getattr(self, "_open_ends_cache", None)
        if cached is not None and cached[0][0] is key[0] and cached[0][1] is key[1] and cached[0][2] == key[2]:
            return cached[1]
        ends = open_ends(sketch)
        self._open_ends_cache = (key, ends)
        return ends

    def _draw_open_ends(self, painter, sketch):
        """A red ring on every loose end of a chain that almost closes: that gap keeps the profile from forming."""
        ends = self.sketch_open_ends(sketch)
        if not ends:
            return
        plane = sketch.plane
        painter.setBrush(QBrush(qcolor(239, 68, 68, 60)))
        painter.setPen(QPen(qcolor(239, 68, 68, 235), 1.6))
        active = getattr(self, "_gap_index", -1) if getattr(self, "_gap_key", None) == (sketch.sketch_id, tuple(ends)) else -1
        for index, (u, v) in enumerate(ends):
            scr = self.world_to_screen(plane.uv_to_world(float(u), float(v)))
            if scr:
                radius = 9.0 if index == active else 5.0
                painter.drawEllipse(QPointF(*scr), radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_link_badges(self, painter: QPainter):
        """A small chain-link chip above every linked object's body: blue when it follows its original, grey when it
        is frozen at an older step of it."""
        links = {}
        for f in self.doc.timeline.features:
            if f.feature_type == "branch" and not f.suppressed and not f.error:
                links["body_" + f.feature_id] = getattr(f, "follow", True) is not False
        if not links:
            return
        painter.save()
        for bid, follows in links.items():
            body = self.doc.bodies.get(bid)
            mesh = body.render_mesh if body is not None else None
            if not body or not body.visible or mesh is None or len(mesh.vertices) == 0:
                continue
            lo, hi = np.asarray(mesh.bounds_min, float), np.asarray(mesh.bounds_max, float)
            top = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, hi[2]])
            scr = self.world_to_screen(top)
            if scr is None:
                continue
            cx, cy = scr[0], scr[1] - 16
            accent = qcolor(40, 170, 255) if follows else QColor(150, 150, 150)
            painter.setPen(QPen(accent, 1.4))
            painter.setBrush(QColor(20, 24, 30, 200))
            painter.drawRoundedRect(QRectF(cx - 13, cy - 9, 26, 18), 9, 9)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(accent, 1.8))
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(-35)
            painter.drawRoundedRect(QRectF(-8, -2.6, 9, 5.2), 2.6, 2.6)   # two interlocked chain links
            painter.drawRoundedRect(QRectF(-1, -2.6, 9, 5.2), 2.6, 2.6)
            painter.restore()
        painter.restore()

    def _draw_plane_labels(self, painter: QPainter):
        """Each shown plane's name, small, in the corner of the plane that is lowest-right on screen, so it reads
        from wherever the camera looks."""
        painter.save()
        font = QFont(painter.font())
        font.setPixelSize(11)
        painter.setFont(font)
        fm = painter.fontMetrics()
        for key, name, corners, (r, g, b) in self._plane_quads():
            pts = [self.world_to_screen(np.asarray(c, dtype=float)) for c in corners]
            if any(p is None for p in pts):
                continue
            pts = np.array(pts, dtype=float)
            area = 0.5 * abs(float(np.dot(pts[:, 0], np.roll(pts[:, 1], 1)) - np.dot(pts[:, 1], np.roll(pts[:, 0], 1))))
            tw, th = fm.horizontalAdvance(name), fm.height()
            if area < 4.0 * tw * th:            # seen edge-on or tiny: no room for a label
                continue
            # the corner lowest-right on screen; an origin plane skips its corner at the origin, which all three share
            cand = pts[1:] if key[0] == "origin" else pts
            corner = cand[int(np.argmax(cand[:, 0] + cand[:, 1]))]
            inner = corner + 0.22 * (pts.mean(axis=0) - corner)      # inside its own plane, clear of shared edges
            hovered = self.hover_plane == key
            painter.setPen(QColor(int(r * 255), int(g * 255), int(b * 255), 235 if hovered else 150))
            painter.drawText(QRectF(inner[0] - tw - 4, inner[1] - th - 2, tw + 4, th),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, name)
        painter.restore()

    def place_label(self, rect: QRectF, register: bool = True, movable: bool = True) -> QRectF:
        """Hint boxes must not cover each other (#222). Returns `rect`, or the nearest of a few nudged positions
        (above, below, right, left, then further out) that overlaps no box placed earlier this frame, and
        remembers the result. Anchored boxes (relation badges) pass movable=False and are only remembered."""
        taken = getattr(self, "_label_rects", None)
        if taken is None:
            taken = self._label_rects = []
        out = QRectF(rect)
        if movable and taken:
            w, h = rect.width() + 4, rect.height() + 4
            steps = [(0, 0), (0, -h), (0, h), (w, 0), (-w, 0), (w, -h), (-w, -h), (w, h), (-w, h),
                     (0, -2 * h), (0, 2 * h), (2 * w, 0), (-2 * w, 0)]
            for dx, dy in steps:
                cand = rect.translated(dx, dy)
                grown = cand.adjusted(-2, -2, 2, 2)
                if not any(grown.intersects(t) for t in taken):
                    out = cand
                    break
        if register:
            taken.append(QRectF(out))
        return out

    def draw_painter_overlays(self, painter: QPainter):
        """Draws ViewCube, sketch status banner, and HUD controls."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._label_rects = []          # hint boxes placed this frame (place_label)
        if getattr(self, "hole_place_plane", None) is not None:
            self._draw_hole_measure_guides(painter)
            painter.save()
            painter.setPen(QPen(QColor(40, 170, 255, 210), 1.5))
            painter.setBrush(QColor(40, 170, 255, 150))
            marks = []
            for pt in getattr(self, "hole_place_points", []):
                if isinstance(pt, dict) and "origin" in pt:
                    marks.append(pt["origin"])
                else:
                    marks.append(pt)
            # Use effective resolved hole preview point if available so preview follows typed dimensions
            hover_effective = getattr(self, "_hole_last_effective_world", getattr(self, "hole_place_hover", None))
            if hover_effective is not None:
                marks.append(hover_effective)
            for point in marks:
                screen = self.world_to_screen(np.asarray(point, dtype=float))
                if screen is not None:
                    painter.drawEllipse(QPointF(float(screen[0]), float(screen[1])), 5.0, 5.0)
            painter.restore()
        w = self.width()
        h = self.height()

        self._draw_plane_labels(painter)
        self._draw_link_badges(painter)
        # 1. ViewCube
        eased = self.camera_ease.current(self) if hasattr(self, "camera_ease") else None
        az, el = (eased[2], eased[3]) if eased else (self.azimuth, self.elevation)
        self.viewcube.draw(painter, w, h, az, el)       # turns with the gliding camera
        if self.rotate_handles.drag is None:
            draw_body_dimensions(self, painter)
        self.rotate_handles.draw(painter)
        self._draw_measure(painter)
        self._draw_handle_value(painter)
        self._draw_point_pick(painter)
        self._draw_orbit_pivot(painter)
        if self.primitive_handles:
            self.primitive_handles.draw(painter)

        if self.doc.active_sketch and self.sketch_tool == "FILLET" and self.fillet_picked:
            for pick in self.fillet_picked:
                pt = pick[0]
                scr = self.world_to_screen(self.doc.active_sketch.plane.uv_to_world(*pt))
                if scr:
                    painter.setPen(QPen(QColor(255, 255, 255), 2))
                    painter.setBrush(QColor(255, 120, 30, 230))
                    painter.drawEllipse(QPointF(*scr), 7.0, 7.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)

        # Fillet hover corner marker and arrow
        if self.doc.active_sketch and self.sketch_tool in ("FILLET", "CHAMFER") and self.fillet_hover_corner:
            pt, la, lb = self.fillet_hover_corner
            scr = self.world_to_screen(self.doc.active_sketch.plane.uv_to_world(*pt))
            if scr:
                painter.setPen(QPen(QColor(255, 170, 60), 2))
                painter.setBrush(QColor(255, 170, 60, 160))
                painter.drawEllipse(QPointF(*scr), 6.0, 6.0)
                painter.setBrush(Qt.BrushStyle.NoBrush)

                # Bisector arrow pointing into the corner
                try:
                    from omacad.model.sketch_fillet_curves import end_tangent, ends

                    def line_dir(ent):
                        end = min(ends(ent), key=lambda e: math.hypot(e[1][0] - pt[0], e[1][1] - pt[1]))[0]
                        d = end_tangent(ent, end, pt)
                        return d if d is not None else np.array([1.0, 0.0])

                    signs = getattr(self, "fillet_hover_signs", None)
                    if signs:                       # a crossing: the arms of the quadrant under the mouse
                        from omacad.model.sketch_extend import direction
                        da, db = signs[0] * np.array(direction(la, pt)), signs[1] * np.array(direction(lb, pt))
                    else:
                        da = line_dir(la)
                        db = line_dir(lb)
                    bisect = da + db
                    b_norm = float(np.linalg.norm(bisect))
                    if b_norm > 1e-6:
                        bisect = bisect / b_norm
                        from omacad.ui.settings import get_settings
                        def_r = float(get_settings().get("fillet_default_radius", 2.0))
                        arrow_len = max(6.0, min(30.0, def_r * 2.5))
                        arrow_uv = np.array(pt) + bisect * arrow_len
                        scr_arr = self.world_to_screen(self.doc.active_sketch.plane.uv_to_world(*arrow_uv))
                        if scr_arr:
                            painter.setPen(QPen(QColor(0, 195, 255), 2.5))
                            painter.drawLine(QPointF(*scr), QPointF(*scr_arr))
                            # Arrow head
                            angle = math.atan2(scr_arr[1] - scr[1], scr_arr[0] - scr[0])
                            head_len = 9.0
                            h1 = QPointF(scr_arr[0] - head_len * math.cos(angle - 0.45), scr_arr[1] - head_len * math.sin(angle - 0.45))
                            h2 = QPointF(scr_arr[0] - head_len * math.cos(angle + 0.45), scr_arr[1] - head_len * math.sin(angle + 0.45))
                            painter.drawLine(QPointF(*scr_arr), h1)
                            painter.drawLine(QPointF(*scr_arr), h2)
                            # Handle circle at tip
                            painter.setBrush(QColor(0, 195, 255, 180))
                            painter.drawEllipse(QPointF(*scr_arr), 4.5, 4.5)
                            painter.setBrush(Qt.BrushStyle.NoBrush)
                            # Label
                            painter.setFont(QFont("sans-serif", 9, QFont.Weight.Bold))
                            painter.setPen(QColor(0, 225, 255))
                            painter.drawText(QPointF(scr_arr[0] + 8, scr_arr[1] - 4), f"R {def_r:g} mm")
                except Exception:
                    pass

        # 2. Sketch Profiles Shading (when active or in sketch mode)
        if self.doc.active_sketch and self.sketch_palette.chk_show_profiles.isChecked():
            sketch = self.doc.active_sketch
            plane = sketch.plane
            for prof in sketch.profiles:
                poly_scr = []
                for pu, pv in prof.exterior_pts:
                    wpt = plane.uv_to_world(pu, pv)
                    scr = self.world_to_screen(wpt)
                    if scr:
                        poly_scr.append(QPointF(scr[0], scr[1]))
                if len(poly_scr) >= 3:
                    painter.setPen(Qt.PenStyle.NoPen)      # the lines keep their own colour: loose or defined
                    painter.setBrush(QBrush(qcolor(226, 109, 40, 45)))  # Fusion Orange translucent profile fill
                    painter.drawPolygon(QPolygonF(poly_scr))

        # 2b. Selected Spline Fit Points and Tangent Handles (Fusion 360-style)
        if self.doc.active_sketch and self.selected_entities:
            from omacad.model.sketch_entities import SketchSpline
            sk = self.doc.active_sketch
            plane = sk.plane
            for ent_id in self.selected_entities:
                ent = sk.get_entity(ent_id)
                if isinstance(ent, SketchSpline):
                    n_pts = len(ent.points)
                    if ent.control_points and n_pts >= 2:
                        control_scr = [self.world_to_screen(plane.uv_to_world(*pt)) for pt in ent.points]
                        painter.setPen(QPen(QColor(80, 200, 220, 160), 1.2, Qt.PenStyle.DashLine))
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                        for a, b in zip(control_scr, control_scr[1:]):
                            if a and b:
                                painter.drawLine(QPointF(*a), QPointF(*b))
                    # Draw tangent handles (lines and green circle endpoints)
                    handle_pen = QPen(QColor(80, 200, 120, 220), 1.6, Qt.PenStyle.DashLine)
                    tip_pen = QPen(QColor(255, 255, 255, 240), 1.5)
                    tip_brush = QBrush(QColor(40, 190, 80, 230))
                    for i in range(0 if ent.control_points else n_pts):
                        pt = ent.points[i]
                        scr_pt = self.world_to_screen(plane.uv_to_world(*pt))
                        if not scr_pt:
                            continue
                        t_vec = ent.tangent_at(i)
                        signs = (1.0, -1.0) if (0 < i < n_pts - 1) else (1.0 if i == 0 else -1.0,)
                        for s in signs:
                            tip_uv = (pt[0] + s * t_vec[0], pt[1] + s * t_vec[1])
                            scr_tip = self.world_to_screen(plane.uv_to_world(*tip_uv))
                            if scr_tip:
                                painter.setPen(handle_pen)
                                painter.drawLine(QPointF(*scr_pt), QPointF(*scr_tip))
                                painter.setPen(tip_pen)
                                painter.setBrush(tip_brush)
                                painter.drawEllipse(QPointF(*scr_tip), 4.5, 4.5)

                    # Draw fit points (white circles with dark border, cyan for offset copies)
                    is_offset = bool(getattr(ent, "offset_info", None))
                    pt_pen = QPen(QColor(56, 189, 248, 240) if is_offset else QColor(30, 30, 30, 240), 1.8)
                    pt_brush = QBrush(QColor(30, 34, 40, 240) if is_offset else QColor(255, 255, 255, 255))
                    painter.setPen(pt_pen)
                    painter.setBrush(pt_brush)
                    for pt in ent.points:
                        scr_pt = self.world_to_screen(plane.uv_to_world(*pt))
                        if scr_pt:
                            painter.drawEllipse(QPointF(*scr_pt), 4.0, 4.0)
                    painter.setBrush(Qt.BrushStyle.NoBrush)

        # 2c. Unconnected Endpoint Dots (free ends of lines/arcs/splines waiting to be joined)
        if self.doc.active_sketch:
            sk = self.doc.active_sketch
            plane = sk.plane
            free_ends = self._free_endpoints()
            if free_ends:
                dot_pen = QPen(QColor(255, 255, 255, 240), 1.6)
                dot_brush = QBrush(QColor(240, 140, 30, 240))  # Vivid orange dot
                painter.setPen(dot_pen)
                painter.setBrush(dot_brush)
                for _ent, _name, pt in free_ends:
                    scr_pt = self.world_to_screen(plane.uv_to_world(*pt))
                    if scr_pt:
                        painter.drawEllipse(QPointF(*scr_pt), 4.5, 4.5)
                painter.setBrush(Qt.BrushStyle.NoBrush)

        # 2d. Centre points of circles and arcs (Fusion shows a small hollow dot, #225)
        if self.doc.active_sketch:
            self._draw_curve_centres(painter, self.doc.active_sketch)
            self._draw_open_ends(painter, self.doc.active_sketch)

        self.draw_constraint_badges(painter)
        self.draw_dim_picks(painter)

        # 3. Snapping Indicators & Guide Lines
        if self.doc.active_sketch and self.active_snap and self.active_snap.snap_type != "NONE":
            plane = self.doc.active_sketch.plane
            snap = self.active_snap

            # Orthogonal guide line
            if snap.guide_line is not None:
                g1, g2 = snap.guide_line
                scr1 = self.world_to_screen(plane.uv_to_world(g1[0], g1[1]))
                scr2 = self.world_to_screen(plane.uv_to_world(g2[0], g2[1]))
                if scr1 and scr2:
                    held = snap.locked          # Shift holds this direction: a heavier line
                    pen_guide = QPen(qcolor(56, 189, 248, 255 if held else 180), 2.6 if held else 1, Qt.PenStyle.DashLine)
                    painter.setPen(pen_guide)
                    painter.drawLine(QPointF(scr1[0], scr1[1]), QPointF(scr2[0], scr2[1]))

            # SolidWorks-style inference: dotted line from the point the cursor lines up with
            for a, b in snap.inferences:
                sa = self.world_to_screen(plane.uv_to_world(a[0], a[1]))
                sb = self.world_to_screen(plane.uv_to_world(b[0], b[1]))
                if sa and sb:
                    painter.setPen(QPen(qcolor(250, 204, 21, 220), 1.2, Qt.PenStyle.DotLine))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawLine(QPointF(*sa), QPointF(*sb))
                    painter.setPen(QPen(qcolor(250, 204, 21), 1.5))
                    painter.drawEllipse(QPointF(*sa), 3.5, 3.5)

            # Snap Target Marker
            target_uv = snap.target_uv or snap.uv
            tgt_world = plane.uv_to_world(target_uv[0], target_uv[1])
            scr_tgt = self.world_to_screen(tgt_world)
            if scr_tgt:
                sx, sy = scr_tgt
                if snap.snap_type == "ORIGIN":
                    painter.setPen(QPen(qcolor(226, 109, 40), 2))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(sx, sy), 8, 8)
                    painter.drawEllipse(QPointF(sx, sy), 3, 3)
                elif snap.snap_type == "ENDPOINT":
                    painter.setPen(QPen(qcolor(56, 189, 248), 2))
                    painter.setBrush(QBrush(qcolor(56, 189, 248, 60)))
                    painter.drawRect(QRectF(sx - 5, sy - 5, 10, 10))
                elif snap.snap_type == "EDGE":
                    painter.setPen(QPen(qcolor(250, 204, 21), 2))
                    painter.setBrush(QBrush(qcolor(250, 204, 21, 70)))
                    painter.drawPolygon(QPolygonF([QPointF(sx, sy - 6), QPointF(sx + 6, sy),
                                                   QPointF(sx, sy + 6), QPointF(sx - 6, sy)]))
                elif snap.snap_type == "MIDPOINT":
                    painter.setPen(QPen(qcolor(74, 222, 128), 2))
                    painter.setBrush(QBrush(qcolor(74, 222, 128, 60)))
                    tri = QPolygonF([QPointF(sx, sy - 6), QPointF(sx - 6, sy + 5), QPointF(sx + 6, sy + 5)])
                    painter.drawPolygon(tri)
                elif snap.snap_type == "TANGENT":     # the arc sticks smoothly to the line or arc it meets
                    painter.setPen(QPen(qcolor(74, 222, 128), 2))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(sx, sy), 6, 6)
                    painter.drawLine(QPointF(sx - 10, sy - 6), QPointF(sx + 10, sy - 6))
                elif snap.snap_type == "AXIS":       # locked onto an origin axis (#227): ring + "On X axis"
                    painter.setPen(QPen(qcolor(226, 109, 40), 2))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(sx, sy), 6, 6)
                    painter.drawLine(QPointF(sx - 10, sy), QPointF(sx + 10, sy))
                    painter.drawLine(QPointF(sx, sy - 10), QPointF(sx, sy + 10))
                    font_axis = QFont(theme.font_family(), 8, QFont.Weight.Bold)
                    painter.setFont(font_axis)
                    w_txt = painter.fontMetrics().horizontalAdvance(snap.label) + 10
                    badge_rect = self.place_label(QRectF(sx + 12, sy - 24, w_txt, 16))
                    painter.setPen(QPen(qcolor(226, 109, 40), 1.5))
                    painter.setBrush(QBrush(qcolor(24, 28, 34, 220)))
                    painter.drawRoundedRect(badge_rect, 3, 3)
                    painter.setPen(QPen(qcolor(224, 227, 231)))
                    painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, snap.label)
                elif snap.snap_type in ("ORTHO_H", "ORTHO_V", "ANGLE"):
                    painter.setPen(QPen(qcolor(56, 189, 248), 1.5))
                    painter.setBrush(QBrush(qcolor(24, 28, 34, 220)))
                    badge_rect = self.place_label(QRectF(sx + 10, sy - 20, max(30, 7 * len(snap.label) + 10) if snap.label else 20, 16))
                    painter.drawRoundedRect(badge_rect, 3, 3)
                    painter.setPen(QPen(qcolor(224, 227, 231)))
                    font_ortho = QFont(theme.font_family(), 8, QFont.Weight.Bold)
                    painter.setFont(font_ortho)
                    painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter,
                                     snap.label or ("H" if snap.snap_type == "ORTHO_H" else "V"))

            self._draw_coming_relations(painter)

        # 4. Floating Real-time Dimension Badge (the Tab entry boxes already show these values for
        #    line/rect/circle/move, so showing both only made them cover each other)
        entry_boxes_shown = self.dyn.active and dyn_input.supports(self.sketch_tool) and self._dyn_can_start()
        if (self.doc.active_sketch and self.sketch_start_uv and self.sketch_current_uv
                and self.sketch_palette.chk_show_dims.isChecked() and not entry_boxes_shown):
            u1, v1 = self.sketch_start_uv
            u2, v2 = self.sketch_current_uv
            dim_text = ""

            if self.sketch_tool == "LINE":
                length = math.hypot(u2 - u1, v2 - v1)
                angle = math.degrees(math.atan2(v2 - v1, u2 - u1))
                if angle < 0:
                    angle += 360.0
                dim_text = f"L: {length:.1f} mm  |  ∠ {angle:.1f}°"
            elif self.sketch_tool in ("RECT", "ROUNDED_RECT"):
                w_rect = abs(u2 - u1)
                h_rect = abs(v2 - v1)
                dim_text = f"W: {w_rect:.1f} mm  ×  H: {h_rect:.1f} mm"
            elif self.sketch_tool in ("CENTER_RECT", "CENTER_ROUNDED_RECT"):
                w_rect = 2.0 * abs(u2 - u1)
                h_rect = 2.0 * abs(v2 - v1)
                dim_text = f"W: {w_rect:.1f} mm  ×  H: {h_rect:.1f} mm"
            elif self.sketch_tool == "POLYGON":
                n_p = self._polygon_sides()
                r_p = math.hypot(u2 - u1, v2 - v1)
                dim_text = f"{n_p} sides  ·  side: {2 * r_p * math.sin(math.pi / n_p):.2f} mm  (R: {r_p:.1f} mm)"
            elif self.sketch_tool == "CIRCLE":
                r_circ = math.hypot(u2 - u1, v2 - v1)
                dim_text = f"Ø: {2*r_circ:.1f} mm  (R: {r_circ:.1f} mm)"
            elif self.sketch_tool == "CENTER_ARC":
                if self.sketch_second_uv is None:
                    dim_text = f"R: {math.hypot(u2 - u1, v2 - v1):.1f} mm  (pick the start)"
                else:
                    r_a = math.hypot(self.sketch_second_uv[0] - u1, self.sketch_second_uv[1] - v1)
                    dim_text = f"R: {r_a:.1f} mm  ·  {abs(self.dyn_live.get('Sweep angle', math.degrees(getattr(self, '_center_arc_sweep', 0.0)))):.1f}°"
            elif self.sketch_tool == "ARC":
                if self.sketch_second_uv is None:
                    chord = math.hypot(u2 - u1, v2 - v1)
                    dim_text = f"Chord: {chord:.1f} mm  (Pick End Point)"
                else:
                    p1 = self.sketch_start_uv
                    p2 = self.sketch_second_uv
                    p_mid = (u2, v2)
                    arc_temp = SketchArc("temp", p1, p_mid, p2)
                    params = arc_temp.get_circle_params()
                    if params:
                        dim_text = f"R: {params[1]:.1f} mm  (Pick Arc Point)"
                    else:
                        dim_text = "Pick Arc Point"
            elif self.sketch_tool in ("SPLINE", "CONTROL_SPLINE"):
                dim_text = f"{len(getattr(self, '_spline_points', []))} points  ·  Enter or double-click to finish"
            elif self.sketch_tool == "ELLIPSE":
                if self.sketch_second_uv is None:
                    dim_text = f"Major axis: {2 * math.hypot(u2 - u1, v2 - v1):.1f} mm  (pick the end of the long axis)"
                else:
                    a_e = math.hypot(self.sketch_second_uv[0] - u1, self.sketch_second_uv[1] - v1)
                    b_e = self._point_to_line_dist((u2, v2), self.sketch_start_uv, self.sketch_second_uv)
                    dim_text = f"{2 * a_e:.1f} × {2 * b_e:.1f} mm"
            elif self.sketch_tool == "SLOT":
                if self.sketch_second_uv is None:
                    length = math.hypot(u2 - u1, v2 - v1)
                    dim_text = f"Centre distance: {length:.1f} mm  (Pick Center 2)"
                else:
                    c1 = self.sketch_start_uv
                    c2 = self.sketch_second_uv
                    d = self._point_to_segment_dist((u2, v2), c1, c2)
                    r_slot = max(0.01, d)
                    dim_text = f"Width: {2*r_slot:.1f} mm · total length: {math.dist(c1, c2) + 2*r_slot:.1f} mm"

            if dim_text:
                plane = self.doc.active_sketch.plane
                w_cur = plane.uv_to_world(u2, v2)
                scr_cur = self.world_to_screen(w_cur)
                if scr_cur:
                    bx = scr_cur[0] + 16
                    by = scr_cur[1] - 32
                    font_dim = QFont(theme.font_family(), 9, QFont.Weight.Bold)
                    painter.setFont(font_dim)
                    fm = painter.fontMetrics()
                    badge_w = fm.horizontalAdvance(dim_text) + 18
                    badge_h = 24
                    b_rect = self.place_label(QRectF(bx, by, badge_w, badge_h))

                    painter.setPen(QPen(qcolor(226, 109, 40), 1.2))
                    painter.setBrush(QBrush(qcolor(22, 25, 30, 235)))
                    painter.drawRoundedRect(b_rect, 4, 4)

                    painter.setPen(QPen(qcolor(245, 247, 250)))
                    painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, dim_text)

        if self.doc.active_sketch:
            from omacad.ui.sketch_guidance import update_tool_hint
            update_tool_hint(self)

        # 4b. Parametric Dimension Annotations & Interactive Badges
        self.draw_dimensions(painter)
        self.draw_model_dimensions(painter)
        self.draw_sketch_pattern_dimensions(painter)

        self.draw_dyn_fields(painter)  # on top of everything else
        self.draw_smart_circle(painter)
        self._draw_rotation_pivot(painter)
        if hasattr(self, "_draw_scale_pivot"):
            self._draw_scale_pivot(painter)

        # (no sketch-mode banner: it covered the drawing; the sketch name and its solve status are in the status bar)

        if self._rubber is not None:
            a, b = self._rubber["p0"], self._rubber["p1"]
            crossing = b.x() < a.x()
            col = QColor(90, 200, 120) if crossing else QColor(80, 150, 255)
            painter.setPen(QPen(col, 1.5, Qt.PenStyle.DashLine if crossing else Qt.PenStyle.SolidLine))
            fill = QColor(col); fill.setAlpha(40)
            painter.setBrush(fill)
            painter.drawRect(QRectF(min(a.x(), b.x()), min(a.y(), b.y()), abs(b.x() - a.x()), abs(b.y() - a.y())))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            label = "Touches the box" if crossing else "Fully inside the box"
            painter.setPen(qcolor(224, 227, 231))
            fm = painter.fontMetrics()
            label_rect = self.place_label(QRectF(min(a.x(), b.x()), max(a.y(), b.y()) + 4,
                                                fm.horizontalAdvance(label) + 14, fm.height() + 8))
            painter.setBrush(QBrush(qcolor(37, 40, 44, 235)))
            painter.drawRoundedRect(label_rect, 3, 3)
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, label)
        if self.doc.active_sketch and self.sketch_tool in ("MIRROR", "TRIM", "OFFSET", "FILLET"):
            hint = {"TRIM": "TRIM: click the piece to remove",
                    "FILLET": f"FILLET: click corners or drag a box ({len(self.fillet_picked)} picked), type the radius, Enter",
                    "OFFSET": f"OFFSET: click curves ({len(self.selected_entities)} picked), then Enter",
                    "MIRROR": ("MIRROR 1/2: click shapes, then Enter" if self._mirror_phase == "pick"
                               else "MIRROR 2/2: click the mirror line / an axis")}[self.sketch_tool]
            self.tool_panel.set_hint(hint.split(": ", 1)[-1])   # in the tool panel, not over the drawing (#76)

        # 5b. Joint Manipulator Badge
        if getattr(self, "joint_gizmo", None):
            jg = self.joint_gizmo
            orig = jg["origin"]
            val = jg["value"]
            unit = "°" if jg["joint_type"] == "revolute" else " mm"
            lim_str = f" [{jg['min_limit']:.0f}{unit} .. {jg['max_limit']:.0f}{unit}]" if jg["limits_enabled"] else ""
            type_name = "Hinge" if jg["joint_type"] == "revolute" else "Slider"
            badge_text = f"🔗 {type_name}: {val:.1f}{unit}{lim_str}"
            so = self.world_to_screen(orig)
            if so is not None:
                bx = so[0] + 20
                by = so[1] - 30
                font_j = QFont(theme.font_family(), 9, QFont.Weight.Bold)
                painter.setFont(font_j)
                fm = painter.fontMetrics()
                bw = fm.horizontalAdvance(badge_text) + 16
                bh = 24
                b_rect = self.place_label(QRectF(bx, by, bw, bh))
                painter.setPen(QPen(qcolor(30, 200, 160), 1.5))
                painter.setBrush(QBrush(qcolor(20, 24, 30, 235)))
                painter.drawRoundedRect(b_rect, 4, 4)
                painter.setPen(QPen(qcolor(245, 250, 255)))
                painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

        self._draw_sketch_points(painter)
        self._draw_sketch_status_chip(painter, w)

        # 6. Bottom HUD Navigation Bar
        has_lids = self.doc.has_lids() if hasattr(self.doc, "has_lids") else False
        hud_w = 325 if has_lids else 260
        hud_h = 36
        hud_rect = QRectF((w - hud_w) / 2.0, h - 50, hud_w, hud_h)
        painter.setPen(QPen(qcolor(60, 65, 75), 1))
        painter.setBrush(QBrush(qcolor(26, 28, 32, 220)))
        painter.drawRoundedRect(hud_rect, 6, 6)

        # HUD Icons / Labels
        font_hud = QFont()
        font_hud.setPointSize(10)
        font_hud.setBold(True)
        painter.setFont(font_hud)

        labels = [("🔄 Orbit", 0, "orbit"), ("✋ Pan", 65, "pan"), ("🔲 Fit", 130, "fit"), ("📐 Grid", 195, "grid")]
        if has_lids:
            lids_vis = self.doc.are_lids_visible()
            labels.append(("👁 Lock" if lids_vis else "🚫 Lock", 260, "lid"))
        studio = theme_icons._studio_icons()
        for text, x_off, name in labels:
            btn_rect = QRectF(hud_rect.x() + x_off + 4, hud_rect.y() + 4, 60, 28)
            painter.setPen(QPen(qcolor(200, 205, 215)))
            if studio and name in ("orbit", "pan", "fit", "grid"):      # Studio line icon + the word, instead of an emoji in the text
                theme_icons.tool_icon(name, 14).paint(painter, int(btn_rect.x()) + 2, int(btn_rect.y()) + 7, 14, 14)
                painter.drawText(btn_rect.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, text.split(" ", 1)[1])
            else:
                painter.drawText(btn_rect, Qt.AlignmentFlag.AlignCenter, text)

        # 7. Viewport Details (lower left)
        painter.setPen(QPen(qcolor(140, 145, 155)))
        font_small = QFont()
        font_small.setPointSize(9)
        painter.setFont(font_small)
        cam_info = f"Azimuth: {self.azimuth:.1f}° | Elevation: {self.elevation:.1f}° | Zoom: {self.distance:.0f} mm"
        painter.drawText(16, h - 16, cam_info)
        self._draw_status_text(painter, w, h, hud_rect)

        if hasattr(self, "fan_menu") and self.fan_menu and self.fan_menu.is_open:
            self.fan_menu.draw(painter, w, h)


    def coming_relations(self) -> list:
        """The kinds of relation the next click would add, as the symbols beside the cursor show them."""
        from omacad.model.sketch_entities import SketchLine, SketchPoint
        from omacad.model.sketch_relations import point_relations
        from omacad.ui.viewport.pointer_mixin import _INFER_TOOLS, _ctrl_held
        sk, uv = self.doc.active_sketch, self.sketch_current_uv
        if (sk is None or uv is None or self.sketch_tool not in _INFER_TOOLS - {"TEXT", "SPLINE", "CONTROL_SPLINE"} or _ctrl_held()
                or not self.sketch_palette.chk_auto_constraints.isChecked()):
            return []
        if self.sketch_tool == "LINE" and self.sketch_start_uv is not None:
            if math.dist(self.sketch_start_uv, uv) < 1e-6:
                return []
            line = SketchLine("__preview__", self.sketch_start_uv, uv)
            specs = [s for s in self._auto_constrain_line(sk, line, preview=True) if s[2][:1] != ["p1"]]
        elif self.sketch_tool in ("CIRCLE", "POLYGON", "ELLIPSE", "CENTER_ARC", "CENTER_RECT", "CENTER_ROUNDED_RECT") \
                and self.sketch_start_uv is not None:
            return []                       # the later clicks set a size, they join nothing
        else:
            specs = point_relations(sk, SketchPoint("__preview__", uv), "p")
        return list(dict.fromkeys(s[0] for s in specs))

    def _draw_coming_relations(self, painter: QPainter) -> None:
        """Small relation boxes beside the cursor before the click (Onshape, SolidWorks): what will be held."""
        kinds = self.coming_relations()
        at = self.world_to_screen(self.doc.active_sketch.plane.uv_to_world(*self.sketch_current_uv)) if kinds else None
        if at is None:
            return
        painter.save()
        painter.setFont(QFont(theme.font_family(), 9, QFont.Weight.Bold))
        for i, kind in enumerate(kinds):
            rect = QRectF(at[0] + 14 + i * 20, at[1] + 12, 18, 18)
            self.place_label(rect, movable=False)
            painter.setBrush(QBrush(qcolor(255, 226, 92, 245)))
            painter.setPen(QPen(qcolor(120, 96, 10), 1.0))
            painter.drawRect(rect)
            painter.setPen(qcolor(30, 30, 30))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.CONSTRAINT_GLYPHS.get(kind, "?"))
        painter.restore()

    def _draw_sketch_points(self, painter: QPainter) -> None:
        """Sketch points (they have no outline for the GL lines): a dot, black once fully defined, grey in a finished
        sketch, highlighted when selected or under the mouse."""
        from omacad.model.sketch_entities import SketchPoint
        from omacad.model.sketch_solver import entity_defined
        from omacad.ui.settings import get_settings
        active = self.doc.active_sketch
        sketches = [active] if active is not None else []
        sketches += [s for s in self.doc.sketches.values() if s is not active and getattr(s, "visible", True)
                     and any(isinstance(e, SketchPoint) for e in s.entities)]
        if not sketches:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        settings = get_settings()
        for sk in sketches:
            for ent in sk.entities:
                if not isinstance(ent, SketchPoint):
                    continue
                scr = self.world_to_screen(sk.plane.uv_to_world(*ent.p))
                if scr is None:
                    continue
                if sk is not active:
                    col = QColor(*(int(c * 255) for c in settings.sketch_finished_color_rgb01()))
                elif ent.entity_id in getattr(self, "selected_entities", ()) or getattr(self, "hovered_entity_id", None) == ent.entity_id:
                    col = QColor(*(int(c * 255) for c in theme.palette().highlight01()))
                elif entity_defined(sk, ent):
                    col = QColor(*(int(c * 255) for c in settings.sketch_fully_constrained_color_rgb01()))
                else:
                    col = QColor(*(int(c * 255) for c in settings.sketch_line_color_rgb01()))
                painter.setPen(QPen(QColor(20, 24, 30, 200), 1.2))
                painter.setBrush(col)
                painter.drawEllipse(QPointF(*scr), 3.6, 3.6)
        painter.restore()

    @property
    def conflict_choices(self) -> list:
        """What can be taken away so a just refused relation/dimension fits (Document.conflict_offer), while the
        clash is still shown in the active sketch."""
        offer = getattr(self.doc, "conflict_offer", None)
        sk = self.doc.active_sketch
        if not offer or sk is None or offer["sketch_id"] != sk.sketch_id or not self._recent_conflicts(sk):
            return []
        return offer["choices"]

    def show_conflict_menu(self, global_pos) -> None:
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        title = menu.addAction("Replace to make room for the new one:")
        title.setEnabled(False)
        actions = {}
        choices = list(self.conflict_choices)
        for i, choice in enumerate(choices):
            a = menu.addAction(f"✕ {choice['label']}")
            a.setToolTip("Removes this and adds the one that was refused (one undo step).")
            actions[a] = i
        previous = set(self.selected_entities)
        previous_dim = self.picked_dim
        def highlight(action):
            if action not in actions:
                return
            choice = choices[actions[action]]
            sk = self.doc.active_sketch
            if choice["kind"] == "constraint":
                item = next((c for c in sk.constraints if c.cid == choice["id"]), None)
                refs = item.refs if item else []
            else:
                item = next((d for d in sk.dimensions if d.dim_id == choice["id"]), None)
                refs = [item.target_entity_id, *item.refs] if item else []
            self.selected_entities = set(refs)
            self.picked_dim = (sk.sketch_id, choice["id"]) if choice["kind"] == "dimension" else None
            self.update()
        menu.hovered.connect(highlight)
        try:
            chosen = menu.exec(global_pos)
        finally:
            self.selected_entities = previous
            self.picked_dim = previous_dim
            self.update()
        if chosen in actions:
            self.choose_conflict_replacement(actions[chosen])

    def choose_conflict_replacement(self, index: int) -> bool:
        ok = self.doc.replace_conflict(index)
        self.status_message.emit(self.doc.last_message)
        self.update()
        return ok

    def highlight_sketch_entities(self, entity_ids=(), dim_id=None):
        """Temporarily highlight sketch entities (and optional dimension) from the inspector without changing selection."""
        sk = self.doc.active_sketch
        self.inspector_highlight_ids = set(entity_ids or ())
        self.picked_dim = (sk.sketch_id, dim_id) if (sk is not None and dim_id) else None
        self.update()

    def zoom_to_sketch_entities(self, entity_ids=(), points=()):
        """Focus the camera on the given sketch entities or fallback UV points."""
        sk = self.doc.active_sketch
        if sk is None:
            return
        uv = list(points or ())
        for eid in entity_ids or ():
            ent = sk.get_entity(eid)
            if ent is None:
                continue
            for p1, p2 in ent.to_lines():
                uv.extend((p1, p2))
        if uv:
            self.focus_sketch_points(uv)

    def focus_sketch_points(self, points):
        if not points or self.doc.active_sketch is None:
            return
        from omacad.ui.math3d import clamp_distance
        plane = self.doc.active_sketch.plane
        pts = np.array([plane.uv_to_world(*p) for p in points])
        self.target = (pts.min(axis=0) + pts.max(axis=0)) * 0.5
        self.distance = clamp_distance(max(15.0, float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))) * 2))
        self.update()

    def select_free_sketch_elements(self, zoom=False):
        sk = self.doc.active_sketch
        if sk is None:
            return
        self.selected_entities = set(sk.free_ids or ())
        if zoom:
            points = [p for e in sk.entities if e.entity_id in self.selected_entities for seg in e.to_lines() for p in seg]
            self.focus_sketch_points(points)
        self.status_message.emit(f"{len(self.selected_entities)} movable elements selected. Degrees of freedom describe remaining movement or size changes.")
        self.update()

    def show_free_sketch_menu(self, global_pos=None):
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QCursor
        sk = self.doc.active_sketch
        if sk is None:
            return
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        define = menu.addAction(f"Auto Constrain…  ({sk.dof} degrees of freedom left)" if sk.dof else "Auto Constrain…")
        define.setToolTip("Suggests the relations and dimensions that would fully define the sketch")
        define.setEnabled(bool(sk.dof))
        menu.addSeparator()
        select = menu.addAction("Select movable elements")
        zoom = menu.addAction("Select and zoom to movable elements")
        for action in (select, zoom):
            action.setEnabled(bool(sk.free_ids))
        info = menu.addAction("Degrees of freedom = remaining movement or size changes")
        info.setEnabled(False)
        chosen = menu.exec(global_pos if isinstance(global_pos, QPoint) else QCursor.pos())
        if chosen is define:
            self.menu_command.emit("auto_constrain")
        elif chosen in (select, zoom):
            self.select_free_sketch_elements(chosen is zoom)

    def next_sketch_gap(self):
        self._navigate_sketch_gap(1)

    def previous_sketch_gap(self):
        self._navigate_sketch_gap(-1)

    def _navigate_sketch_gap(self, step):
        sk = self.doc.active_sketch
        if sk is None:
            return
        ends = self.sketch_open_ends(sk)
        if not ends:
            self.status_message.emit("No open chain ends found. Isolated lines are not reported as gaps.")
            return
        key = (sk.sketch_id, tuple(ends))
        i = (self._gap_index + step) % len(ends) if getattr(self, "_gap_key", None) == key else (0 if step > 0 else len(ends) - 1)
        self._gap_key, self._gap_index = key, i
        p = ends[i]
        others = [q for j, q in enumerate(ends) if j != i]
        nearest = min(others, key=lambda q: math.dist(p, q)) if others else None
        self.focus_sketch_points([p, nearest] if nearest else [p])
        distance = f" Nearest other open end: {math.dist(p, nearest):.4g} mm (not necessarily its matching end)." if nearest else ""
        self.status_message.emit(f"Open end {i + 1}/{len(ends)} at ({p[0]:.4g}, {p[1]:.4g}) mm." + distance)

    def sketch_status_chip(self):
        """(text, (r, g, b)) of the chip at the top of the view, or None: what is isolated or
        too large for the printer; in a sketch: fully defined (green), under
        defined with its degrees of freedom and free elements (blue), or the elements that just clashed (amber)."""
        sk = self.doc.active_sketch
        if sk is None and getattr(self, "ghosted_body_ids", None):
            return "Isolated · Shift+I shows all", (74, 144, 226)
        if sk is None:
            return self.build_plate_chip()
        if not sk.entities:
            return None
        if self._loosen_offer is not None:
            n = self._loosen_offer[2]
            return f"⚠ Held by {n} relation{'s' if n != 1 else ''} · click to let go and move", (217, 160, 20)
        clash = self._recent_conflicts(sk) if hasattr(self, "_recent_conflicts") else set()
        if clash:
            n = len(clash)
            return (f"⚠ Refused: conflicts with {n} element{'s' if n != 1 else ''}" +
                    (" · click to choose what to replace" if getattr(self, "conflict_choices", None) else ""),
                    (217, 160, 20))
        if sk.dof is None:
            return None
        if sk.dof == 0:
            return "✓ Fully defined", (46, 160, 90)
        free = len(getattr(sk, "free_ids", None) or ())
        tail = f" · {free} element{'s' if free != 1 else ''} can move" if free else ""
        return f"Under defined{tail or f' · {sk.dof} DOF'}", (40, 110, 220)

    _motion_arrows = []        # sketch_motion.free_directions while the pointer rests on the chip

    def hover_status_chip(self, x: float, y: float) -> bool:
        """Pointing at the chip shows how the loose elements can move; True while the pointer is on it."""
        chip = getattr(self, "_status_chip_rect", None)
        sk = self.doc.active_sketch
        on = chip is not None and sk is not None and chip.contains(x, y)
        if on and not getattr(self, "_on_chip", False) and sk.dof and self._loosen_offer is None:
            from omacad.model.sketch_motion import free_directions
            self._motion_arrows = free_directions(sk)
            self.status_message.emit("The arrows show how the loose points can move. Click for ways to define them.")
        if on != getattr(self, "_on_chip", False):
            self._on_chip = on
            if not on:
                self._motion_arrows = []
            self.setCursor(Qt.CursorShape.PointingHandCursor) if on else self.unsetCursor()
            self.update()
        return on

    def _draw_motion_arrows(self, painter: QPainter) -> None:
        sk = self.doc.active_sketch
        if sk is None or not self._motion_arrows:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = qcolor(250, 160, 60)
        painter.setPen(QPen(colour, 2.0))
        painter.setBrush(QBrush(colour))
        for p, directions in self._motion_arrows:
            at = self.world_to_screen(sk.plane.uv_to_world(*p))
            for d in directions:
                end = self.world_to_screen(sk.plane.uv_to_world(p[0] + d[0], p[1] + d[1]))
                if not at or not end or math.dist(at[:2], end[:2]) < 1e-9:
                    continue
                size = math.dist(at[:2], end[:2])
                ux, uy = (end[0] - at[0]) / size, (end[1] - at[1]) / size
                for s in (1.0, -1.0):
                    tip = QPointF(at[0] + s * ux * 24, at[1] + s * uy * 24)
                    base = QPointF(tip.x() - s * ux * 8, tip.y() - s * uy * 8)
                    painter.drawLine(QPointF(at[0] + s * ux * 7, at[1] + s * uy * 7), base)
                    painter.drawPolygon(QPolygonF([tip, QPointF(base.x() - uy * 4, base.y() + ux * 4),
                                                   QPointF(base.x() + uy * 4, base.y() - ux * 4)]))
        painter.restore()

    def _draw_sketch_status_chip(self, painter: QPainter, w: int) -> None:
        self._draw_motion_arrows(painter)
        chip = self.sketch_status_chip()
        self._status_chip_rect = None
        if chip is None:
            return
        text, (r, g, b) = chip
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(theme.font_family(), 10, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        cw, ch = fm.horizontalAdvance(text) + 28, fm.height() + 12
        # centred, but never under the ViewCube's home button; in a narrow view it moves left
        right = self.viewcube.home_rect(w).left() - 12 if getattr(self, "viewcube", None) is not None else w - 8
        rect = QRectF(max(8.0, min((w - cw) / 2.0, right - cw)), 12, cw, ch)
        painter.setPen(QPen(qcolor(r, g, b), 1.4))
        painter.setBrush(QBrush(qcolor(r, g, b, 38)))
        painter.drawRoundedRect(rect, ch / 2.0, ch / 2.0)
        painter.setPen(QPen(qcolor(max(0, r - 40), max(0, g - 40), max(0, b - 40))
                            if sum(theme.palette().canvas_rgb01()) / 3 > 0.5 else qcolor(min(255, r + 70), min(255, g + 70), min(255, b + 70))))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()
        self._status_chip_rect = rect

    def _draw_status_text(self, painter: QPainter, w: int, h: int, nav_bar: QRectF):
        """The status message above the camera line (lower left) and the sketch status / units at the lower right. A
        message that would run into the navigation bar goes above it."""
        fm = painter.fontMetrics()
        message = self.hud_status.text()
        if self.hud_busy.isVisible():
            message = f"Working…  {message}"
        if message:
            painter.setPen(QPen(qcolor(175, 180, 190)))
            shown = fm.elidedText(message, Qt.TextElideMode.ElideRight, int(w * 0.62))
            x, y = 16, h - 16 - fm.height() - 2
            if x + fm.horizontalAdvance(shown) > nav_bar.left() - 8:
                y = int(nav_bar.top()) - 8
                panel = getattr(self, "left_panel", None)         # the Browser reaches down to the two lines at most
                if panel is not None and panel.isVisible() and panel.geometry().bottom() > y - fm.height():
                    x = panel.geometry().right() + 12
                    shown = fm.elidedText(message, Qt.TextElideMode.ElideRight, int(w * 0.8) - x)
            self._status_text_rect = QRectF(x, y - fm.ascent(), fm.horizontalAdvance(shown), fm.height())
            painter.drawText(x, y, shown)
        right = [t for t in (self.hud_sketch.text(), "Units: mm") if t]
        if right:
            painter.setPen(QPen(qcolor(140, 145, 155)))
            text = fm.elidedText("   |   ".join(right), Qt.TextElideMode.ElideLeft, int(w * 0.34))
            painter.drawText(w - 16 - fm.horizontalAdvance(text), h - 16, text)





    # ---- Dimension tool ----------------------------------------------------------

















    DIM_POINT_LABELS = {"HORIZ_DIST": "Horizontal distance", "VERT_DIST": "Vertical distance", "DISTANCE": "Distance"}






    def _point_to_line_dist(self, pt: Tuple[float, float], p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
        """Distance from pt to the endless line through p1 and p2 (an ellipse's minor radius from its long axis)."""
        L = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if L < 1e-12:
            return math.hypot(pt[0] - p1[0], pt[1] - p1[1])
        return abs((p2[0] - p1[0]) * (p1[1] - pt[1]) - (p1[0] - pt[0]) * (p2[1] - p1[1])) / L

    def _point_to_segment_dist(self, pt: Tuple[float, float], p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
        px, py = pt
        x1, y1 = p1
        x2, y2 = p2
        dx = x2 - x1
        dy = y2 - y1
        l2 = dx*dx + dy*dy
        if l2 == 0:
            return math.hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1)*dx + (py - y1)*dy) / l2))
        proj_x = x1 + t * dx
        proj_y = y1 + t * dy
        return math.hypot(px - proj_x, py - proj_y)

    # ------------------ Mouse & Navigation ------------------

    def _orbit_viewcube(self, dx, dy):
        from omacad.ui.math3d import orbit_step
        self.azimuth, self.elevation = orbit_step(self.azimuth, self.elevation, dx, dy)
        self.update()

    def set_view(self, *args, **kwargs):
        ease = getattr(self, "camera_ease", None)       # a stand-in view (tests) has no glide
        before = camera_ease.state(self) if ease is not None else None
        result = OverlayMixin._set_view_now(self, *args, **kwargs)   # works for a stand-in view too
        if ease is not None:
            ease.start(self, before)
        return result

    def _set_view_now(self, view_name: str):
        """Snaps camera to preset orthographic or isometric views."""
        v = view_name.upper()
        if v == "HOME":
            self.azimuth = 45.0
            self.elevation = 30.0
        elif v == "TOP":
            self.azimuth = 0.0
            self.elevation = 89.9
        elif v == "BOTTOM":
            self.azimuth = 0.0
            self.elevation = -89.9
        elif v == "FRONT":
            self.azimuth = 0.0
            self.elevation = 0.0
        elif v == "BACK":
            self.azimuth = 180.0
            self.elevation = 0.0
        elif v == "RIGHT":
            self.azimuth = 90.0
            self.elevation = 0.0
        elif v == "LEFT":
            self.azimuth = -90.0
            self.elevation = 0.0
        elif "_" in v:
            directions = {"TOP": (0, 0, 1), "BOTTOM": (0, 0, -1),
                          "FRONT": (0, -1, 0), "BACK": (0, 1, 0),
                          "RIGHT": (1, 0, 0), "LEFT": (-1, 0, 0)}
            parts = v.split("_")
            if all(part in directions for part in parts):
                x, y, z = np.sum([directions[part] for part in parts], axis=0)
                self.azimuth = math.degrees(math.atan2(x, -y))
                self.elevation = math.degrees(math.atan2(z, math.hypot(x, y)))
        self.update()

    def turn_to(self, side) -> None:
        """Turns the view round Z until the side of the model facing `side` (a direction out from it) is in front.
        Height and zoom stay, but not a view from below or from straight above, where no side is seen."""
        before = camera_ease.state(self)
        off = (math.degrees(math.atan2(side[0], -side[1])) - self.azimuth + 180.0) % 360.0 - 180.0
        if abs(off) > SEEN_DEG:
            self.azimuth += off
        self.elevation = min(max(self.elevation, 0.0), 50.0)
        self.camera_ease.start(self, before)
        self.update()

    def zoom_to_points(self, *args, **kwargs):
        ease = getattr(self, "camera_ease", None)       # a stand-in view (tests) has no glide
        before = camera_ease.state(self) if ease is not None else None
        result = OverlayMixin._zoom_to_points_now(self, *args, **kwargs)   # works for a stand-in view too
        if ease is not None:
            ease.start(self, before)
        return result

    def _zoom_to_points_now(self, pts) -> None:
        """Frames the given world points (Find in Window)."""
        pts = np.asarray(pts, dtype=float).reshape(-1, 3)
        if len(pts) == 0:
            return
        b_min, b_max = pts.min(axis=0), pts.max(axis=0)
        self.target = ((b_min + b_max) * 0.5).astype(np.float32)
        from omacad.ui.math3d import clamp_distance
        self.distance = clamp_distance(max(40.0, float(np.linalg.norm(b_max - b_min)) * 1.8))
        self.update()

    def frame_face(self, *args, **kwargs):
        ease = getattr(self, "camera_ease", None)       # a stand-in view (tests) has no glide
        before = camera_ease.state(self) if ease is not None else None
        result = OverlayMixin._frame_face_now(self, *args, **kwargs)   # works for a stand-in view too
        if ease is not None:
            ease.start(self, before)
        return result

    def _frame_face_now(self, plane, tris, fill: float = 0.8) -> None:
        """Centres a face seen straight on (after align_to_plane) and zooms so it fills `fill` of the view's
        shorter side: sketching on a face starts with the face filling the screen."""
        pts = np.asarray(tris, dtype=float).reshape(-1, 3)
        if len(pts) == 0:
            return
        u = pts @ np.asarray(plane.u_axis, dtype=float)
        v = pts @ np.asarray(plane.v_axis, dtype=float)
        size = max(float(np.ptp(u)), float(np.ptp(v)), 1e-3)
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        self.target = ((lo + hi) * 0.5).astype(np.float32)
        aspect = min(1.0, self.width() / max(1, self.height()))
        from omacad.ui.math3d import clamp_distance
        self.distance = clamp_distance(size / (fill * aspect * 2.0 * math.tan(math.radians(self.fovy) / 2.0)))
        self.update()

    def frame_picked_plane(self, plane) -> None:
        """Looks straight at a picked plane, and for a body face also zooms it to fill the view."""
        self.align_to_plane(plane)
        face = getattr(plane, "face", None)
        if face is not None:
            self.frame_face(plane, face.tris)

    def zoom_to_body(self, body_id: str) -> None:
        b = self.doc.bodies.get(body_id)
        if b is not None and b.render_mesh is not None and len(b.render_mesh.vertices):
            self.zoom_to_points([b.render_mesh.bounds_min, b.render_mesh.bounds_max])

    def zoom_to_sketch(self, sketch_id: str) -> None:
        sk = self.doc.sketches.get(sketch_id)
        if sk is None:
            return
        uv = []
        for e in sk.entities:
            for name in ("p1", "p2", "center", "center1", "center2", "p_mid"):
                p = getattr(e, name, None)
                if p is not None:
                    uv.append(tuple(p))
        if uv:
            pts = np.array([sk.plane.uv_to_world(u, v) for u, v in uv], dtype=float)
            placed = None if sk is self.doc.active_sketch else self.doc.sketch_placement(sketch_id)
            if placed is not None:              # where its object has been moved to since
                pts = pts @ placed[:3, :3].T + placed[:3, 3]
            self.zoom_to_points(list(pts))

    def zoom_fit(self, *args, **kwargs):
        ease = getattr(self, "camera_ease", None)       # a stand-in view (tests) has no glide
        before = camera_ease.state(self) if ease is not None else None
        result = OverlayMixin._zoom_fit_now(self, *args, **kwargs)   # works for a stand-in view too
        if ease is not None:
            ease.start(self, before)
        return result

    def _zoom_fit_now(self):
        """Centers and fits camera to visible bodies or origin."""
        all_pts = []
        for b in self.doc.bodies.values():
            if b.visible and b.render_mesh and len(b.render_mesh.vertices) > 0:
                all_pts.append(b.render_mesh.bounds_min)
                all_pts.append(b.render_mesh.bounds_max)

        if all_pts:
            pts = np.vstack(all_pts)
            b_min = pts.min(axis=0)
            b_max = pts.max(axis=0)
            self.target = (b_min + b_max) * 0.5
            diag = float(np.linalg.norm(b_max - b_min))
            from omacad.ui.math3d import clamp_distance
            self.distance = clamp_distance(max(40.0, diag * 1.8))
        else:
            self.target = np.array([0.0, 0.0, 0.0], dtype=np.float32)
            self.distance = 140.0
        self.update()

    def _draw_hole_measure_guides(self, painter: QPainter) -> None:
        """Smart Circle style measuring guides from the nearest straight edges to the hole placement cursor."""
        plane = getattr(self, "hole_place_plane", None)
        hover_pt = getattr(self, "hole_place_hover", None)
        segs = getattr(self, "hole_place_segments", None)
        self._hole_badge_rects = []
        self._hole_last_effective_world = hover_pt
        if plane is None or hover_pt is None or not segs:
            return
        from omacad.ui import smart_circle

        res = None
        if hasattr(self, "_hole_place_resolve_point"):
            try:
                res = self._hole_place_resolve_point()
            except Exception:
                res = None

        if res is not None and "final_uv" in res:
            uv = res["final_uv"]
            self._hole_last_effective_world = res["origin"]
            seg1 = res.get("seg1")
            seg2 = res.get("seg2")
            d1_val = res.get("d1_val")
            d2_val = res.get("d2_val")
        else:
            hp = np.asarray(hover_pt, dtype=float)
            try:
                uv = plane.world_to_uv(hp)
            except Exception:
                rel = hp - np.asarray(plane.origin, dtype=float)
                uv = (float(rel @ np.asarray(plane.u_axis, dtype=float)), float(rel @ np.asarray(plane.v_axis, dtype=float)))
            seg1 = smart_circle.nearest_line(segs, uv)
            seg2 = None
            d1_val = None
            d2_val = None

        if seg1 is None:
            return

        def uv_to_scr(p_uv):
            if hasattr(plane, "uv_to_world"):
                w = plane.uv_to_world(p_uv[0], p_uv[1])
            else:
                w = (np.asarray(plane.origin, dtype=float) + np.asarray(plane.u_axis, dtype=float) * p_uv[0]
                     + np.asarray(plane.v_axis, dtype=float) * p_uv[1])
            s = self.world_to_screen(np.asarray(w, dtype=float))
            return None if s is None else QPointF(float(s[0]), float(s[1]))

        texts = getattr(self, "hole_dyn_texts", ["", ""])
        focus = getattr(self, "hole_dyn_focus", 0)

        def badge(at: QPointF, text: str, col: QColor, idx: int, is_active=False):
            fm = painter.fontMetrics()
            tw = max(48, fm.horizontalAdvance(text) + 16)
            th = 22
            rect = QRectF(at.x() - tw / 2, at.y() - th / 2, tw, th)
            self._hole_badge_rects.append((idx, rect))
            painter.setBrush(QBrush(qcolor(37, 40, 44, 240)))
            painter.setPen(QPen(col, 2.0 if is_active else 1.5))
            painter.drawRoundedRect(rect, 4, 4)
            if is_active:
                painter.setBrush(QBrush(QColor(col.red(), col.green(), col.blue(), 60)))
                painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(qcolor(224, 227, 231))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

        def measure_line(foot_uv, cur_uv, text: str, col: QColor, idx: int, is_active=False):
            sf, sc = uv_to_scr(foot_uv), uv_to_scr(cur_uv)
            if sf is None or sc is None:
                return
            painter.setPen(QPen(col, 1.5, Qt.PenStyle.DashLine))
            painter.drawLine(sf, sc)
            dx, dy = sc.x() - sf.x(), sc.y() - sf.y()
            ln = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / ln * 5.0, dx / ln * 5.0
            painter.setPen(QPen(col, 1.5))
            for p in (sf, sc):
                painter.drawLine(QPointF(p.x() - nx, p.y() - ny), QPointF(p.x() + nx, p.y() + ny))
            badge(QPointF((sf.x() + sc.x()) / 2, (sf.y() + sc.y()) / 2), text, col, idx, is_active)

        painter.save()
        font = QFont(theme.font_family(), 9)
        painter.setFont(font)
        cyan = qcolor(60, 190, 255)

        # Highlight edge 1 and draw perpendicular dimension line
        a1, b1 = uv_to_scr(seg1[0]), uv_to_scr(seg1[1])
        if a1 is not None and b1 is not None:
            painter.setPen(QPen(cyan, 2.5))
            painter.drawLine(a1, b1)
        foot1 = smart_circle.foot_on_line(seg1, uv)
        d1 = d1_val if d1_val is not None else abs(smart_circle.signed_distance(seg1, uv))
        txt1 = (texts[0] + ("|" if focus == 0 else "")) if texts[0] else f"{d1:.1f}"
        txt1 = f"{txt1} mm"
        measure_line(foot1, uv, txt1, cyan, 0, is_active=(focus == 0))

        # Second edge (non-parallel) and draw perpendicular dimension line
        if seg2 is None:
            n1 = smart_circle.line_normal(seg1)
            seg2 = smart_circle.nearest_line(segs, uv, not_parallel_to=n1)
        if seg2 is not None:
            orange = qcolor(255, 160, 50)
            a2, b2 = uv_to_scr(seg2[0]), uv_to_scr(seg2[1])
            if a2 is not None and b2 is not None:
                painter.setPen(QPen(orange, 2.5))
                painter.drawLine(a2, b2)
            foot2 = smart_circle.foot_on_line(seg2, uv)
            d2 = d2_val if d2_val is not None else abs(smart_circle.signed_distance(seg2, uv))
            txt2 = (texts[1] + ("|" if focus == 1 else "")) if texts[1] else f"{d2:.1f}"
            txt2 = f"{txt2} mm"
            measure_line(foot2, uv, txt2, orange, 1, is_active=(focus == 1))

        painter.restore()

