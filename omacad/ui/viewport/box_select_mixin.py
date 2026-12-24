"""Box selection on the model: Ctrl+drag, or Box Select (B) and then drag. Left to right takes what lies fully inside,
right to left also what the box touches. An open Fillet or Chamfer gets the edges; otherwise a menu asks for the kind."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu

EDGES, FACES, ROUND, BODIES = "edges", "faces", "round", "bodies"
NAMES = {EDGES: "Edges", FACES: "Flat faces", ROUND: "Holes and round faces", BODIES: "Bodies"}
SAMPLES = 7                 # points on an edge or face that are tried for being in plain sight
GRID = 6                    # and rays through the box, for a face much larger than it


def segments_touch(a, b, rect) -> np.ndarray:
    """Which 2D segments a[i]-b[i] touch the rectangle (x0, y0, x1, y1), all at once (Liang-Barsky)."""
    a, d = np.asarray(a, dtype=float), np.asarray(b, dtype=float) - np.asarray(a, dtype=float)
    t0, t1, ok = np.zeros(len(a)), np.ones(len(a)), np.ones(len(a), dtype=bool)
    for axis, (low, high) in enumerate(((rect[0], rect[2]), (rect[1], rect[3]))):
        still = np.abs(d[:, axis]) < 1e-12
        ok &= ~still | ((a[:, axis] >= low) & (a[:, axis] <= high))
        step = np.where(still, 1.0, d[:, axis])
        u, v = (low - a[:, axis]) / step, (high - a[:, axis]) / step
        t0 = np.where(still, t0, np.maximum(t0, np.minimum(u, v)))
        t1 = np.where(still, t1, np.minimum(t1, np.maximum(u, v)))
    return ok & (t0 <= t1)


def _spread(points: np.ndarray, count: int = SAMPLES) -> np.ndarray:
    return points if len(points) <= count else points[np.linspace(0, len(points) - 1, count).astype(int)]


class BoxSelectMixin:
    """Used by :class:`Viewport3D`."""

    box_armed = False                # Box Select was started: the next drag draws the box

    def arm_box_select(self) -> None:
        if self.doc.active_sketch is not None or not self._box_allowed():
            self.status_message.emit("Box Select: finish or cancel the open tool first (Esc). In a sketch, just drag.")
            return
        self.box_armed = True
        self.setFocus()
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.status_message.emit("Box Select: drag to the right for what is fully inside, to the left also for what "
                                 "the box touches (Esc cancels).")

    def disarm_box_select(self) -> None:
        self.box_armed = False
        self.unsetCursor()

    def _box_allowed(self) -> bool:
        if self.plane_pick_mode or self.measure is not None or self.point_pick or self.pick_step_mode \
                or getattr(self, "joint_axis_pick", False):
            return False
        return self.edge_pick_mode or not self.active_tool_title()

    def _box_press(self, event) -> bool:
        """A press that may become a box; released without moving it is still a click."""
        if self.doc.active_sketch is not None or not self._box_allowed():
            return False
        if not self.box_armed and event.modifiers() != Qt.KeyboardModifier.ControlModifier:
            return False
        self._press_pos = event.position()
        self._rubber = {"p0": event.position(), "p1": event.position(),
                        "additive": self.edge_pick_mode or bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)}
        self.solid_bar.close_bar()
        return True

    def _box_release(self, event) -> bool:
        """The box is done. False = it never was one: the release goes on as a click."""
        box, self._rubber = self._rubber, None
        self.disarm_box_select()
        self.update()
        if (event.position() - box["p0"]).manhattanLength() < 5:
            return False
        self._press_pos = None
        a, b = box["p0"], event.position()
        rect = (min(a.x(), b.x()), min(a.y(), b.y()), max(a.x(), b.x()), max(a.y(), b.y()))
        touching = b.x() < a.x()
        if self.edge_pick_mode:
            from PySide6.QtGui import QGuiApplication
            through = self.edge_xray or bool(QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier)
            seen, every = self.edges_in_box(rect, touching)
            self.take_box(EDGES, every if through else seen, True)
        else:
            self.show_box_menu(rect, touching, box["additive"], (b.x(), b.y()))
        return True

    # ---- What lies in the box -------------------------------------------------------------------------------
    def _in_plain_sight(self, points) -> bool:
        """Is any of the world points neither cut away nor behind a surface?"""
        from omacad.model.faces import ray_mesh_hit
        from omacad.ui.math3d import ray_from_screen
        proj, view, _ = self.get_matrices()
        screen, front = self.project_points(points)
        for point, at, ok in zip(np.asarray(points, dtype=float), screen, front):
            if not ok or not self._section_keeps(point):
                continue
            origin, ray = ray_from_screen(float(at[0]), float(at[1]), self.width(), self.height(), view, proj)
            depth = float((point - origin) @ ray)
            hidden = False
            for body in self.doc.bodies.values():
                mesh = self._pick_mesh(body)
                if not body.pickable or mesh is None or not len(mesh.vertices) \
                        or not self._ray_hits_body_aabb(body, origin, ray, depth):
                    continue
                hit = ray_mesh_hit(mesh, origin, ray)
                if hit is not None and hit[0] < depth - 2e-2:
                    hidden = True
                    break
            if not hidden:
                return True
        return False

    @staticmethod
    def _within(screen, front, rect) -> np.ndarray:
        x, y = screen[:, 0], screen[:, 1]
        return front & (x >= rect[0]) & (x <= rect[2]) & (y >= rect[1]) & (y <= rect[3])

    def edges_in_box(self, rect, touching: bool) -> tuple:
        """(edges in plain sight, those and the hidden ones)."""
        from omacad.model.similar import pieces_only
        seen, every = [], []
        for body in self.doc.bodies.values():
            if not body.pickable:
                continue
            edges, pts, seg_edge, seg_start = self._edge_segments(body)
            if not edges:
                continue
            allowed = {id(e) for e in pieces_only(edges)}
            screen, front = self.project_points(pts)
            within = self._within(screen, front, rect)
            both = within[seg_start] & within[seg_start + 1]
            if touching:
                ahead = front[seg_start] & front[seg_start + 1]
                hit = np.zeros(len(edges), dtype=bool)
                np.logical_or.at(hit, seg_edge, ahead & segments_touch(screen[seg_start], screen[seg_start + 1], rect))
            else:
                hit = np.ones(len(edges), dtype=bool)
                np.logical_and.at(hit, seg_edge, both)
            for k in np.flatnonzero(hit):
                if id(edges[k]) not in allowed:
                    continue
                starts = seg_start[seg_edge == k]
                middles = (pts[starts] + pts[starts + 1]) / 2.0
                if self.section is not None and not any(self._section_keeps(p) for p in middles):
                    continue
                every.append(edges[k])
                if self._in_plain_sight(_spread(middles)):
                    seen.append(edges[k])
        return seen, every

    def _triangles_in_box(self, tris, rect, touching: bool) -> bool:
        tris = np.asarray(tris, dtype=float).reshape(-1, 3, 3)
        screen, front = self.project_points(tris.reshape(-1, 3))
        if not touching:
            return bool(self._within(screen, front, rect).all())
        corners, ahead = screen.reshape(-1, 3, 2), front.reshape(-1, 3).all(axis=1)
        corners = corners[ahead]
        if not len(corners):
            return False
        if any(segments_touch(corners[:, i], corners[:, (i + 1) % 3], rect).any() for i in range(3)):
            return True
        a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]            # the whole box inside one triangle
        p = np.array(rect[:2], dtype=float)
        side = lambda u, v: (v[:, 0] - u[:, 0]) * (p[1] - u[:, 1]) - (v[:, 1] - u[:, 1]) * (p[0] - u[:, 0])
        s = np.stack([side(a, b), side(b, c), side(c, a)])
        return bool(((s > 0).all(axis=0) | (s < 0).all(axis=0)).any())

    def _surface_in_sight(self, tris, rect) -> bool:
        """A part of the surface inside the box is in plain sight."""
        from omacad.ui.math3d import ray_from_screen
        tris = np.asarray(tris, dtype=float).reshape(-1, 3, 3)
        proj, view, _ = self.get_matrices()
        _, ray = ray_from_screen((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2, self.width(), self.height(), view, proj)
        tris = tris[np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]) @ ray < 0]       # turned to the camera
        # close to the corners, not in the middle: of a deep hole only the wall near the rim can be seen
        points = (0.93 * tris + 0.07 * tris.mean(axis=1, keepdims=True)).reshape(-1, 3)
        inside = points[self._within(*self.project_points(points), rect)]
        return bool(len(inside)) and self._in_plain_sight(_spread(inside, 2 * SAMPLES))

    def faces_in_box(self, rect, touching: bool) -> dict:
        """{FACES: (seen, every), ROUND: (seen, every)} as (body id, face) like `selected_faces`."""
        from omacad.model.similar import curved_surfaces
        out = {FACES: ([], []), ROUND: ([], [])}
        # what rays through the box meet first: finds a face whose triangles all have their middle outside it
        met = set()
        for x in np.linspace(rect[0] + 1, rect[2] - 1, GRID):
            for y in np.linspace(rect[1] + 1, rect[3] - 1, GRID):
                hit = self._pick_face(float(x), float(y))
                if hit is not None:
                    met.add((hit[1].body_id, hit[1].index))
        for body in self.doc.bodies.values():
            if not body.pickable:
                continue
            items = [(FACES, face, face.tris) for face in body.faces] + [(ROUND, t, t) for _, t in curved_surfaces(body)]
            for kind, item, tris in items:
                tris = np.asarray(tris, dtype=float).reshape(-1, 3, 3)
                if self.section is not None and not any(self._section_keeps(p) for p in tris.reshape(-1, 3)):
                    continue
                if not self._triangles_in_box(tris, rect, touching):
                    continue
                out[kind][1].append((body.body_id, item))
                if (kind == FACES and (body.body_id, item.index) in met) or self._surface_in_sight(tris, rect):
                    out[kind][0].append((body.body_id, item))
        return out

    def bodies_in_box(self, rect, touching: bool) -> list:
        return [i for i, body in self.doc.bodies.items()
                if body.pickable and body.render_mesh is not None and len(body.render_mesh.vertices)
                and self._triangles_in_box(body.render_mesh.vertices, rect, touching)]

    # ---- Choosing the kind ----------------------------------------------------------------------------------
    def show_box_menu(self, rect, touching: bool, additive: bool, at):
        found = {EDGES: self.edges_in_box(rect, touching), **self.faces_in_box(rect, touching)}
        bodies = self.bodies_in_box(rect, touching)
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        def row(text, kind, items):
            menu.addAction(f"{text} ({len(items)})").triggered.connect(
                lambda _=False: self.take_box(kind, items, additive, at))

        for kind, (seen, _) in found.items():
            if seen:
                row(NAMES[kind], kind, seen)
        if bodies:
            row(NAMES[BODIES], BODIES, bodies)
        behind = [(kind, every) for kind, (seen, every) in found.items() if len(every) > len(seen)]
        if behind:
            menu.addSection("Hidden ones too")
            for kind, every in behind:
                row(NAMES[kind], kind, every)
        if not menu.actions():
            menu.deleteLater()
            self.status_message.emit("Box Select: nothing in the box. Drag to the left to take what it touches.")
            return None
        from PySide6.QtCore import QPoint
        menu.popup(self.mapToGlobal(QPoint(int(at[0]) + 8, int(at[1]) + 8)))
        return menu

    def take_box(self, kind: str, items: list, additive: bool, at=None) -> None:
        """Select the items; `additive` keeps what is selected of the same kind."""
        doc = self.doc
        doc.selected_profile, doc.selected_extra = None, []
        if kind == EDGES:
            if not self.edge_pick_mode:
                self.clear_face_selection()
                if doc.selected_body_ids:
                    doc.select_body(None)
            kept = self.selected_edges if additive else []
            self.selected_edges = kept + [e for e in items if not any(self._same_edge(e, k) for k in kept)]
            self.edges_selection_changed.emit()
            total = len(self.selected_edges)
        elif kind == BODIES:
            self.clear_edge_selection()
            self.clear_face_selection()
            chosen = list(dict.fromkeys((doc.selected_body_ids if additive else []) + items))
            doc.select_body(None)
            for body_id in chosen:
                doc.select_body(body_id, multi=True)
            total = len(chosen)
        else:
            self.clear_edge_selection()
            if doc.selected_body_ids:
                doc.select_body(None)
            kept = list(self.selected_faces or []) if additive else []
            self.selected_faces = kept + [(i, f) for i, f in items if not any(i == j and self._same_face(f, g) for j, g in kept)]
            self._faces_changed()
            total = len(self.selected_faces)
        if at is not None and total:
            self.solid_bar.open_at(*at)
        self.status_message.emit(f"{total} selected.")
        self.update()

    @staticmethod
    def _same_face(a, b) -> bool:
        if hasattr(a, "normal") != hasattr(b, "normal"):
            return False
        if hasattr(a, "normal"):
            return a.index == b.index
        return len(a) == len(b) and np.allclose(a[0], b[0], atol=1e-4)
