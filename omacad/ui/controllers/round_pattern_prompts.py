"""Grouped MainWindow tool prompt workflows."""

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox
from omacad.ui.dialogs import RoundEdgesDialog, PatternDialog
from omacad.ui.controllers.prompt_guards import leaves_sketch


class RoundPatternPromptsMixin:
    _texture_kind = "honeycomb"     # the Surface Texture type used last
    """RoundPattern prompt workflows for MainWindow."""

    def _connect_debounced_preview(self, dlg, preview_fn, interval_ms: int = 50, throttle: bool = False):
        """Connects `dlg.changed` to `preview_fn` via a single-shot QTimer (debounced) while running `preview_fn`
        in interactive quality mode. Throttling keeps previews updating during continuous dragging."""
        from omacad.model import quality
        timer = QTimer(dlg)
        timer.setSingleShot(True)
        timer.setInterval(interval_ms)

        def _fire():
            prev = quality.is_interactive_mode()
            quality.set_interactive_mode(True)
            try:
                preview_fn()
            finally:
                quality.set_interactive_mode(prev)

        timer.timeout.connect(_fire)
        if throttle:
            dlg.changed.connect(lambda: timer.start() if not timer.isActive() else None)
        else:
            dlg.changed.connect(timer.start)
        dlg.finished.connect(lambda *_: timer.stop())     # no preview after OK/Cancel
        return timer

    @leaves_sketch
    def prompt_round_edges(self, kind: str = "fillet", edges=None):
        """Fillet / Chamfer: click edges (outside or inside corners), type the size, OK."""
        if edges is None and getattr(self.viewport, "selected_faces", None):
            fe = []
            for item in self.viewport.selected_faces:
                body_id = item[0] if isinstance(item, tuple) else getattr(item, "body_id", "")
                face_obj = item[1] if isinstance(item, tuple) else item
                body = self.doc.bodies.get(body_id)
                if body is not None and hasattr(face_obj, "normal"):
                    fe.extend(self.viewport._edges_of_face(face_obj, body))
            if fe:
                edges = fe
        elif edges is None and self.viewport.selected_edges and not self.viewport.edge_pick_mode:
            edges = list(self.viewport.selected_edges)      # clicked before the tool was started
        if getattr(self, "_round_dlg", None) is not None:
            self._round_dlg.raise_()
            return
        if not any(b.edges for b in self.doc.bodies.values()):
            QMessageBox.information(self, "Fillet / Chamfer", "There are no straight edges between flat faces to round yet.")
            return
        self.doc.hide_used_sketches()  # finished sketches only get in the way of picking edges
        self.doc.notify_changed()
        self.viewport.clear_face_selection()
        dlg = RoundEdgesDialog(self.viewport, kind, embedded=True)
        self.dock(dlg)
        self._round_dlg = dlg
        self.viewport.begin_edge_pick()
        self.status_label.setText("Fillet/Chamfer: click an edge (joined edges follow, double-click = loop, Shift+double-click = loop on the other face, X or Alt = see-through, Ctrl+click = remove, Backspace = undo last, Ctrl+Backspace = clear). Esc cancels.")

        # A green check next to the arrow: accepts the Fillet/Chamfer without moving the mouse to OK (Björn #160)
        from omacad.ui.apply_button import add_apply_button

        def arrow_tip():
            h = self.viewport.extrude_handle
            if not h:
                return None
            return self.viewport.world_to_screen(np.asarray(h["origin"], dtype=float)
                                                 + np.asarray(h["axis"], dtype=float) * float(h["dist"]))

        add_apply_button(self.viewport, dlg, arrow_tip)

        def update_arrow():
            edges = self.viewport.selected_edges
            if edges:
                e0 = edges[0]
                if hasattr(e0, "p0") and hasattr(e0, "p1"):
                    mid = (np.asarray(e0.p0) + np.asarray(e0.p1)) * 0.5
                    d1 = getattr(e0, "d1", None)
                    d2 = getattr(e0, "d2", None)
                    if d1 is not None and d2 is not None:
                        # If edge has a vertical face / downward cut direction, point straight along Z (up/down)
                        # so the arrow moves vertically on screen rather than diagonally from the side.
                        if abs(d1[2]) > 0.1 and abs(d2[2]) < 0.1:
                            axis = np.array([0.0, 0.0, float(np.sign(d1[2]))])
                        elif abs(d2[2]) > 0.1 and abs(d1[2]) < 0.1:
                            axis = np.array([0.0, 0.0, float(np.sign(d2[2]))])
                        elif abs(d1[2]) > 0.1 or abs(d2[2]) > 0.1:
                            sz = float(np.sign(d1[2] + d2[2]))
                            axis = np.array([0.0, 0.0, sz if sz != 0 else -1.0])
                        else:
                            # Both are horizontal (e.g. vertical edge): bisector into material
                            axis = np.asarray(d1) + np.asarray(d2)
                            if not getattr(e0, "convex", True):
                                axis = -axis  # for inside corner, cut/fill bisector
                            n_axis = np.linalg.norm(axis)
                            axis = axis / n_axis if n_axis > 1e-6 else np.array([0.0, 0.0, 1.0])
                    else:
                        axis = np.array([0.0, 0.0, -1.0])
                elif hasattr(e0, "center") and hasattr(e0, "radius"):
                    # Circular edge: pick a point on the circle towards the camera or top
                    u, v_ = e0._basis() if hasattr(e0, "_basis") else (np.array([1., 0., 0.]), np.array([0., 1., 0.]))
                    mid = np.asarray(e0.center) + u * float(e0.radius)
                    # Bisector into the cut: radial inward plus wall inward
                    wall_inward = -np.asarray(e0.axis) * e0.s2
                    if abs(wall_inward[2]) > 0.1:
                        axis = np.array([0.0, 0.0, float(np.sign(wall_inward[2]))])
                    else:
                        rad_inward = -u if e0.s1 < 0 else u
                        axis = rad_inward + wall_inward
                        n_axis = np.linalg.norm(axis)
                        axis = axis / n_axis if n_axis > 1e-6 else np.array([0.0, 0.0, 1.0])
                elif hasattr(e0, "c"):
                    mid = np.asarray(e0.c)
                    axis = np.asarray(getattr(e0, "n", [0.0, 0.0, 1.0]))
                elif hasattr(e0, "pts") and len(e0.pts):
                    mid = np.mean(e0.pts, axis=0)
                    axis = np.asarray(getattr(e0, "n", [0.0, 0.0, 1.0]))
                else:
                    mid = np.array([0.0, 0.0, 0.0])
                    axis = np.array([0.0, 0.0, 1.0])
                if dlg.spn_size.value() < 0:
                    axis = -axis
                self.viewport.set_extrude_handle(mid, axis, max(0.5, abs(dlg.spn_size.value())), color=(0.10, 0.75, 1.0))
            else:
                self.viewport.clear_extrude_handle()

        radius_sets = []      # [{"edges": [...], "size": r}]: edges kept with their own radius (Fusion's "+")

        def all_edges():
            """(edges, their sizes or None): the kept sets, then the edges picked now with the dialog's size."""
            kept = [(e, rs["size"]) for rs in radius_sets for e in rs["edges"]]
            now = [e for e in self.viewport.selected_edges if not any(e.same_as(k) for k, _ in kept)
                   if hasattr(e, "same_as")]
            edges = [e for e, _ in kept] + now
            if not radius_sets:
                return edges, None
            size = dlg.spn_size.value()
            return edges, [z for _, z in kept] + [size] * len(now)

        def preview():
            from omacad.model.timeline import FilletFeature
            from omacad.model.features.base import Body
            dlg.set_count(len(self.viewport.selected_edges))
            edges, edge_sizes = all_edges()
            if not edges:
                self.viewport.fillet_rail_offset = 0.0
                self.viewport.set_display_override(None)
                update_arrow()
                return
            # Like Fusion: run the real step on copies of the bodies and draw the finished result in their place
            # (the originals keep their edges, so picking goes on working).
            tmp_bodies = {}
            for bid, b in self.doc.bodies.items():
                t = Body(bid, b.name, b.manifold, edges=list(b.edges), brep=b.brep)   # B-rep: preview = the real result
                t.update_render_mesh = lambda: None
                tmp_bodies[bid] = t

            class _TmpDoc:
                bodies = tmp_bodies

            v = dlg.values()
            tmp = FilletFeature("preview", "preview", [e.ref() for e in edges], v["size"], v["kind"],
                                v["chamfer_type"], v["size2"], v["angle"], v["flip"], edge_sizes=edge_sizes)
            try:
                tmp.execute(_TmpDoc)
            except Exception as ex:
                self.viewport.fillet_rail_offset = 0.0
                self.viewport.set_display_override(None)
                self.status_label.setText(f"Fillet/Chamfer: {ex or 'these edges cannot be rounded with that size.'}")
                update_arrow()
                return
            changed = {bid: t.manifold for bid, t in tmp_bodies.items()
                       if t.manifold is not self.doc.bodies[bid].manifold}
            self.viewport.fillet_rail_offset = max(0.0, float(v["size"]))
            self.viewport.set_display_override(changed)
            if tmp.skipped:
                self.status_label.setText(f"Fillet/Chamfer: {tmp.skipped} edge(s) cannot be rounded with that size.")
            update_arrow()

        def on_handle_drag(val: float):
            if dlg.kind() == "fillet" and dlg.spn_size.value() < 0:
                v = -max(0.2, abs(val))
            else:
                v = max(0.2, val)
            dlg.spn_size.setValue(round(v, 2))

        def on_cancel_pick():
            dlg.reject()

        def on_finished(result):
            self.viewport.fillet_rail_offset = 0.0
            self.viewport.edges_selection_changed.disconnect(preview)
            self.viewport.edge_pick_cancelled.disconnect(on_cancel_pick)
            try:
                self.viewport.extrude_handle_dragged.disconnect(on_handle_drag)
            except (RuntimeError, TypeError):
                pass
            self.viewport.clear_extrude_handle()
            self.viewport.set_display_override(None)
            self.viewport.edge_tangent_chain = True
            picked, edge_sizes = all_edges()
            edges = [e.ref() for e in picked]
            self._round_dlg = None
            dlg.deleteLater()
            self.inspector.undock_tool()
            self.viewport.end_edge_pick()
            self.viewport.set_preview(None)
            if result and edges:
                v = dlg.values()
                spin = v.pop("size")
                feat = self.doc.add_fillet(edges, spin, v.pop("kind"), exprs=dlg.get_expressions(), edge_sizes=edge_sizes, **v)
                note = f" ({feat.skipped} edge(s) could not be rounded)" if feat.skipped else ""
                radii = ", ".join(f"{z:g}" for z in sorted(set(edge_sizes), reverse=True)) if edge_sizes else f"{spin:g}"
                self.status_label.setText(f"{feat.name}: {len(edges)} edge(s), {radii} mm.{note}")
            elif result:
                self.status_label.setText("No edges were selected.")

        def on_chain(on: bool):
            self.viewport.edge_tangent_chain = on

        def on_add_set():
            kept = [e for rs in radius_sets for e in rs["edges"]]
            new = [e for e in self.viewport.selected_edges if not any(e.same_as(k) for k in kept)]
            if not new:
                return
            radius_sets.append({"edges": new, "size": abs(dlg.spn_size.value())})
            dlg.add_set_row(len(new), dlg.spn_size.value())
            self.viewport.selected_edges = []
            self.viewport.edges_selection_changed.emit()
            self.status_label.setText(f"Kept {len(new)} edge(s) at {abs(dlg.spn_size.value()):g} mm. "
                                      "Pick the next edges and set their radius.")

        def on_set_size(index: int, value: float):
            radius_sets[index]["size"] = value
            preview()

        def on_set_removed(index: int):
            radius_sets.pop(index)
            preview()

        dlg.add_set_requested.connect(on_add_set)
        dlg.set_size_changed.connect(on_set_size)
        dlg.set_removed.connect(on_set_removed)

        dlg.tangent_chain_toggled.connect(on_chain)
        self.viewport.edges_selection_changed.connect(preview)
        self.viewport.edge_pick_cancelled.connect(on_cancel_pick)
        self.viewport.extrude_handle_dragged.connect(on_handle_drag)
        self._connect_debounced_preview(dlg, preview)
        dlg.finished.connect(on_finished)
        dlg.show()
        if edges:   # started from a right-click on an edge or face
            self.viewport.selected_edges = list(edges)
            self.viewport.edges_selection_changed.emit()

    def prompt_press_pull(self):
        """Press Pull (Q): Extrude, Offset Face or Fillet, whichever fits what is selected; else what is under the
        pointer; else the next click chooses."""
        vp, doc = self.viewport, self.doc
        if self._active_tool_title() or vp.is_busy():
            self.status_label.setText("Finish or cancel the open tool first (Esc).")
            return
        if doc.active_sketch is not None:
            self.on_finish_sketch()
        context = self.ribbon.selection_context()
        if context not in ("profile", "edges", "face", "curved_face") and vp.underMouse():
            if vp.hover_profile is not None:
                doc.selected_profile, doc.selected_extra = vp.hover_profile, []
                context = "profile"
            elif vp.hover_edge is not None or vp.hover_face is not None or vp.hover_surface is not None:
                at = vp.last_mouse_pos
                if vp.select_solid_at(at.x(), at.y()):
                    context = self.ribbon.selection_context()
        if context == "profile":
            self.prompt_extrude()
        elif context == "edges":
            self.prompt_round_edges("fillet")
        elif context in ("face", "curved_face"):
            self.prompt_offset_face()
        else:
            vp.arm_press_pull()

    @leaves_sketch
    def prompt_offset_face(self, face=None):
        """Offset Face: move flat faces, or change the radius of holes and pins (tolerances for threads and fits)."""
        from omacad.model.features.offset_face import OffsetFaceFeature, face_to_ref
        from omacad.ui.dialogs import OffsetFaceDialog
        preselected = []
        if face is not None:
            preselected.append(("", face))
        elif getattr(self.viewport, "selected_faces", None):
            for item in self.viewport.selected_faces:
                b_id = item[0] if isinstance(item, tuple) else getattr(item, "body_id", "")
                f_item = item[1] if isinstance(item, tuple) else item
                preselected.append((b_id, f_item))
            if getattr(self.viewport, "clear_face_selection", None):
                self.viewport.clear_face_selection()
        if not self.doc.bodies:
            QMessageBox.information(self, "Offset Face", "Create a 3D body first.")
            return
        if self.inspector.current_tool_dlg is not None:
            return
        dlg = OffsetFaceDialog(self, embedded=True, doc=self.doc)
        self.dock(dlg)
        vp = self.viewport
        hidden = [None]    # the body whose preview replaces it
        handle_state = {"selection": None, "frame": None}

        def sync_handle():
            selection = (dlg.body_id, tuple(id(ref) for ref in dlg.faces))
            if selection != handle_state["selection"]:
                body = self.doc.bodies.get(dlg.body_id)
                handle_state["frame"] = dlg.drag_frame(body) if body is not None else None
                handle_state["selection"] = selection
            frame = handle_state["frame"]
            if frame is None:
                vp.clear_extrude_handle()
            else:
                vp.set_extrude_handle(*frame, dlg.distance(), show_value=True)

        def on_handle_drag(value):
            dlg.spn_dist.set_expression(str(value))

        def show_body():
            if hidden[0] in self.doc.bodies:
                self.doc.bodies[hidden[0]].visible = True
            hidden[0] = None

        def refresh_preview():
            vp.highlighted_faces = []
            dlg.set_note("")
            body = self.doc.bodies.get(dlg.body_id)
            if body is None or not dlg.faces:
                show_body()
                vp.shell_target_body_id = ""
                vp.set_preview(None)
                return
            vp.highlighted_faces = dlg.highlights(body)
            thread = self.doc.thread_faces(dlg.faces)
            result, skipped = OffsetFaceFeature.compute(body.manifold, thread or dlg.faces, dlg.distance(), self.doc)
            body.visible = False
            hidden[0] = body.body_id
            vp.shell_target_body_id = body.body_id
            vp.set_preview(result, "new_body")
            if thread is not None:
                feat = next(f for f in self.doc.timeline.features if f.feature_id == thread[0]["thread_id"])
                d = dlg.distance()
                dlg.set_note(f"{feat.name}: only {body.name} changes, {abs(d):g} mm "
                             f"{'more material (tighter)' if d > 0 else 'more room (looser)'} on the thread.")
                self.status_label.setText(f"Offset Face: the thread of {feat.name} on {body.name}.")
            elif skipped:
                self.status_label.setText(f"Offset Face: {skipped} face(s) could not be moved by this distance.")

        def on_picked(ref, body_id):
            if not dlg.toggle(ref, body_id):
                self.status_label.setText("Offset Face: all faces must belong to the same body.")

        def on_finished(result):
            timer.stop()                    # a pending preview would hide the rebuilt body again
            vp.offset_face_picked.disconnect(on_picked)
            vp.extrude_handle_dragged.disconnect(on_handle_drag)
            vp.clear_extrude_handle()
            faces, body_id, dist = list(dlg.faces), dlg.body_id, dlg.distance()
            exprs = dlg.get_expressions()
            show_body()
            vp.shell_target_body_id = ""
            vp.end_plane_pick()
            vp.set_preview(None)
            self.inspector.undock_tool()
            dlg.deleteLater()
            if result and faces:
                feat = self.doc.add_offset_face(body_id, faces, dist, exprs=exprs)
                note = f" ({feat.skipped} could not be moved)" if getattr(feat, "skipped", 0) else ""
                self.status_label.setText(f"Offset Face: {len(faces)} face(s) moved {dist:g} mm{note}.")
            else:
                self.status_label.setText("Offset Face cancelled." if not result else "No faces were selected.")
            vp.update()

        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(60)
        timer.timeout.connect(refresh_preview)
        dlg.changed.connect(timer.start)
        dlg.changed.connect(sync_handle)
        dlg.finished.connect(on_finished)
        vp.offset_face_picked.connect(on_picked)
        vp.extrude_handle_dragged.connect(on_handle_drag)
        vp.begin_plane_pick("offset_face")
        self.status_label.setText("Push / Pull: select a face, drag the arrow out to add material or in to remove it. Enter applies; Esc cancels.")
        from omacad.ui.apply_button import add_apply_button, face_ref_anchor, arrow_anchor
        add_apply_button(vp, dlg, lambda: arrow_anchor(vp) or face_ref_anchor(vp, lambda: dlg.faces),
                         fields=[("Distance:", dlg.spn_dist)])
        for b_id, f in preselected:
            target_body_id = b_id or (getattr(f, "body_id", "") if not isinstance(f, dict) else f.get("body_id", ""))
            if not target_body_id and len(self.doc.bodies) == 1:
                target_body_id = next(iter(self.doc.bodies))
            body = self.doc.bodies.get(target_body_id) if target_body_id else None
            ref = face_to_ref(f, body)
            if ref is not None:
                dlg.toggle(ref, target_body_id)
        dlg.show()

    @leaves_sketch
    def prompt_surface_texture(self, target_body_id: str = "", face=None):
        """Surface Texture: cells, a knurl or Japandi ribs on picked faces, wavy slices on a whole body; live preview of the result.
        A face from a right-click starts on Cells with that face, a body from the tree on Wavy Slices."""
        import manifold3d as m3d
        from omacad.model.features.offset_face import plane_face_ref
        from omacad.ui.dialogs.surface_texture_dlg import BODY_TEXTURES, SurfaceTextureDialog, outer_round, preview_texture
        if not self.doc.bodies:
            QMessageBox.information(self, "Surface Texture", "Create a 3D body first.")
            return
        if self.inspector.current_tool_dlg is not None:
            return
        kind = "honeycomb" if face is not None else "wavy_slices" if target_body_id else self._texture_kind
        dlg = SurfaceTextureDialog(self.doc, self, kind=kind, body_id=target_body_id, embedded=True)
        self.dock(dlg)
        self.doc.hide_used_sketches()
        vp = self.viewport
        hidden = set()     # the bodies whose preview replaces them

        def show_body():
            for bid in list(hidden):
                if bid in self.doc.bodies:
                    self.doc.bodies[bid].visible = True
            hidden.clear()
            vp.shell_target_body_ids = set()

        def refresh_preview():
            kind = dlg.kind()
            on_faces = kind not in BODY_TEXTURES
            if on_faces:
                groups = [(bid, bfaces) for bid, bfaces in dlg.faces_per_body() if bid in self.doc.bodies and bfaces]
                if not groups:
                    show_body()
                    vp.shell_target_body_id = ""
                    vp.set_preview(None)
                    dlg.lbl_info.setText("")
                    return
                show_body()
                results, infos = [], []
                for bid, bfaces in groups:
                    body = self.doc.bodies[bid]
                    try:
                        res, info = preview_texture(kind, body.manifold, bfaces, dlg.params())
                    except ValueError as e:
                        res, info = body.manifold, str(e)
                    body.visible = False
                    hidden.add(bid)
                    results.append(res)
                    if info and info not in infos:
                        infos.append(info)
                vp.shell_target_body_id = groups[0][0]
                vp.shell_target_body_ids = set(hidden)
                vp.set_preview(results[0] if len(results) == 1 else m3d.Manifold.compose(results), "new_body")
                dlg.lbl_info.setText(" ".join(infos))
                return
            body = self.doc.bodies.get(dlg.target_body_id())
            if body is None:
                show_body()
                vp.shell_target_body_id = ""
                vp.set_preview(None)
                dlg.lbl_info.setText("")
                return
            if hidden != {body.body_id}:
                show_body()
            try:
                result, info = preview_texture(kind, body.manifold, dlg.faces, dlg.params())
            except ValueError as e:         # values that give no body: show the body as it is, and say why
                result, info = body.manifold, str(e)
            body.visible = False
            hidden.add(body.body_id)
            vp.shell_target_body_id = ""
            vp.shell_target_body_ids = set()
            vp.set_preview(result, "new_body")
            dlg.lbl_info.setText(info)

        def set_pick_mode(kind):
            if kind in BODY_TEXTURES:
                vp.shell_target_body_id = ""
                vp.end_plane_pick()
            else:
                vp.begin_plane_pick("offset_face")   # the same face picking as Offset Face
            self.status_label.setText("Surface Texture: pick what to texture, choose the settings, OK. Esc cancels.")

        def on_picked(ref, body_id):
            if dlg.kind() == "knurl" and not outer_round(ref):
                self.status_label.setText("Knurl: only outer round and curved faces can take a knurl.")
            elif dlg.kind() == "japandi" and not outer_round(ref):
                self.status_label.setText("Japandi: only outer round and curved faces can take ribs.")
            elif ref.get("kind") not in ("plane", "cylinder", "surface"):
                self.status_label.setText("Cells: only flat, cylindrical and curved faces can take cells.")
            elif not dlg.toggle(ref, body_id):
                self.status_label.setText("Surface Texture: all faces must belong to the same body.")

        def add_step(kind, body_id, faces, params, exprs):
            if kind == "honeycomb":
                feat = self.doc.add_honeycomb(body_id, faces, exprs=exprs, **params)
                return f"Cells: {feat.cells} cells cut in {len(faces)} face(s)."
            if kind == "knurl":
                feat = self.doc.add_knurl(body_id, faces, exprs=exprs, **params)
                return f"Knurl: {feat.teeth} teeth per turn in {len(faces)} face(s)."
            if kind == "japandi":
                feat = self.doc.add_japandi(body_id, faces, exprs=exprs, **params)
                return f"Japandi: {feat.ribs} ribs per turn in {len(faces)} face(s)."
            feat = self.doc.add_wavy_slices(body_id, exprs=exprs, **params)
            return f"Created {feat.name}."

        def on_finished(result):
            timer.stop()                    # a pending preview would hide the rebuilt body again
            vp.offset_face_picked.disconnect(on_picked)
            vp.body_clicked.disconnect(dlg.on_body_clicked)
            kind, faces, body_id, params, exprs = dlg.kind(), list(dlg.faces), dlg.target_body_id(), dlg.params(), dlg.get_expressions()
            groups = dlg.faces_per_body()
            show_body()
            vp.shell_target_body_id = ""
            vp.end_plane_pick()
            vp.set_preview(None)
            self.inspector.undock_tool()
            dlg.deleteLater()
            if not result:
                self.status_label.setText("Surface Texture cancelled.")
            elif kind not in BODY_TEXTURES and not faces:
                self.status_label.setText("No faces were selected.")
            else:
                self._texture_kind = kind
                try:
                    if kind not in BODY_TEXTURES and len(groups) > 1:
                        msgs = [add_step(kind, bid, bfaces, params, exprs) for bid, bfaces in groups]
                        self.status_label.setText(" ".join(msgs))
                    else:
                        self.status_label.setText(add_step(kind, body_id, faces, params, exprs))
                except ValueError as e:
                    self.status_label.setText(f"Surface Texture: {e}")
            vp.update()

        timer = self._connect_debounced_preview(dlg, refresh_preview, interval_ms=80)
        dlg.kind_changed.connect(set_pick_mode)
        dlg.finished.connect(on_finished)
        vp.offset_face_picked.connect(on_picked)
        vp.body_clicked.connect(dlg.on_body_clicked)
        from omacad.ui.apply_button import add_apply_button, face_ref_anchor, preview_anchor
        add_apply_button(
            vp, dlg,
            lambda: preview_anchor(vp) if dlg.kind() in BODY_TEXTURES else face_ref_anchor(vp, lambda: dlg.faces)
        )
        set_pick_mode(kind)
        if face is not None:
            if isinstance(face, dict):
                dlg.toggle({k: v for k, v in face.items() if k != "body_id"}, face.get("body_id", ""))
            else:
                dlg.toggle(plane_face_ref(face), face.body_id)
        refresh_preview()
        dlg.show()

    @leaves_sketch
    def prompt_pattern(self, kind=None):
        """Copy what some steps did: evenly spaced, mirrored around the body, or around an axis."""
        from omacad.model.timeline import PatternFeature
        existing = getattr(self, "_pattern_dlg", None)
        if existing is not None:
            import shiboken6
            if not shiboken6.isValid(existing):
                existing = self._pattern_dlg = None
        if existing is not None:
            if kind in existing.KINDS:
                existing.cmb_kind.setCurrentIndex(existing.KINDS.index(kind))
            existing.raise_()
            return
        if not any(f.feature_type != "pattern" for f in self.doc.timeline.features):
            QMessageBox.information(self, "Pattern / Mirror", "Make something first (for example a hole), then copy it.")
            return
        self.doc.timeline.recompute(self.doc)  # fresh before/after states of every step
        dlg = PatternDialog(self.doc, self)
        self._pattern_dlg = dlg
        if kind in dlg.KINDS:
            dlg.cmb_kind.setCurrentIndex(dlg.KINDS.index(kind))
        if kind == "circular":
            dlg.setWindowTitle("Circular Feature Pattern")
            dlg.spn_count1.setValue(12)
        dlg.bind_axis_picker(self.viewport)
        dlg.bind_timeline(self.timeline_bar)

        def preview():
            try:
                _preview()
            except Exception as exc:  # a failed preview must never kill the panel (#223)
                import traceback
                from omacad import applog
                applog.log("ERROR", "Pattern preview: " + traceback.format_exc())
                try:
                    dlg.lbl_info.setText(f"Preview failed: {exc}")
                    self.viewport.set_preview(None)
                except RuntimeError:
                    pass

        def _preview():
            ids = dlg.source_ids()
            if not ids:
                dlg.lbl_info.setText("Tick the steps to copy (for example the hole's sketch, cut and chamfer).")
                self.viewport.set_preview(None)
                return
            if dlg.kind() == "circular" and dlg.cmb_rotation.currentIndex() == 3 and dlg.picked_direction is None:
                dlg.lbl_info.setText("Pick a circular edge or cylinder for the rotation axis.")
                self.viewport.set_preview(None)
                return
            feat = PatternFeature("tmp", "tmp", ids, dlg.kind(), **dlg.get_params())
            solid, op, extra, copies = None, "cut", None, 0
            for bid in list(self.doc.bodies):
                res = feat.compute(self.doc, bid)
                if res is None:
                    continue
                rem, add = res
                copies = feat.copies
                solid, op = (rem, "cut") if rem is not None else (add, "join")
                extra = add if rem is not None else None
                break
            info = f"{copies} copies will be made." if solid is not None \
                else "Nothing to copy with these settings (the chosen steps changed nothing, or it is already symmetric)."
            used = getattr(feat, "margin_used", None)
            if dlg.kind() == "fill" and used is not None and used < dlg.spn_margin.value() - 1e-2:
                info += f" Margin held to {used:.1f} mm, the original's own distance to the edge."
            dlg.lbl_info.setText(info)
            self.viewport.set_preview(solid, op, extra=extra, extra_op="join")

        def on_step_clicked(point):
            """Click on the thing to copy: tick the step that made that surface (and its sketch)."""
            idx = self.doc.step_at_point(point)
            if idx is None:
                self.status_label.setText("Pattern: no step claims that spot. Tick the steps in the list instead.")
                return
            feat = self.doc.timeline.features[idx]
            wanted = {feat.feature_id}
            sk_id = getattr(feat, "sketch_id", None)
            wanted |= {f.feature_id for f in self.doc.timeline.features if f.feature_type == "sketch" and sk_id and f.feature_id == sk_id}
            items = [dlg.lst.item(i) for i in range(dlg.lst.count())]
            main_item = next((it for it in items if it.data(Qt.ItemDataRole.UserRole) == feat.feature_id), None)
            state = Qt.CheckState.Unchecked if main_item is not None and main_item.checkState() == Qt.CheckState.Checked \
                else Qt.CheckState.Checked
            for item in items:
                if item.data(Qt.ItemDataRole.UserRole) in wanted:
                    item.setCheckState(state)
            self.status_label.setText(f"Pattern: {feat.name} is {'no longer' if state == Qt.CheckState.Unchecked else 'now'} part of the copy "
                                      "(click it again to toggle).")

        timer = self._connect_debounced_preview(dlg, preview)
        self.dock(dlg)
        from omacad.ui.apply_button import add_apply_button, preview_anchor
        add_apply_button(self.viewport, dlg, lambda: preview_anchor(self.viewport) if dlg.source_ids() else None)
        self.viewport.pick_step_mode = True
        self.viewport.step_point_clicked.connect(on_step_clicked)

        self.status_label.setText("Circular Pattern: choose the rib and its fillet in the timeline or list; set the axis and total quantity."
                                  if kind == "circular" else
                                  "Pattern / Mirror: click features in the timeline or 3D view, or tick steps in the list.")
        preview()

        def on_finished(ok):
            timer.stop()
            self._pattern_dlg = None
            self.viewport.pick_step_mode = False
            try:
                self.viewport.step_point_clicked.disconnect(on_step_clicked)
            except Exception:
                pass
            self.viewport.set_preview(None)
            self.inspector.undock_tool()
            if ok and dlg.source_ids():
                feat = self.doc.add_pattern(dlg.source_ids(), dlg.kind(), exprs=dlg.get_expressions(), **dlg.get_params())
                self.status_label.setText(f"{feat.name}: {feat.copies} copies.")

        dlg.finished.connect(on_finished)
        dlg.show()
