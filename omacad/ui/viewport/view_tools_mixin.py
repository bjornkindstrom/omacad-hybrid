"""Look At (N), Isolate (Shift+I) and Select Other (O): seeing and reaching one part among many."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QMenu

from omacad.ui.viewport import camera_ease

MAX_OTHERS = 14
SIDES = (("Top", (0, 0, 1)), ("Bottom", (0, 0, -1)), ("Front", (0, -1, 0)), ("Back", (0, 1, 0)),
         ("Right", (1, 0, 0)), ("Left", (-1, 0, 0)))


def side_name(normal) -> str:
    n = np.asarray(normal, dtype=float)
    return next((name for name, d in SIDES if float(n @ np.array(d)) > 0.999), "Slanted")


class ViewToolsMixin:
    """Used by :class:`Viewport3D`."""

    ghosted_body_ids: frozenset = frozenset()       # Isolate: drawn faint and not clickable
    hover_through = False                            # Select Other: the lit face shows through what is in front

    # ---- Look At --------------------------------------------------------------------------------------------
    def look_at_selection(self) -> bool:
        """Turn the view straight at the open sketch, the selected flat face, or the one under the pointer."""
        if self.doc.active_sketch is not None:
            self.look_at_active_plane()
            return True
        flat = [f for _, f in self.selected_faces or [] if hasattr(f, "normal")]
        face = flat[-1] if flat else self.hover_face
        if face is None:
            self.status_message.emit("Look At: select a flat face, or rest the pointer on one.")
            return False
        before = camera_ease.state(self)
        self.target = np.asarray(face.tris, dtype=np.float64).reshape(-1, 3).mean(axis=0).astype(np.asarray(self.target).dtype)
        self._align_to_plane_now(SimpleNamespace(normal=face.normal))
        self.camera_ease.start(self, before)
        return True

    # ---- Isolate --------------------------------------------------------------------------------------------
    def _bodies_in_selection(self) -> set:
        ids = set(self.doc.selected_body_ids) | {body_id for body_id, _ in self.selected_faces or []}
        for body in self.doc.bodies.values():
            if any(self._same_edge(e, chosen) for chosen in self.selected_edges for e in body.edges):
                ids.add(body.body_id)
        return ids & set(self.doc.bodies)

    def toggle_isolate(self) -> None:
        """Only the bodies of the selection stay solid and clickable; the next call shows all again."""
        if self.ghosted_body_ids:
            self._set_ghosts(frozenset())
            self.status_message.emit("Isolate: all bodies are back.")
            return
        keep = self._bodies_in_selection()
        others = frozenset(i for i, b in self.doc.bodies.items() if b.visible and i not in keep)
        if not keep:
            self.status_message.emit("Isolate: select a body, or a face or edge of it, first.")
        elif not others:
            self.status_message.emit("Isolate: there is no other visible body.")
        else:
            self._set_ghosts(others)
            self.status_message.emit("Isolated. Shift+I or Esc shows all bodies again.")

    def _set_ghosts(self, ids: frozenset) -> None:
        self.ghosted_body_ids = ids
        self.hover_face = self.hover_surface = self.hover_edge = None
        self.sync_ghosts()
        self.update()

    def sync_ghosts(self) -> None:
        """Mark the bodies: a rebuilt body is a new object. When none that is solid is left, all come back."""
        bodies = self.doc.bodies
        if self.ghosted_body_ids and not any(b.visible and i not in self.ghosted_body_ids for i, b in bodies.items()):
            self.ghosted_body_ids = frozenset()
        for body_id, body in bodies.items():
            body.ghost = body_id in self.ghosted_body_ids

    # ---- Select Other ---------------------------------------------------------------------------------------
    def things_under(self, x: float, y: float) -> list:
        """(text, kind, body id, item) of all faces and curved surfaces along the line of sight, nearest first, then
        their bodies. A surface that is hit twice (a hole's near and far wall) is listed once."""
        from omacad.model.faces_hit_tests import _ray_triangles, ray_hit_faces
        from omacad.model.similar import curved_measure, curved_surfaces
        from omacad.ui.math3d import ray_from_screen
        proj, view, _ = self.get_matrices()
        origin, ray = ray_from_screen(x, y, self.width(), self.height(), view, proj)
        found = []
        for body in self.doc.bodies.values():
            if not body.pickable or not self._ray_hits_body_aabb(body, origin, ray, float("inf")):
                continue
            hits = ray_hit_faces(body.faces, origin, ray, bary_tol=2e-4) if len(body.faces) else []
            for face, t in zip(body.faces, hits):
                if np.isfinite(t) and self._section_keeps(origin + t * ray):
                    found.append((float(t), f"{side_name(face.normal)} face", "face", body, face))
            for _, tris in curved_surfaces(body):
                t = _ray_triangles(np.asarray(tris, dtype=np.float64), origin, ray, 1e-9)
                t = np.array([d for d in t[np.isfinite(t)] if self._section_keeps(origin + d * ray)])
                if len(t):
                    kind, size, *rest = curved_measure(body, tris)
                    text = f"{'Hole' if rest[1] else 'Round'} ø{2 * size:.4g}" if kind == "round" else "Curved surface"
                    found.append((float(t.min()), text, "surface", body, tris))
        found.sort(key=lambda f: f[0])
        out = [(f"{text} · {body.name}", kind, body.body_id, item) for _, text, kind, body, item in found[:MAX_OTHERS]]
        for body in dict.fromkeys(f[3].body_id for f in found):
            out.append((f"Body · {self.doc.bodies[body].name}", "body", body, None))
        return out

    def _light_up(self, kind: str, body_id: str, item) -> None:
        self.hover_edge = None
        self.hover_through = item is not None
        self.hover_face = item if kind == "face" else None
        self.hover_surface = (body_id, item) if kind == "surface" else None
        self.update()

    def _take_other(self, kind: str, body_id: str, item, x: float, y: float) -> None:
        self._light_up("", "", None)
        self.clear_edge_selection()
        self.clear_face_selection()
        self.doc.selected_profile, self.doc.selected_extra = None, []
        if kind == "body":
            self.doc.select_body(body_id)
        else:
            if self.doc.selected_body_ids:
                self.doc.select_body(None)
            self.select_face(body_id, item)
        self.solid_bar.open_at(x, y)
        self.update()

    def show_select_other(self, x: float = None, y: float = None):
        """The list of what lies behind one another at the pointer; resting on a row lights it up."""
        if self.doc.active_sketch is not None or self.active_tool_title() or self.is_busy():
            self.status_message.emit("Select Other: finish or cancel the open tool first (Esc).")
            return None
        if x is None:
            at = self.mapFromGlobal(QCursor.pos())
            x, y = float(at.x()), float(at.y())
        things = self.things_under(x, y)
        if not things:
            self.status_message.emit("Select Other: rest the pointer on a body first.")
            return None
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for text, kind, body_id, item in things:
            act = menu.addAction(text)
            act.hovered.connect(lambda k=kind, b=body_id, i=item: self._light_up(k, b, i))
            act.triggered.connect(lambda _=False, k=kind, b=body_id, i=item: self._take_other(k, b, i, x, y))
        menu.aboutToHide.connect(lambda: self._light_up("", "", None))
        self.solid_bar.close_bar()
        menu.popup(self.mapToGlobal(self.rect().topLeft()) + _point(x + 14, y + 14))
        return menu


def _point(x: float, y: float):
    from PySide6.QtCore import QPoint
    return QPoint(int(x), int(y))
