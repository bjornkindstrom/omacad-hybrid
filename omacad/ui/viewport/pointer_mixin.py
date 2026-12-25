"""Pointer press and drag handling for the viewport."""

import math
import numpy as np
from PySide6.QtCore import Qt, QRectF
from PySide6.QtWidgets import QToolTip
from omacad.model.dim_layout import describe_dimension
from omacad.model import quality
from omacad.model.sketch_snap import SketchSnapper, SnapResult, lock_to_direction
from omacad.model.sketch_tangent import snap_tangent_arc

# drawing tools that show SolidWorks-style inference lines from existing points
_INFER_TOOLS = {"LINE", "ARC", "CENTER_ARC", "CIRCLE", "POINT", "RECT", "CENTER_RECT", "ROUNDED_RECT", "CENTER_ROUNDED_RECT",
                "SLOT", "ELLIPSE", "POLYGON", "SPLINE", "CONTROL_SPLINE", "TEXT"}



def _ctrl_held() -> bool:
    from PySide6.QtCore import Qt as _Qt
    from PySide6.QtWidgets import QApplication
    return bool(QApplication.keyboardModifiers() & _Qt.KeyboardModifier.ControlModifier)


# tools whose next point can be held to one direction from the last one
_LOCK_TOOLS = {"LINE", "ARC", "SLOT", "ELLIPSE", "SPLINE", "CONTROL_SPLINE", "MOVE", "CIRCLE", "POLYGON", "CENTER_ARC"}


class PointerMixin:
    _dir_lock = None          # (start point, unit direction) while Shift holds the drawing direction
    _hint_line = None         # the line the cursor last touched: the next line can be drawn parallel or square to it

    def _direction_lock(self, event, raw, snap):
        """Shift while drawing holds the direction shown when it was pressed (SketchUp); the cursor can then point at
        other geometry and the end lands level with it on the held line."""
        start = self.sketch_start_uv
        if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier or start is None or self.sketch_second_uv is not None \
                or self.sketch_tool not in _LOCK_TOOLS:
            self._dir_lock = None
            return snap
        if self._dir_lock is None or self._dir_lock[0] != start:
            at = self.sketch_current_uv or snap.uv
            length = math.dist(at, start)
            if length < 1e-6:
                return snap
            self._dir_lock = (start, ((at[0] - start[0]) / length, (at[1] - start[1]) / length))
        return lock_to_direction(start, self._dir_lock[1], raw, snap)

    def _note_hint_line(self, snap) -> None:
        """Remembers the line the cursor touches while a line is drawn (not the one it starts from)."""
        if self.sketch_tool != "LINE" or self.sketch_start_uv is None:
            self._hint_line = None
            return
        if snap.snap_type not in ("EDGE", "MIDPOINT"):
            return
        ent = next((e for e in self.doc.active_sketch.entities if e.entity_type == "line"
                    and self._point_to_segment_dist(snap.uv, e.p1, e.p2) < 1e-6), None)
        if ent is not None and min(math.dist(self.sketch_start_uv, ent.p1), math.dist(self.sketch_start_uv, ent.p2)) > 1e-6:
            self._hint_line = ent.entity_id

    """Mouse press and move handlers used by :class:`Viewport3D`."""

    def mousePressEvent(self, event):
        x = event.position().x()
        y = event.position().y()
        if getattr(self, "fan_menu", None) is not None and self.fan_menu.is_open:
            self.fan_menu.handle_mouse_move(x, y)
            return
        if self._loosen_offer is not None and not (self._status_chip_rect is not None and self._status_chip_rect.contains(x, y)):
            self._loosen_offer = None                 # doing something else declines the offer
            self.update()
        if event.button() == Qt.MouseButton.LeftButton and hasattr(self, "context_bar"):
            self.context_bar.anchor = (x, y)
        chip = getattr(self, "_status_chip_rect", None)
        if event.button() == Qt.MouseButton.LeftButton and chip is not None and chip.contains(x, y):
            if self._loosen_offer is not None:
                self.let_go_and_move()
            elif self.doc.active_sketch is None and self.ghosted_body_ids:
                self.toggle_isolate()
            elif self.doc.active_sketch is None:
                large = self.bodies_too_large()
                if large:
                    self.split_to_fit_requested.emit(large[0])
            elif self.conflict_choices:
                self.show_conflict_menu(event.globalPosition().toPoint())
            else:
                self.show_free_sketch_menu(event.globalPosition().toPoint())
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_model_dim = self.model_dimension_at(x, y)
            if self._pressed_model_dim is not None:
                return                                # typed when the button is let go
        if self._constraint_guide is not None:
            if event.button() == Qt.MouseButton.RightButton:
                self.constraint_help.dismiss()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                self._constraint_guide_pick(x, y)
                return
        if event.button() == Qt.MouseButton.LeftButton and self.picked_dim_entities[1]:
            self.picked_dim = None
            self.picked_dim_entities = (None, set())

        if (event.button() == Qt.MouseButton.LeftButton and self.primitive_handles
                and self.primitive_handles.press(x, y)):
            self.update()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.rotate_handles.press(x, y):
            self.update()
            return

        # Check ViewCube click first
        if (event.button() == Qt.MouseButton.LeftButton
                and self.viewcube.handle_mouse_press(int(x), int(y), self.width())):
            self.update()
            return

        if self.hole_place_mode and event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            # Check if clicked on a dimension badge to focus that smart input box
            badges = getattr(self, "_hole_badge_rects", [])
            for idx, rect in badges:
                if rect.contains(x, y):
                    self.hole_dyn_focus = idx
                    self.update()
                    return
            if self._hole_place_press(x, y):
                return

        if self.measure is not None and event.button() == Qt.MouseButton.LeftButton and self.measure["mode"] == "sketch":
            self._measure_click(x, y)
            return
        if event.button() == Qt.MouseButton.LeftButton and self.move_gizmo:
            hit_ax = self._gizmo_hit(x, y)
            if hit_ax:
                g = self.move_gizmo
                g["dragging"] = True
                g["active_axis"] = hit_ax
                g["start_proj"] = self._gizmo_project_mouse(x, y, hit_ax)
                self.move_gizmo_axis_selected.emit(hit_ax)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.update()
                return
        if event.button() == Qt.MouseButton.LeftButton and getattr(self, "joint_gizmo", None):
            if self._joint_gizmo_hit(x, y):
                self._press_pos = event.position()
                self.joint_gizmo["dragging"] = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.update()
                return
        if event.button() == Qt.MouseButton.LeftButton and not self.doc.active_sketch and not self.edge_pick_mode and not self.plane_pick_mode:
            hit_jid = self._find_joint_hit(x, y)
            if hit_jid:
                self._press_pos = event.position()
                self.activate_joint(hit_jid)
                self.joint_gizmo["dragging"] = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.update()
                return
            clicked_bid = self.pick_body(x, y)
            if clicked_bid is not None:
                body_jid = self._find_joint_for_body(clicked_bid)
                if body_jid:
                    self._press_pos = event.position()
                    self.activate_joint(body_jid)
                    self.joint_gizmo["dragging"] = True
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    self.update()
                    return
        if event.button() == Qt.MouseButton.LeftButton and self.extrude_handle and self._handle_hit(x, y):
            self._handle_drag = True
            quality.set_interactive_mode(True)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        # Check HUD clicks
        h = self.height()
        w = self.width()
        has_lids = self.doc.has_lids() if hasattr(self.doc, "has_lids") else False
        hud_w = 325 if has_lids else 260
        hud_h = 36
        hud_rect = QRectF((w - hud_w) / 2.0, h - 50, hud_w, hud_h)
        if hud_rect.contains(x, y):
            rel_x = x - hud_rect.x()
            if rel_x < 65:
                self.nav_mode = "ORBIT"
            elif rel_x < 130:
                self.nav_mode = "PAN"
            elif rel_x < 195:
                self.zoom_fit()
            elif rel_x < 260:
                self.show_grid = not self.show_grid
            else:
                self.doc.toggle_lids_visibility()
            self.update()
            return

        if self.point_pick and event.button() == Qt.MouseButton.LeftButton and self._point_pick_press():
            return

        if self.doc.active_sketch and self.sketch_tool == "ROTATE":
            if event.button() == Qt.MouseButton.LeftButton:
                self._rotate_press(event, x, y)
                return
            if event.button() == Qt.MouseButton.RightButton:
                self.set_sketch_tool("NONE")
                return

        # Dimension badge: a click edits the value, dragging it moves the dimension line out of the way
        if self.doc.active_sketch and event.button() == Qt.MouseButton.LeftButton:
            for dim_id, (rect, s_id, d_id, val) in list(self.dim_badges.items()):
                if rect.contains(x, y):
                    sk = self.doc.sketches.get(s_id)
                    dim = next((d for d in sk.dimensions if d.dim_id == d_id), None) if sk else None
                    self._dim_drag = {"sketch": sk, "dim": dim, "press": event.position(), "moved": False,
                                      "before": sk.to_dict() if sk else None, "value": val}
                    return

        # Handle Dimension Tool Click near geometry
        if self.doc.active_sketch and self.sketch_tool == "DIMENSION" and event.button() == Qt.MouseButton.LeftButton:
            uv = self.get_sketch_plane_uv(x, y)
            if uv and self.handle_dimension_tool_click(uv[0], uv[1]):
                return

        self.last_mouse_pos = event.position().toPoint()

        # Handle Offset Tool Click (Fusion style: a click takes the whole connected chain)
        if self.doc.active_sketch and self.sketch_tool == "OFFSET":
            if event.button() == Qt.MouseButton.RightButton:
                if self.selected_entities:
                    self._offset_go()
                else:
                    self.set_sketch_tool("NONE")
                return
            if event.button() == Qt.MouseButton.LeftButton:
                ent = self._pick_entity(x, y)
                if ent is not None:
                    mods = event.modifiers()
                    single = bool(mods & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
                    if single:
                        # Toggle or deselect just this single entity
                        if ent.entity_id in self.selected_entities:
                            self.selected_entities.remove(ent.entity_id)
                        else:
                            self.selected_entities.add(ent.entity_id)
                    else:
                        ids = self.doc.active_sketch.connected_entities(ent.entity_id)
                        if ids <= self.selected_entities:
                            self.selected_entities -= ids
                        else:
                            self.selected_entities |= ids   # clicks add; click a picked chain again to drop it
                    self.selection_changed.emit()
                    self._offset_status()
                    self.update()
                    return
                if self._start_rubber(event):
                    return
                return

        if self.doc.active_sketch and self.sketch_tool == "TEXT" and self._text_press(event, x, y):
            return

        # Handle Mirror Tool Click
        if self.doc.active_sketch and self.sketch_tool == "MIRROR":
            if event.button() == Qt.MouseButton.RightButton:   # right-click: next step / back / cancel
                self.fillet_preview = None
                if self._mirror_phase == "pick" and self.selected_entities:
                    self._mirror_next()
                elif self._mirror_phase == "axis":
                    self._mirror_phase = "pick"
                    self._mirror_status()
                    self.update()
                else:
                    self.set_sketch_tool("NONE")
                return
            if event.button() == Qt.MouseButton.LeftButton:
                if self._mirror_phase == "pick":
                    if self._toggle_pick(event, x, y):
                        self._mirror_status()
                else:
                    self._mirror_at(x, y)
                return

        # Move, step 1: click what to move (several things), Enter goes on to the base point
        if self.doc.active_sketch and self.sketch_tool == "MOVE" and self._move_phase == "pick":
            if event.button() == Qt.MouseButton.LeftButton:
                if self._toggle_pick(event, x, y):
                    self._move_status()
            elif event.button() == Qt.MouseButton.RightButton:
                self._move_next()
            return

        # Chamfer: click a corner of two lines, type the distance
        if self.doc.active_sketch and self.sketch_tool == "CHAMFER":
            if event.button() == Qt.MouseButton.RightButton:
                self.set_sketch_tool("NONE")
                return
            if event.button() == Qt.MouseButton.LeftButton:
                self._chamfer_hovered_corner()
                return

        # Extend / Break: one click on a line
        if self.doc.active_sketch and self.sketch_tool in ("EXTEND", "BREAK"):
            if event.button() == Qt.MouseButton.RightButton:
                self.set_sketch_tool("NONE")
                return
            if event.button() == Qt.MouseButton.LeftButton:
                self._extend_or_break_at(x, y)
                return

        # Handle Trim Tool Click
        if self.doc.active_sketch and self.sketch_tool == "TRIM":
            if event.button() == Qt.MouseButton.RightButton:
                self.set_sketch_tool("NONE")
                return
            if event.button() == Qt.MouseButton.LeftButton:
                self._trim_at(x, y)
                return

        # Handle Fillet Tool Click
        if self.doc.active_sketch and self.sketch_tool == "FILLET":
            if event.button() == Qt.MouseButton.RightButton:
                if self.fillet_first_line:
                    self.fillet_first_line = None
                    self.status_message.emit("Fillet: click a corner between lines or arcs, or click two of them (Esc cancels).")
                    self.update()
                    return
                self.set_sketch_tool("NONE")
                return
            if event.button() == Qt.MouseButton.LeftButton:
                if self.fillet_hover_corner:
                    # every click on a corner picks it (or drops it again); the first one opens the radius box, and while
                    # it is open more clicks add corners to the same fillet, all shown live (Shift is not needed)
                    pt, la, lb = self.fillet_hover_corner
                    self._fillet_toggle_corner(pt, la.entity_id, lb.entity_id, self.fillet_hover_signs)
                    return
                ent = self._pick_entity(x, y)
                from omacad.model.sketch import SketchArc, SketchLine
                from omacad.model.sketch_fillet_round import is_round
                if ent and (isinstance(ent, (SketchLine, SketchArc)) or is_round(ent)):
                    if self.fillet_first_line is None:
                        self.fillet_first_line = ent
                        self.status_message.emit("Fillet: now click the second line or arc to round the corner between them.")
                    else:
                        first = self.fillet_first_line
                        self.fillet_first_line = None
                        if first.entity_id == ent.entity_id:
                            self.status_message.emit("Fillet: pick two different lines or arcs.")
                        elif is_round(first) or is_round(ent):
                            self._fillet_line_and_curve(first, ent, self.get_sketch_plane_uv(x, y))
                        else:
                            self.prompt_fillet_radius(first, ent)
                    self.update()
                    return
                if self._start_rubber(event):
                    return
                return

        # Handle Sketch Drawing Click
        if self.doc.active_sketch and self.sketch_tool != "NONE":
            # Right click finishes current line chain or cancels step
            if event.button() == Qt.MouseButton.RightButton:
                if self.sketch_tool in ("SPLINE", "CONTROL_SPLINE"):
                    self._finish_spline()
                    return
                if self.sketch_tool == "DIMENSION":
                    self._rpress = event.position()  # a plain right-click still opens the element menu
                    self._dim_pending, self._dim_place = [], None
                    self.update()
                    return
                if self._move:
                    self._end_move(False)
                self.sketch_start_uv = None
                self.sketch_second_uv = None
                self.dyn.reset()
                self.smart.reset()
                self.update()
                return

            if event.button() == Qt.MouseButton.LeftButton and self.sketch_tool == "SMART_CIRCLE":
                self._smart_accept()
                return

            if event.button() == Qt.MouseButton.LeftButton and self.sketch_current_uv is not None:
                snapped_u, snapped_v = self.sketch_current_uv
                if self.sketch_tool == "POINT":         # one click places it
                    self._place_sketch_point((snapped_u, snapped_v))
                    self.update()
                    return

                if self.sketch_start_uv is None:
                    # First click
                    self.sketch_start_uv = (snapped_u, snapped_v)
                    if self.sketch_tool in ("SPLINE", "CONTROL_SPLINE"):
                        self._spline_points = [self.sketch_start_uv]
                        kind = "control points" if self.sketch_tool == "CONTROL_SPLINE" else "through-points"
                        self.status_message.emit(f"Spline: click {kind}; Enter or right-click finishes, Esc cancels.")
                    if self.sketch_tool == "MOVE":
                        self._begin_move(self.selected_entities)
                    self._arm_dyn()
                else:
                    self._commit_sketch_point((snapped_u, snapped_v))
                self.update()
                return

        # Click on a constraint glyph removes that constraint
        if event.button() == Qt.MouseButton.LeftButton and self._can_select_sketch_entities():
            for rect, cid in self.constraint_badges:
                if rect.contains(x, y):
                    if self.doc.remove_constraint(self.doc.active_sketch.sketch_id, cid):
                        self.status_message.emit(self.doc.last_message)
                    return

        # Press on a sketch element: select it and prepare a drag-move
        if event.button() == Qt.MouseButton.LeftButton and self._can_select_sketch_entities():
            # Check free endpoint dot first (to stretch and connect lines/arcs)
            free_end = self._pick_free_endpoint(x, y)
            if free_end is not None:
                sk = self.doc.active_sketch
                ent = free_end["entity"]
                self._endpoint_drag = {
                    "sketch_id": sk.sketch_id,
                    "entity_id": ent.entity_id,
                    "point_name": free_end["point_name"],
                    "before": sk.to_dict(),
                    "press_uv": self.get_sketch_plane_uv(x, y),
                    "moved": False,
                }
                self.selected_entities = {ent.entity_id}
                self.selection_changed.emit()
                self._press_pos = None
                return

            # Check spline point or tangent handle next
            handle = self._pick_spline_handle(x, y)
            if handle is not None:
                sk = self.doc.active_sketch
                ent = handle["entity"]
                if getattr(ent, "offset_info", None):
                    d_val = ent.offset_info.get("distance", 0.0)
                    self.status_message.emit(f"Offset-kopia ({d_val:g} mm): punkterna styrs av originalet. Klicka på symbolen ⧉ för att koppla loss.")
                    self._press_pos = None
                    return
                if not getattr(ent, "projected", False):
                    self._spline_drag = {
                        "sketch_id": sk.sketch_id,
                        "entity_id": ent.entity_id,
                        "kind": handle["kind"],
                        "index": handle["index"],
                        "handle_sign": handle["handle_sign"],
                        "before": sk.to_dict(),
                        "press_uv": self.get_sketch_plane_uv(x, y),
                        "moved": False,
                    }
                    self._press_pos = None
                    return

            ent = self._pick_entity(x, y)
            if ent is not None:
                if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
                    self.selected_entities ^= {ent.entity_id}   # Shift/Ctrl+click: add or remove one element
                    self._press_pos = None
                    self.selection_changed.emit()
                    self.update()
                    return
                if ent.entity_id not in self.selected_entities:
                    self.selected_entities = {ent.entity_id}
                    self.selection_changed.emit()
                uv = self.get_sketch_plane_uv(x, y)
                if uv is not None and not getattr(ent, "projected", False):   # edges of the body can't be dragged away
                    self._drag = {"press_uv": uv, "press_pos": event.position(), "moved": False, "ent_id": ent.entity_id}
                self.update()
                return

        # Box selection on empty sketch space (Alt+drag orbits instead)
        if (event.button() == Qt.MouseButton.LeftButton and self.doc.active_sketch and self.sketch_tool == "NONE"
                and not self.plane_pick_mode and self.measure is None and self._pick_entity(x, y) is None
                and self._start_rubber(event)):
            return

        if event.button() == Qt.MouseButton.LeftButton and self._box_press(event):
            return

        # Standard Navigation
        if event.button() == Qt.MouseButton.MiddleButton or (event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.is_panning = True
            if event.button() == Qt.MouseButton.LeftButton and not self.doc.active_sketch:
                self._press_pos = event.position()   # Shift+click without moving selects (adds a profile); dragging still pans
        elif event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position()
            if self.nav_mode == "PAN":
                self.is_panning = True
            else:
                self.begin_orbit(event.position().x(), event.position().y())
        elif event.button() == Qt.MouseButton.RightButton:
            self._rpress = event.position()
            self.last_mouse_pos = event.position().toPoint()
            self.is_panning = False
            if hasattr(self, "_rfan_timer"):
                self._rfan_gesture_active = False
                self._rfan_timer.start(180)
    def _on_rfan_timeout(self):
        """Right mouse button held down for 180ms without dragging: open fan menu in gesture mode."""
        if self._rpress is not None and not self.is_panning and not self.plane_pick_mode and not self.edge_pick_mode:
            self._rfan_gesture_active = True
            # Create a synthetic right-click event at current position
            class _SyntheticEvent:
                def __init__(self, pos):
                    self._pos = pos
                def position(self):
                    return self._pos
                def globalPosition(self):
                    return self._pos
            self._dispatch_context_menu(_SyntheticEvent(self._rpress))

    def mouseMoveEvent(self, event):
        x = event.position().x()
        y = event.position().y()

        if hasattr(self, "fan_menu") and self.fan_menu and self.fan_menu.is_open:
            self.last_mouse_pos = event.position().toPoint()
            self.fan_menu.handle_mouse_move(x, y)
            return

        if self._rpress is not None and not self.is_panning and (event.position() - self._rpress).manhattanLength() >= 6:
            if hasattr(self, "_rfan_timer") and self._rfan_timer.isActive():
                self._rfan_timer.stop()
            self.is_panning = True
            self.last_mouse_pos = event.position().toPoint()

        if event.buttons() == Qt.MouseButton.NoButton and self.hover_status_chip(x, y):
            return
        if event.buttons() == Qt.MouseButton.NoButton and self.hover_model_dimension(x, y):
            return

        if self.hole_place_mode:
            if not self.is_orbiting and not self.is_panning:
                self._hole_place_hover(x, y)
            return
        if (self.primitive_handles and not self.is_orbiting and not self.is_panning
                and self.primitive_handles.move(x, y)):
            self.update()
            return
        if not self.is_orbiting and not self.is_panning and self.rotate_handles.move(x, y):
            self.update()
            return
        if self._rubber is not None:
            self._rubber["p1"] = event.position()
            self.update()
            return
        if self.sketch_tool == "ROTATE" and self._rotate_drag is not None:
            self._rotate_drag_to(event, x, y)
            self.update()
            return

        if self.viewcube._press is not None:
            self.viewcube.handle_mouse_move(int(x), int(y), self.width())
            self.update()
            return

        # Check ViewCube hover
        if self.viewcube.handle_mouse_move(int(x), int(y), self.width()):
            self.update()

        if self.move_gizmo:
            g = self.move_gizmo
            if g.get("dragging"):
                cur_proj = self._gizmo_project_mouse(x, y, g["active_axis"])
                delta = self.gizmo_snapped_delta(x, y, g["active_axis"], cur_proj - g["start_proj"])
                self.move_gizmo_dragged.emit(g["active_axis"], delta)
                self.update()
                return
            else:
                hover_ax = self._gizmo_hit(x, y)
                if hover_ax != g.get("hover_axis"):
                    g["hover_axis"] = hover_ax
                    self.setCursor(Qt.CursorShape.OpenHandCursor if hover_ax else Qt.CursorShape.ArrowCursor)
                    self.update()

        if getattr(self, "joint_gizmo", None):
            jg = self.joint_gizmo
            if jg.get("dragging"):
                val = self._joint_gizmo_project_mouse(x, y)
                jg["value"] = val
                if getattr(self, "active_joint_id", None):
                    self.doc.set_joint_value(self.active_joint_id, val, recompute=True)
                self.joint_gizmo_dragged.emit(val)
                self.update()
                return
            else:
                hit = self._joint_gizmo_hit(x, y)
                if hit != jg.get("hover"):
                    jg["hover"] = hit
                    self.setCursor(Qt.CursorShape.OpenHandCursor if hit else Qt.CursorShape.ArrowCursor)
                    self.update()

        if self._handle_drag:
            val = self._handle_value(x, y)
            if val is not None:
                self.extrude_handle["dist"] = val
                self.extrude_handle_dragged.emit(val)
                self.update()
            return
        if self.extrude_handle:
            hover = self._handle_hit(x, y)
            if hover != self._handle_hover:
                self._handle_hover = hover
                self.setCursor(Qt.CursorShape.OpenHandCursor if hover else Qt.CursorShape.ArrowCursor)
                self.update()
        if self._dim_place and self._dim_box is not None:
            uv = self.get_sketch_plane_uv(x, y)
            if uv is not None:
                self._dim_hover_uv = uv
                _kind, measured, label = self._dim_points_kind(self._dim_place, uv[0], uv[1])
                self._dim_box.set_measure(label, measured)
        if self._endpoint_drag is not None:
            self._endpoint_drag_move(event)
            return
        if self._spline_drag is not None:
            self._spline_drag_move(event)
            return
        if self._dim_drag is not None:
            self._dim_drag_move(event)
            return
        if self._drag is not None:
            self._drag_move(event)
            return
        if self.point_pick:
            if not self.is_orbiting and not self.is_panning:
                self._point_pick_hover(x, y)
        elif self.edge_pick_mode:
            if not self.is_orbiting and not self.is_panning:
                self._update_edge_hover(x, y)
        elif self.plane_pick_mode:
            if not self.is_orbiting and not self.is_panning:
                if self.plane_pick_purpose == "offset_surface":
                    self.surface_hover.emit(self._pick_surface(x, y))
                elif self.plane_pick_purpose == "offset_face":
                    self._update_offset_hover(x, y)
                else:
                    self._update_plane_hover(x, y)
        else:
            self._update_profile_hover(x, y)
            if not self.is_orbiting and not self.is_panning:
                self._update_entity_hover(x, y)
                # #208: a sketch profile under the cursor wins over the face it lies on; the face's hover light was
                # drawn over the profile fill, so letters and shapes on a face looked unpickable
                if self._idle_hover_ok() and self.hover_profile is None:
                    self._update_edge_hover(x, y)
                    if self.hover_edge is None and self.hover_face is None and self.hover_surface is None:
                        self._update_idle_plane_hover(x, y)
                    elif self.hover_plane is not None:
                        self.hover_plane = None
                        self.update()
                elif self.hover_edge is not None or self.hover_face is not None or self.hover_surface is not None:
                    if self.hover_edge is not None:
                        self.hover_info_changed.emit(None)
                    self.hover_edge = self.hover_face = self.hover_surface = None
                    self.update()

        # Check Dimension Badge Hover
        prev_hovered = self.hovered_dim_id
        hovered = None
        if self.doc.active_sketch:
            for dim_id, (rect, s_id, d_id, val) in self.dim_badges.items():
                if rect.contains(x, y):
                    hovered = dim_id
                    break

        hovered_constraint_cid = None
        if not hovered and self.doc.active_sketch:
            for rect, cid in getattr(self, "constraint_badges", []):
                if rect.contains(x, y):
                    hovered_constraint_cid = cid
                    break

        self.hovered_dim_id = hovered
        if hovered != prev_hovered:      # say what the dimension measures (Björn #72)
            dim = next((d for d in self.doc.active_sketch.dimensions if d.dim_id == hovered), None) if hovered else None
            if dim is not None:
                QToolTip.showText(event.globalPosition().toPoint(), describe_dimension(dim), self)
            else:
                QToolTip.hideText()
        elif hovered_constraint_cid:
            c = next((c for c in self.doc.active_sketch.constraints if c.cid == hovered_constraint_cid), None)
            if c and c.ctype == "OFFSET":
                ent = self.doc.active_sketch.get_entity(c.refs[0]) if c.refs else None
                d_val = ent.offset_info.get("distance", 0.0) if (ent and getattr(ent, "offset_info", None)) else 0.0
                QToolTip.showText(event.globalPosition().toPoint(), f"Offset-kopia ({d_val:g} mm) — klicka på ⧉ för att koppla loss", self)
            elif c:
                QToolTip.showText(event.globalPosition().toPoint(), f"Villkor: {c.ctype} — klicka för att ta bort", self)

        if hovered or hovered_constraint_cid:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self.sketch_tool in ("LINE", "RECT", "ROUNDED_RECT", "CENTER_RECT", "CENTER_ROUNDED_RECT", "CIRCLE", "SMART_CIRCLE", "ELLIPSE", "POLYGON", "ARC", "CENTER_ARC", "POINT", "SPLINE", "CONTROL_SPLINE", "SLOT", "FILLET", "CHAMFER", "TRIM", "EXTEND", "BREAK", "MIRROR", "OFFSET", "DIMENSION", "MOVE", "TEXT"):
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif not self.doc.active_sketch and not self.edge_pick_mode and not self.plane_pick_mode and self._find_joint_hit(x, y):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

        if hovered != prev_hovered:
            self.update()

        if self.doc.active_sketch and self.sketch_tool == "TEXT":
            self._text_hover(x, y)
        if self.doc.active_sketch and self.sketch_tool == "TRIM":
            self._trim_hover(x, y)
        if self.doc.active_sketch and self.sketch_tool in ("EXTEND", "BREAK"):
            self._extend_or_break_hover(x, y)
        if self.doc.active_sketch and self.sketch_tool == "MIRROR":
            self._mirror_hover(x, y)

        if self.doc.active_sketch and self.sketch_tool in ("FILLET", "CHAMFER"):
            sk = self.doc.active_sketch
            best_c = None
            corners = sk.find_corners()
            if self.sketch_tool == "CHAMFER":       # a chamfer cuts straight: corners of two lines only
                corners = [c for c in corners if c[1].entity_type == "line" and c[2].entity_type == "line"]
            best_d = 16.0  # pixels
            for pt, la, lb, ea, eb in corners:
                scr = self.world_to_screen(sk.plane.uv_to_world(*pt))
                if scr:
                    d = math.hypot(x - scr[0], y - scr[1])
                    if d < best_d:
                        best_d = d
                        best_c = (pt, la, lb)
            signs = None
            if self.sketch_tool == "FILLET":        # inner corners where lines cross, or meet a circle or ellipse
                uv_now = self.get_sketch_plane_uv(x, y)
                for pt, la, lb in self._sketch_crossings(sk):
                    scr = self.world_to_screen(sk.plane.uv_to_world(*pt))
                    if scr and uv_now is not None:
                        d = math.hypot(x - scr[0], y - scr[1])
                        if d < best_d:
                            best_d, best_c = d, (pt, la, lb)
                            signs = self._fillet_quadrant(pt, la, lb, uv_now, d)
            if best_c != self.fillet_hover_corner or signs != self.fillet_hover_signs:
                self.fillet_hover_corner = best_c
                self.fillet_hover_signs = signs
                self.update()

        # Active sketch snapping and preview tracking
        if self.doc.active_sketch and self.sketch_tool != "NONE":
            uv = self.get_sketch_plane_uv(x, y)
            if uv is not None:
                enable_grid = self.sketch_palette.chk_snap_grid.isChecked()
                enable_pts = self.sketch_palette.chk_snap_points.isChecked()
                if self.sketch_tool in _INFER_TOOLS and _ctrl_held():
                    enable_pts = False         # SolidWorks: Ctrl while drawing = no snaps and no relations
                grid_step = self.grid_step() if enable_grid else 0.0

                snap_res = SketchSnapper.snap(
                    raw_uv=uv,
                    sketch=self.doc.active_sketch,
                    start_uv=self.sketch_start_uv,
                    snap_distance=max(0.3, min(8.0, self._entity_tolerance() * 1.25)),  # ~10 screen px
                    reference_segments=self._reference_segments(),
                    grid_step=grid_step,
                    enable_grid_snap=enable_grid,
                    enable_geom_snap=enable_pts,
                    infer=self.sketch_tool in _INFER_TOOLS,
                    hint_line=self.doc.active_sketch.get_entity(self._hint_line) if self._hint_line else None,
                )
                snap_res = self._direction_lock(event, uv, snap_res)
                if (self.sketch_tool == "ARC" and self.sketch_start_uv is not None and self.sketch_second_uv is not None
                        and snap_res.snap_type in ("NONE", "GRID")):   # a real snap point wins over the magnet
                    mid = snap_tangent_arc(self.sketch_start_uv, self.sketch_second_uv, snap_res.uv,
                                           self.doc.active_sketch.entities, self._reference_segments())
                    if mid is not None:
                        snap_res = SnapResult(uv=mid, snap_type="TANGENT")
                self.active_snap = snap_res
                self._note_hint_line(snap_res)
                if (self.sketch_tool == "CENTER_ARC" and self.sketch_start_uv is not None
                        and self.sketch_second_uv is not None):  # follow the mouse round: an arc past 180 degrees
                    from omacad.model.sketch_entities import sweep_step
                    last = getattr(self, "_center_arc_last", self.sketch_second_uv)
                    self._center_arc_sweep = getattr(self, "_center_arc_sweep", 0.0) + sweep_step(self.sketch_start_uv, last, snap_res.uv)
                    self._center_arc_last = snap_res.uv
                if self.sketch_tool == "SMART_CIRCLE":
                    if not self.hasFocus():
                        self.setFocus()
                    self.smart.mouse = uv
                    self.smart.segments = self._smart_segments()
                self.sketch_current_uv = snap_res.uv
                self._raw_mouse_uv = snap_res.uv
                self._refresh_dyn()
                self.update()
        else:
            if self.active_snap is not None:
                self.active_snap = None
                self.update()

        dx = x - self.last_mouse_pos.x()
        dy = y - self.last_mouse_pos.y()
        self.last_mouse_pos = event.position().toPoint()

        if self.is_orbiting:
            self.orbit_by(dx, dy)
            self.solid_bar.hide()
            self.update()
        elif self.is_panning:
            # Move target along camera's right and up vectors
            proj, view, _ = self.get_matrices()
            inv_view = np.linalg.inv(view)
            right = inv_view[:3, 0]
            up = inv_view[:3, 1]

            pan_speed = self.distance * 0.0018
            self.target -= right * (dx * pan_speed)
            self.target += up * (dy * pan_speed)
            self.solid_bar.hide()
            self.update()
