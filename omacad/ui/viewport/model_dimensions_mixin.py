"""Dimensions on the model: a selected body, or the step that made a selected face, shows its sizes in the view, and a
click on one types a new value (Shapr3D)."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QFont, QPainter, QPen

from omacad.model.model_dimensions import clearest, dimensions_for
from omacad.ui import theme
from omacad.ui.settings import get_settings
from omacad.ui.theme import qcolor

AWAY_PX = 26                 # how far beside the model a dimension line runs
MIN_LINE_PX = 14             # seen end on, a dimension says nothing


class ModelDimensionsMixin:
    """Used by :class:`Viewport3D`."""

    model_badges = ()                # [(QRectF, ModelDimension)] drawn in this frame
    _model_dims = None               # (what they were worked out for, the result)
    _hover_model_dim = None          # (step, parameter) or (sketch, dimension) under the pointer
    _pressed_model_dim = None
    script_overlay = None            # ScriptOverlay while a script's panel is open: its sizes are shown instead

    def toggle_model_dimensions(self) -> None:
        on = not get_settings().get("model_dimensions", True)
        get_settings().set("model_dimensions", on)
        self.status_message.emit("Sizes show on the selected body or face; click one to change it." if on else
                                 "Model dimensions hidden.")
        self.update()

    def forget_model_dimensions(self) -> None:
        """The document changed: work them out again when they are drawn next."""
        self._model_dims = None

    def shown_model_dimensions(self):
        """(dimensions, (sketch, plane) or None) for the one selected body or face."""
        doc = self.doc
        if self.script_overlay is not None:
            return self.script_overlay.dimensions(), None
        if (doc.active_sketch is not None or self.selected_edges or self.measure is not None or self.active_tool_title()
                or not get_settings().get("model_dimensions", True)):
            return [], None
        if len(self.selected_faces or ()) == 1 and not doc.selected_body_ids:
            body_id, face = self.selected_faces[0]
        elif len(doc.selected_body_ids) == 1 and not self.selected_faces:
            body_id, face = doc.selected_body_ids[0], None
        else:
            return [], None
        body = doc.bodies.get(body_id)
        if body is None or not body.visible or body.ghost:
            return [], None
        known = self._model_dims
        if known is None or known[0] is not body or known[1] is not face:
            corners = None if face is None else np.asarray(getattr(face, "tris", face), dtype=float).reshape(-1, 3)
            self._model_dims = known = (body, face, dimensions_for(doc, body_id, corners))
        return known[2]

    def model_sizes(self) -> set:
        """The outer sizes the shown dimensions tell (a radius tells the width across)."""
        dims, from_sketch = self.shown_model_dimensions()
        out = {2 * d.value if d.label == "R" else d.value for d in dims}
        if from_sketch is not None:
            out |= {2 * d.value if d.dim_type == "RADIUS" else d.value for d in from_sketch[0].dimensions}
        return out

    # ---- Drawing --------------------------------------------------------------------------------------------
    def draw_model_dimensions(self, painter: QPainter) -> None:
        self.model_badges = []
        if self.script_overlay is not None:
            self.script_overlay.follow_camera()
            self.script_overlay.draw_spots(painter)
        dims, from_sketch = self.shown_model_dimensions()
        if from_sketch is not None:
            self.draw_sketch_dimensions(painter, *from_sketch)
        if not dims:
            return
        painter.save()
        painter.setFont(QFont(theme.font_family(), 9, QFont.Weight.Bold))
        for dim in dims:
            self._draw_model_dimension(painter, dim)
        painter.restore()

    def _draw_model_dimension(self, painter: QPainter, dim) -> None:
        ends, front = self.project_points(dim.places.reshape(-1, 3))
        centre = self.world_to_screen(dim.centre)
        front = np.asarray(front).reshape(-1, 2).all(axis=1)
        if centre is None or not front.any():
            return
        ends = np.asarray(ends, dtype=float)[:, :2].reshape(-1, 2, 2)[front]
        a, b = ends[clearest(dim, ends, centre)]
        length = math.dist(a, b)
        if length < MIN_LINE_PX:
            return
        if not dim.leader:
            across = np.array([a[1] - b[1], b[0] - a[0]]) / length
            if across @ ((a + b) / 2 - centre) < 0:
                across = -across
            painter.setPen(QPen(qcolor(160, 180, 205, 180), 1, Qt.PenStyle.DashLine))
            for p in (a, b):
                painter.drawLine(*(float(v) for v in (*p, *(p + across * (AWAY_PX + 5)))))
            a, b = a + across * AWAY_PX, b + across * AWAY_PX
        painter.setPen(QPen(qcolor(200, 225, 255, 230), 1.2))
        painter.drawLine(*(float(v) for v in (*a, *b)))
        if dim.leader and dim.label == "R":
            self._draw_single_arrowhead(painter, tuple(b), tuple(a))
        else:
            self._draw_arrowheads(painter, tuple(a), tuple(b))
        fm = painter.fontMetrics()
        w, h = fm.horizontalAdvance(dim.text) + 20, 22
        middle = (a + b) / 2
        if dim.leader and length < w + 24:          # a small hole would vanish under its own box
            middle = b + (b - a) / length * (w / 2 + 10)
        rect = QRectF(middle[0] - w / 2, middle[1] - h / 2, w, h)
        step = np.array([0.0, 1.0 if middle[1] >= centre[1] else -1.0]) * (h + 4)
        for _ in range(6):                          # clear of the boxes that are there already
            if not any(rect.intersects(r) for r in self._dimension_boxes()):
                break
            rect.translate(*step)
        self.place_label(rect, movable=False)
        self.model_badges.append((rect, dim))
        self.paint_dimension_badge(painter, rect, dim.text, self._hover_model_dim == (dim.feature_id, dim.key), dim.expr)

    def _dimension_boxes(self) -> list:
        return [r for r, _ in self.model_badges] + [b[0] for b in self.dim_badges.values()]

    def paint_dimension_badge(self, painter: QPainter, rect: QRectF, text: str, hovered: bool, driven) -> None:
        """The box with a dimension's value; `driven` by a parameter or formula it is blue."""
        frame, fill, ink = (((255, 255, 255), (226, 109, 40, 245), (255, 255, 255)) if hovered else
                            ((56, 189, 248, 240), (12, 38, 56, 235), (125, 211, 252)) if driven else
                            ((70, 115, 160, 210), (22, 26, 32, 230), (215, 230, 250)))
        painter.setPen(QPen(qcolor(*frame), 1.5 if hovered or driven else 1.0))
        painter.setBrush(QBrush(qcolor(*fill)))
        painter.drawRoundedRect(rect, 4, 4)
        painter.setPen(QPen(qcolor(*ink)))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    # ---- Pointing and typing --------------------------------------------------------------------------------
    def model_dimension_at(self, x: float, y: float):
        """(step, parameter) or (sketch, dimension) of the box under the pointer, None in a sketch or beside them."""
        if self.doc.active_sketch is not None:
            return None
        spot = self.script_overlay.spot_at(x, y) if self.script_overlay is not None else None
        if spot is not None:
            return "spot", spot
        for rect, dim in reversed(self.model_badges):
            if rect.contains(x, y):
                return dim.feature_id, dim.key
        return self.dim_badge_at(x, y)

    def hover_model_dimension(self, x: float, y: float) -> bool:
        """Light the box under the pointer; True while there is one."""
        hit = self.model_dimension_at(x, y)
        if hit != self._hover_model_dim:
            self._hover_model_dim = hit
            self.hovered_dim_id = hit[1] if hit and hit[0] in self.doc.sketches else None
            if hit:
                self.hover_edge = self.hover_face = self.hover_surface = None
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                self.status_message.emit("Click to change the settings of this part." if hit[0] == "spot" else
                                         "Click to type a new size, a formula or a parameter name.")
            else:
                self.unsetCursor()
            self.update()
        return hit is not None

    def edit_model_dimension(self, hit) -> None:
        """Type a new value for a box that was clicked. The body stays selected, so the next size can follow."""
        doc = self.doc
        if self.script_overlay is not None:
            (self.script_overlay.open_spot if hit[0] == "spot" else self.script_overlay.type_dimension)(hit[1])
            self._hover_model_dim = None
            self.update()
            return
        body_id = doc.selected_body_ids[0] if doc.selected_body_ids else self.selected_faces[0][0] if self.selected_faces else None
        if hit[0] in doc.sketches:
            dim = next((d for d in doc.sketches[hit[0]].dimensions if d.dim_id == hit[1]), None)
            if dim is not None:
                self.prompt_edit_dimension(*hit, dim.value)
        else:
            dim = next((d for _, d in self.model_badges if (d.feature_id, d.key) == hit), None)
            if dim is None:
                return
            typed = self.prompt_dimension_value("Size", f"{dim.key.replace('_', ' ').capitalize()}:", dim.value, 0.01, 50000.0,
                                                " mm", expr=dim.expr, inline=True)
            text = dim.new_text(*typed) if typed is not None else None
            if text is not None:
                try:
                    doc.edit_feature_dimension(dim.feature_id, dim.key, text)
                except ValueError as error:
                    self.status_message.emit(str(error))
        self._hover_model_dim = self.hovered_dim_id = None
        if body_id in doc.bodies and not self.selected_faces and not doc.selected_body_ids:
            doc.select_body(body_id)            # the chosen face went with the old size
        self.update()
