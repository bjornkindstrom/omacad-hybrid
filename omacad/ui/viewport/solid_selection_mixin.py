"""Choosing faces, curved surfaces and edges with a plain click while no tool is open, and Press Pull's "click what to
pull". Faces and edges exclude each other: a click on the other kind starts a new selection."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QMenu

# Pixels from an edge within which a click (or the hover light) means the edge and not the face beside it. Kept small:
# with the 8 px of the edge tools the light jumped between face and edge all the time (0.9.9.80.155).
IDLE_EDGE_REACH = 4.0


class SolidSelectionMixin:
    """Used by :class:`Viewport3D`."""

    press_pull_armed = False         # Press Pull was started with nothing selected: the next click chooses

    def selection_context(self) -> str:
        """What is selected, in the words of commands.CONTEXT; the main window hands in the ribbon's answer."""
        return ""

    def idle_pick(self, x: float, y: float, edges: bool = True):
        """What a click means (`edges` = no tool is open, so an edge can be chosen too): ("edge", edge), ("face", face), ("surface", (body id, triangles
        ...)) or (None, None)."""
        edge = self._pick_edge(x, y, reach=IDLE_EDGE_REACH) if edges else None
        if edge is not None:
            return "edge", edge
        hit = self._pick_face(x, y)
        if hit is not None:
            return "face", hit[1]
        surface = self._pick_curved_surface(x, y)
        if surface is not None:
            return "surface", surface
        edge = self._pick_edge(x, y) if edges else None            # just outside the outline
        return ("edge", edge) if edge is not None else (None, None)

    def select_solid_at(self, x: float, y: float, multi: bool = False) -> bool:
        """Select the edge (with those joined to it smoothly) or face at the pointer. False = none there."""
        kind, item = self.idle_pick(x, y, edges=self._idle_hover_ok())
        if kind is None:
            return False
        doc = self.doc
        doc.selected_profile, doc.selected_extra = None, []
        if doc.selected_body_ids:
            doc.select_body(None)
        if kind == "edge":
            self.clear_face_selection()
            if not multi:
                self.selected_edges = []
            self._toggle_edge(item)
            return True
        self.clear_edge_selection()
        body_id, face = (item.body_id, item) if kind == "face" else (item[0], item[1])
        self.select_face(body_id, face, multi=multi)
        self.face_clicked.emit(face)
        return True

    def clear_edge_selection(self) -> None:
        """Let go of edges chosen without a tool (an open edge tool keeps its own)."""
        if self.selected_edges and not self.edge_pick_mode:
            self.selected_edges = []
            self.edges_selection_changed.emit()
            self.update()

    def drop_stale_picks(self) -> None:
        """After a rebuild: keep only chosen faces and edges that are still there, so nothing stays lit in the air."""
        if self.edge_pick_mode or self.active_tool_title():
            return
        if self.selected_edges:
            now = self._visible_edges()
            kept = [e for e in self.selected_edges if any(k is e for k in now) or any(self._same_edge(k, e) for k in now)]
            if len(kept) != len(self.selected_edges):
                self.selected_edges = kept
                self.edges_selection_changed.emit()
        if self.selected_faces:
            self.selected_faces = [item for item in self.selected_faces if self._face_is_there(*item)]

    def _face_is_there(self, body_id: str, face) -> bool:
        body = self.doc.bodies.get(body_id)
        if body is None or not body.visible:
            return False
        if isinstance(face, np.ndarray):         # a curved surface: its first triangle is still in the mesh
            mesh = self._pick_mesh(body)
            if mesh is None or not len(mesh.vertices) or not len(face):
                return False
            tris = np.asarray(mesh.vertices).reshape(-1, 3, 3)
            return bool((np.abs(tris - np.asarray(face).reshape(-1, 3, 3)[0]).max(axis=(1, 2)) < 1e-4).any())
        return any(f is face or (abs(float(f.area) - float(face.area)) < 1e-4 and np.allclose(f.normal, face.normal, atol=1e-5)
                                 and np.allclose(f.origin, face.origin, atol=1e-4)) for f in body.faces)

    def arm_press_pull(self) -> None:
        self.press_pull_armed = True
        self.setFocus()
        self.status_message.emit("Press Pull: click a profile, a face or an edge (Esc cancels).")

    def _after_solid_click(self, x: float, y: float) -> None:
        """A click has settled what is selected: start a waiting Press Pull, or show the tools that fit."""
        if self.press_pull_armed and self.selection_context() in ("profile", "edges", "face", "curved_face"):
            self.press_pull_armed = False
            self.menu_command.emit("press_pull")
            return
        self.solid_bar.open_at(x, y, self._surface_under(x, y))

    # ---- Select Similar -----------------------------------------------------------------------------------
    def similar_options(self) -> dict:
        """{rule: items} for what is selected; items on the same body as the last edge or face that was clicked."""
        from omacad.model.similar import similar_edges, similar_faces
        if self.selected_edges:
            edge = self.selected_edges[-1]
            for body in self.doc.bodies.values():
                if body.visible and any(e is edge or self._same_edge(e, edge) for e in body.edges):
                    return similar_edges(edge, body.edges)
        elif self.selected_faces:
            body_id, face = self.selected_faces[-1]
            body = self.doc.bodies.get(body_id)
            if body is not None:
                return similar_faces(face, body)
        return {}

    def take_similar(self, items) -> None:
        """Select `items` (one of the lists from `similar_options`) instead of what is selected."""
        if self.selected_edges:
            self.selected_edges = list(items)
            self.edges_selection_changed.emit()
        elif self.selected_faces:
            body_id = self.selected_faces[-1][0]
            self.selected_faces = [(body_id, face) for face in items]
            self._faces_changed()
        self.solid_bar.reopen()
        self.status_message.emit(f"{len(items)} selected.")
        self.update()

    def show_similar_menu(self):
        """The rules that find something, with how many, at the bar (or the pointer)."""
        from omacad.model.similar import LABELS
        if not (self.selected_edges or self.selected_faces):
            self.status_message.emit("Select Similar: click an edge or a face first.")
            return None
        options = self.similar_options()
        if not options:
            self.solid_bar.reopen()
            self.status_message.emit("Select Similar: nothing on this body is like it.")
            return None
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for rule, items in options.items():
            menu.addAction(f"{LABELS[rule]} ({len(items)})").triggered.connect(
                lambda _=False, items=items: self.take_similar(items))
        bar = self.solid_bar
        menu.popup(self.mapToGlobal(bar.pos()) if bar.anchor is not None else QCursor.pos())
        return menu

    def on_tool_changed(self) -> None:
        """A tool panel opened or closed."""
        if self.active_tool_title():
            self.press_pull_armed = False
            self.clear_edge_selection()
        self.solid_bar.refresh()
