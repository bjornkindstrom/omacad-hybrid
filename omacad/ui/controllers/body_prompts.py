"""Grouped MainWindow tool prompt workflows."""

from typing import Any
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QMessageBox, QColorDialog, QPushButton, QDialogButtonBox
from omacad.model.timeline import ShellFeature
from omacad.ui.dialogs import CombineDialog, SplitBodyDialog, ShellDialog, MoveBodyDialog, JointDialog
from omacad.model.features.joint import infer_joint_from_edge, JointFeature
from omacad.ui.controllers.prompt_guards import leaves_sketch


class BodyPromptsMixin:
    """Body prompt workflows for MainWindow."""

    @leaves_sketch
    def prompt_make_lid(self):
        from omacad.ui.dialogs.lid_dlg import LidDialog
        from omacad.model.features.lid import LidFeature
        if not self.doc.bodies:
            QMessageBox.information(self, "Make a lid", "Create or import a body first.")
            return
        dlg = LidDialog(self.doc, self)
        dlg.attach(self.viewport)
        self.dock(dlg)

        def preview():
            bid, params = dlg.values()
            try:
                shape, marks = LidFeature("preview", "Lid", bid, **params).checked(self.doc.bodies[bid].manifold)
                self.viewport.set_preview(shape, "new_body", extra=marks, extra_op="cut")
                dlg.btn_ok.setEnabled(True)
                dlg.message.setText("Separate slip-over lid. Clearance is per side. "
                                    + ("A matching groove is cut into the body." if params.get("groove")
                                       and params.get("grip") in ("barbs", "bead") else "The source stays intact."))
            except (ValueError, RuntimeError, KeyError) as exc:
                self.viewport.set_preview(None)
                dlg.btn_ok.setEnabled(False)
                dlg.message.setText(str(exc))

        def finished(result):
            self.viewport.body_clicked.disconnect(dlg.select_body)
            self.viewport.set_preview(None)
            self.inspector.undock_tool()
            if result:
                bid, params = dlg.values()
                try:
                    self.doc.add_lid(bid, **params)
                except (ValueError, RuntimeError) as exc:
                    QMessageBox.warning(self, "Make a lid", str(exc))
        self.viewport.body_clicked.connect(dlg.select_body)
        dlg.changed.connect(preview)
        dlg.finished.connect(finished)
        preview()

    @leaves_sketch
    def prompt_combine(self):
        if len(self.doc.bodies) < 2:
            QMessageBox.information(
                self, "Combine", "You need at least 2 bodies in the document to perform a boolean combine!"
            )
            return

        selected_id = self.doc.selected_body_ids[0] if self.doc.selected_body_ids else ""
        dlg = CombineDialog(self.doc, self, preselected_target_id=selected_id or None)
        self.dock(dlg)

        vp = self.viewport
        hidden = {}     # body id -> visibility before the preview hid it

        def restore_visibility():
            for bid, vis in hidden.items():
                if bid in self.doc.bodies:
                    self.doc.bodies[bid].visible = vis
            hidden.clear()

        def refresh_preview():
            """Shows the result in place of the target once it is chosen; the tool stays visible so it can be clicked."""
            from omacad.model.kernel import CadKernel
            restore_visibility()
            target_id, tool_id, op, _ = dlg.get_values()
            vp.cut_tool_ids = {tool_id} if tool_id and op == "cut" else set()     # red, see-through: it is cut away
            if not target_id or not tool_id or dlg.picking_target():
                vp.set_preview(None)
                vp.update()
                return
            hidden[target_id] = self.doc.bodies[target_id].visible
            self.doc.bodies[target_id].visible = False
            vp.set_preview(CadKernel.boolean_op(self.doc.bodies[target_id].manifold,
                                                self.doc.bodies[tool_id].manifold, op), "new_body")
            vp.update()

        def on_body_clicked(bid: str):
            dlg.select_body(bid)

        vp.body_clicked.connect(on_body_clicked)
        dlg.changed.connect(refresh_preview)
        refresh_preview()

        def on_finished(result):
            try:
                vp.body_clicked.disconnect(on_body_clicked)
            except (RuntimeError, TypeError):
                pass
            restore_visibility()
            vp.cut_tool_ids = set()
            vp.set_preview(None)
            self.inspector.undock_tool()
            if result:
                target_id, tool_id, op, keep = dlg.get_values()
                if target_id and tool_id:
                    self.doc.combine_bodies(target_id, tool_id, op, keep)       # one undo step
                    self.status_label.setText(f"Combined bodies with operation: {op}.")

        dlg.finished.connect(on_finished)
        from omacad.ui.apply_button import add_apply_button, preview_anchor
        add_apply_button(vp, dlg, lambda: preview_anchor(vp) if not dlg.picking_target() else None)
        dlg.show()

    @leaves_sketch
    def prompt_split_body(self, target_body_id: str = "", plane_id: str = ""):
        if not self.doc.bodies:
            QMessageBox.information(
                self, "Split Body", "No bodies found to split. Create a 3D body first!"
            )
            return

        selected_id = target_body_id or (self.doc.selected_body_ids[0] if self.doc.selected_body_ids else "")
        dlg = SplitBodyDialog(
            self.doc, self,
            preselected_body_id=selected_id or None,
            preselected_plane_id=plane_id or None,
        )
        self.dock(dlg)

        def on_body_clicked(bid: str):
            dlg.select_body(bid)

        def update_preview():
            b_id, p_id, lip = dlg.get_values()
            if dlg.joint and b_id in self.doc.bodies:
                from omacad.model.split_joint import shown_half
                self.viewport.set_display_override({b_id: shown_half(dlg.source_solid(), *dlg.cut_plane(), dlg.joint)})
                return
            if not lip or not b_id or not p_id or b_id not in self.doc.bodies:
                self.viewport.set_display_override(None)
                return
            from omacad.model.features.lip_joint import _resolve_plane, plane_frame, build_lip_solid
            origin, normal = _resolve_plane(self.doc, p_id, None, None)
            if origin is None or normal is None:
                self.viewport.set_display_override(None)
                return
            m = self.doc.bodies[b_id].manifold
            side = 1.0 if lip["lip_on"] == "front" else -1.0
            d = float(np.dot(normal, origin))
            carrier = m.trim_by_plane(side * normal, side * d)
            if carrier.is_empty():
                self.viewport.set_display_override(None)
                return
            _, mat_w2l, mat_l2w = plane_frame(origin, normal)
            lip_solid, _ = build_lip_solid(m.transform(mat_w2l), side, -side, lip["height"], lip["width"],
                                           style=lip.get("style", "inner"), snap_fit=lip.get("snap_fit", False))
            if lip_solid is None:
                self.viewport.set_display_override(None)
                return
            self.viewport.set_display_override({b_id: carrier + lip_solid.transform(mat_l2w)})

        dlg.changed.connect(update_preview)
        update_preview()                                          # the joint used last is on from the start
        self.viewport.body_clicked.connect(on_body_clicked)
        self.viewport.plane_clicked.connect(dlg.select_plane)     # click a plane in the view to split with it

        def on_finished(result):
            self.viewport.set_display_override(None)
            self.viewport.body_clicked.disconnect(on_body_clicked)
            self.viewport.plane_clicked.disconnect(dlg.select_plane)
            self.inspector.undock_tool()
            if result:
                b_id, p_id, lip = dlg.get_values()
                from omacad.ui.settings import get_settings
                if lip:
                    get_settings().update({
                        "split_lip_enabled": True,
                        "split_lip_style": lip.get("style", "inner"),
                        "split_lip_height": lip["height"],
                        "split_lip_width": lip["width"],
                        "split_lip_clearance": lip["clearance"],
                        "split_lip_snap": bool(lip.get("snap_fit", False)),
                    })
                else:
                    get_settings().set("split_lip_enabled", False)
                get_settings().set("split_joint", dlg.joint_values())
                if b_id and p_id:
                    feat = self.doc.split_body(b_id, p_id, lip=lip, joint=dlg.joint)
                    if feat:
                        target = self.doc.bodies.get(b_id)
                        new_body = self.doc.bodies.get(feat.result_body_id)
                        t_name = target.name if target else b_id
                        n_name = new_body.name if new_body else "Split"
                        self.status_label.setText(f"Split body {t_name} into {t_name} and {n_name}.")
                        self.viewport.update()

        dlg.finished.connect(on_finished)
        from omacad.ui.apply_button import add_apply_button, mesh_anchor
        add_apply_button(
            self.viewport, dlg,
            lambda: mesh_anchor(self.viewport, self.doc.bodies[dlg.get_values()[0]].render_mesh)
            if dlg.get_values()[0] and dlg.get_values()[1] and dlg.get_values()[0] in self.doc.bodies else None
        )
        dlg.show()

    @leaves_sketch
    def prompt_shell(self, target_body_id: str = ""):
        """Shell: hollow out a 3D solid body with specified wall thickness and optional open faces."""
        if not self.doc.bodies:
            QMessageBox.information(self, "Shell", "Create a 3D body first before shelling!")
            return

        selected_id = target_body_id or (self.doc.selected_body_ids[0] if self.doc.selected_body_ids else "")
        if not selected_id and getattr(self.viewport, "selected_faces", None):
            item = self.viewport.selected_faces[0]
            bid = item[0] if isinstance(item, tuple) else getattr(item, "body_id", "")
            if bid and bid in self.doc.bodies:
                selected_id = bid
        if not selected_id and self.doc.bodies:
            selected_id = list(self.doc.bodies.keys())[0]

        self.viewport.shell_target_body_id = selected_id
        dlg = ShellDialog(self.doc, self, preselected_body_id=selected_id or None)

        # Auto-detect opening face (Björn #193):
        # 1. Use face from pre-selection if present on this body
        # 2. Otherwise default to the body's top planar face (normal.z > 0.5, highest origin.z)
        auto_face = None
        if getattr(self.viewport, "selected_faces", None):
            for item in self.viewport.selected_faces:
                bid = item[0] if isinstance(item, tuple) else getattr(item, "body_id", "")
                f = item[1] if isinstance(item, tuple) else item
                if bid == selected_id and hasattr(f, "normal"):
                    auto_face = f
                    break
        if auto_face is None and selected_id in self.doc.bodies:
            body = self.doc.bodies[selected_id]
            if body.faces:
                top_faces = [f for f in body.faces if getattr(f, "normal", [0, 0, 0])[2] > 0.5]
                if top_faces:
                    auto_face = max(top_faces, key=lambda f: float(f.origin[2]))
                else:
                    auto_face = max(body.faces, key=lambda f: float(f.origin[2]))

        if auto_face is not None:
            dlg.toggle_face(auto_face)
            self.viewport.highlighted_faces = [auto_face]

        self.dock(dlg)
        self.doc.hide_used_sketches()

        current_hidden_id = [None]

        def refresh_preview():
            bid, thickness, open_faces = dlg.get_values()
            if not bid or bid not in self.doc.bodies or thickness <= 0:
                if current_hidden_id[0] and current_hidden_id[0] in self.doc.bodies:
                    self.doc.bodies[current_hidden_id[0]].visible = True
                    current_hidden_id[0] = None
                self.viewport.set_preview(None)
                return

            if current_hidden_id[0] and current_hidden_id[0] != bid and current_hidden_id[0] in self.doc.bodies:
                self.doc.bodies[current_hidden_id[0]].visible = True

            body = self.doc.bodies[bid]
            body.visible = False
            current_hidden_id[0] = bid
            switched = self.viewport.shell_target_body_id != bid
            self.viewport.shell_target_body_id = bid
            if switched and dlg.open_faces:   # open faces belong to the previous body
                dlg.clear_faces()
                return

            shelled = ShellFeature.shell_body(self.doc, bid, self.doc.timeline.marker_index, body.manifold, thickness,
                                              dlg.direction(), dlg.spn_thickness2.value(), open_faces)
            if shelled is not None:
                self.viewport.set_preview(shelled, "new_body")
            else:
                self.viewport.set_preview(body.manifold, "new_body")

        def on_face_picked(plane):
            if getattr(plane, "face", None):
                dlg.toggle_face(plane.face)
                self.viewport.highlighted_faces = [f["_face"] for f in dlg.open_faces if "_face" in f]
                self.viewport.update()

        self.viewport.shell_face_picked.connect(on_face_picked)
        self.viewport.begin_plane_pick("shell_face")
        self.status_label.setText("Shell: choose the body and the wall thickness. Click faces in 3D to leave them open.")

        def cleanup():
            try:
                self.viewport.shell_face_picked.disconnect(on_face_picked)
            except (RuntimeError, TypeError):
                pass
            try:
                self.viewport.body_clicked.disconnect(dlg.select_body)
            except (RuntimeError, TypeError):
                pass
            self.viewport.end_plane_pick()
            self.viewport.highlighted_faces = []
            self.viewport.set_preview(None)
            if current_hidden_id[0] and current_hidden_id[0] in self.doc.bodies:
                self.doc.bodies[current_hidden_id[0]].visible = True
                current_hidden_id[0] = None
            self.inspector.undock_tool()

        def on_finished(result):
            timer.stop()                    # a pending preview would hide the rebuilt body again
            b_id, thickness, open_faces = dlg.get_values()
            cleanup()
            if result and b_id and thickness > 0:
                feat = self.doc.add_shell(b_id, thickness, open_faces, exprs=dlg.get_expressions(),
                                          direction=dlg.direction(), thickness2=dlg.spn_thickness2.value())
                if feat:
                    body = self.doc.bodies.get(b_id)
                    b_name = body.name if body else b_id
                    n_open = len(open_faces)
                    self.status_label.setText(f"Shell created on {b_name}: thickness {thickness:g} mm ({n_open} open faces).")
                    self.viewport.update()
            else:
                self.status_label.setText("Shell cancelled.")
                self.viewport.update()

        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(75)
        timer.timeout.connect(refresh_preview)

        dlg.changed.connect(lambda: timer.start())
        dlg.finished.connect(on_finished)
        self.viewport.body_clicked.connect(dlg.select_body)
        from omacad.ui.apply_button import add_apply_button, face_ref_anchor, preview_anchor
        add_apply_button(
            self.viewport, dlg,
            lambda: face_ref_anchor(self.viewport, lambda: dlg.open_faces) or preview_anchor(self.viewport),
            fields=[(dlg.lbl_thick.text, dlg.spn_thickness), (dlg.lbl_thick2.text, dlg.spn_thickness2)]
        )
        refresh_preview()
        dlg.show()

    @leaves_sketch
    def prompt_move_body(self, target_body_id: str = ""):
        """Move / Rotate: Translates and rotates a 3D solid body parametrically with interactive 3D gizmo."""
        if not self.doc.bodies:
            QMessageBox.information(self, "Move Body", "There are no bodies to move. Create a 3D body first!")
            return

        selected_id = target_body_id or (next(iter(self.doc.selected_body_ids)) if self.doc.selected_body_ids else "")
        if not selected_id or selected_id not in self.doc.bodies:
            selected_id = next(iter(self.doc.bodies.keys()))

        dlg = MoveBodyDialog(self.doc, self, preselected_body_id=selected_id)
        self.dock(dlg)

        current_hidden_id = [None]
        drag_state = {
            "dragging": False,
            "start_val": 0.0,
            "start_axis_val": 0.0,
        }

        def get_body_center(body):
            if body.render_mesh is not None and len(body.render_mesh.vertices) > 0:
                return (np.asarray(body.render_mesh.bounds_min, dtype=float) + np.asarray(body.render_mesh.bounds_max, dtype=float)) * 0.5
            pts = body.manifold.to_mesh().vert_properties[:, :3]
            if len(pts):
                return (pts.min(axis=0) + pts.max(axis=0)) * 0.5
            return np.array([0.0, 0.0, 0.0])

        def move_args(body, vals):
            """(d, r, pivot, from, to) of the dialog's values for MoveFeature.transform / transform_point."""
            from omacad.model.features.transform import MoveFeature
            _, dx, dy, dz, rx, ry, rz, pivot, _ = vals
            frm, to = (MoveFeature.resolve_point(self.doc, p) for p in dlg.get_points())
            piv = np.zeros(3) if pivot == "origin" else (frm if pivot == "point" and frm is not None else get_body_center(body))
            return (dx, dy, dz), (rx, ry, rz), piv, frm, to

        def update_handle():
            from omacad.model.features.transform import MoveFeature
            if dlg.btn_points.isChecked() or dlg.btn_lay.isChecked() or dlg.btn_f2f.isChecked():
                self.viewport.clear_move_gizmo()
                return
            vals = dlg.get_values()
            bid = vals[0]
            if not bid or bid not in self.doc.bodies:
                self.viewport.clear_move_gizmo()
                return
            d, r, piv, frm, to = move_args(self.doc.bodies[bid], vals)
            self.viewport.set_move_gizmo(MoveFeature.transform_point(piv, d, r, piv, frm, to))
            if self.viewport.move_gizmo:
                self.viewport.move_gizmo["active_axis"] = dlg.active_axis

        def refresh_preview():
            bid, dx, dy, dz, rx, ry, rz, pivot, _ = dlg.get_values()
            if not bid or bid not in self.doc.bodies:
                if current_hidden_id[0] and current_hidden_id[0] in self.doc.bodies:
                    self.doc.bodies[current_hidden_id[0]].visible = True
                    current_hidden_id[0] = None
                self.viewport.set_preview(None)
                self.viewport.clear_move_gizmo()
                return

            if current_hidden_id[0] and current_hidden_id[0] != bid and current_hidden_id[0] in self.doc.bodies:
                self.doc.bodies[current_hidden_id[0]].visible = True

            from omacad.model.features.transform import MoveFeature
            body = self.doc.bodies[bid]
            # Copy mode previews the moved duplicate alongside the unchanged source body.
            body.visible = dlg.chk_copy_body.isChecked() or dlg.btn_f2f.isChecked() or dlg.btn_lay.isChecked()
            current_hidden_id[0] = bid
            self.viewport.point_pick_hidden_ok = bid      # its points can still be picked while the preview shows
            m = MoveFeature.transform(body.manifold, *move_args(body, dlg.get_values()))
            self.viewport.set_preview(m, "new_body")
            if not drag_state["dragging"]:
                update_handle()

        def on_gizmo_drag(axis: str, delta: float):
            if not drag_state["dragging"]:
                drag_state["dragging"] = True
                spn_map = {
                    "X": dlg.spn_dx, "Y": dlg.spn_dy, "Z": dlg.spn_dz,
                    "RX": dlg.spn_rx, "RY": dlg.spn_ry, "RZ": dlg.spn_rz
                }
                spn = spn_map.get(axis, dlg.spn_dx)
                drag_state["start_axis_val"] = spn.value()

            is_rot = axis in ("RX", "RY", "RZ")
            new_val = drag_state["start_axis_val"] + delta
            if is_rot:
                new_val = round(new_val, 1)   # the viewport already snapped delta to the ring ticks when outside the ring
            else:
                new_val = round(new_val, 2)
            dlg.set_active_axis_value(new_val)

        committed = []      # Move steps applied while the panel is open (each its own undo step)

        def pending() -> bool:
            _, dx, dy, dz, rx, ry, rz, _, _ = dlg.get_values()
            frm, to = dlg.get_points()
            return any(abs(v) > 1e-9 for v in (dx, dy, dz, rx, ry, rz)) or (frm is not None and to is not None)

        def apply_pending():
            """Make the move so far a real step at once (everything after it rebuilds), and start the next one from
            where the body now is: moving in several goes needs no OK in between."""
            bid, dx, dy, dz, rx, ry, rz, pivot, exprs = dlg.get_values()
            if not pending() or not bid or bid not in self.doc.bodies:
                return
            frm, to = dlg.get_points()
            copy = dlg.chk_copy_body.isChecked()
            feat = self.doc.move_body(bid, dx, dy, dz, rx, ry, rz, pivot=pivot, exprs=exprs,
                                      from_point=frm, to_point=to, copy_body=copy,
                                      linked=copy and dlg.copy_linked())
            if feat is None:
                return
            committed.append(feat.feature_id)
            new_id = f"body_{feat.feature_id}" if feat.copy_body else feat.target_body_id   # a copy has its own steps
            if copy and new_id != bid and new_id in self.doc.bodies:   # keep moving the copy just made
                dlg.add_body(new_id, self.doc.bodies[new_id].name)
                dlg.chk_copy_body.setChecked(False)
                dlg.select_body(new_id)
            dlg.reset_motion(keep_from_point=frm if to is None else None)
            current_hidden_id[0] = None
            refresh_preview()
            self.status_label.setText(f"Moved {self.doc.bodies[dlg.get_values()[0]].name}. Keep moving, or OK to finish "
                                      "(each move is one undo step).")

        def on_drag_finished():
            drag_state["dragging"] = False
            apply_pending()
            update_handle()

        def on_axis_changed(axis: str):
            drag_state["dragging"] = False
            if self.viewport.move_gizmo:
                self.viewport.move_gizmo["active_axis"] = axis
                self.viewport.update()

        def on_gizmo_axis_selected(axis: str):
            dlg.set_active_axis(axis)

        f2f = {"src": None, "dst": None, "moving_id": None}  # picked in either order; body id stays locked

        def apply_face_to_face():
            from omacad.model.geometry import face_centroid, face_to_face_values
            src, dst = f2f["src"], f2f["dst"]
            if src is None or dst is None or src.body_id not in self.doc.bodies:
                return
            dst_face = getattr(dst, "face", None)
            dst_point = face_centroid(dst_face) if dst_face is not None else np.asarray(dst.origin, dtype=float)
            vals = face_to_face_values(
                src.normal, face_centroid(src), dst.normal, dst_point, get_body_center(self.doc.bodies[src.body_id]),
                about_centre=dlg.cmb_pivot.currentData() == "center", mode=dlg.cmb_f2f.currentData(),
                centre_on=dlg.chk_f2f_centre.isChecked())
            for spn, v in zip((dlg.spn_dx, dlg.spn_dy, dlg.spn_dz, dlg.spn_rx, dlg.spn_ry, dlg.spn_rz), vals):
                spn.setValue(round(v, 4))

        def on_face_to_face_toggled(on):
            if on:
                apply_pending()             # picks are made on the body where it is now
            bid = dlg.get_values()[0]
            if bid in self.doc.bodies:
                # The source face must remain visible and pickable while the moved preview is shown.
                self.doc.bodies[bid].visible = bool(on or dlg.chk_copy_body.isChecked())
                self.viewport.update()
            if on:
                f2f["src"] = f2f["dst"] = None
                f2f["moving_id"] = dlg.get_values()[0]
                self.viewport.clear_move_gizmo()
                self.status_label.setText("Face to face: click the moving face or the target face first.")
            else:
                refresh_preview()

        def on_lay_toggled(on):
            if on:
                apply_pending()
            bid = dlg.get_values()[0]
            if on:
                if dlg.btn_f2f.isChecked():
                    dlg.btn_f2f.setChecked(False)
                if dlg.btn_points.isChecked():
                    dlg.btn_points.setChecked(False)
                if bid in self.doc.bodies:
                    self.doc.bodies[bid].visible = True
                self.viewport.clear_move_gizmo()
                self.viewport.update()
                self.status_label.setText("Lay on ground: click a face on the body to place flat on XY.")
            else:
                refresh_preview()

        def on_face_picked(plane):
            face = getattr(plane, "face", None)
            if dlg.btn_f2f.isChecked():
                moving_id = f2f["moving_id"]
                picked_body = getattr(face, "body_id", None)
                if picked_body == moving_id:
                    f2f["src"] = face
                    dlg.select_body(picked_body)
                elif f2f["src"] is None:
                    f2f["dst"] = plane
                else:
                    f2f["dst"] = plane
                if f2f["src"] is not None and f2f["dst"] is not None:
                    dlg.btn_f2f.setChecked(False)
                    apply_face_to_face()
                    self.status_label.setText("Face to face: done. Change the direction or the numbers, then OK.")
                elif f2f["src"] is None:
                    self.status_label.setText("Face to face: target saved. Now click a face on the body that should move.")
                else:
                    self.status_label.setText("Face to face: moving face saved. Now click its target face or plane.")
                return
            if face is not None and hasattr(face, "body_id"):
                dlg.select_body(face.body_id)
                if dlg.btn_lay.isChecked() and face.body_id in self.doc.bodies:
                    from omacad.model.geometry import lay_on_ground_values
                    about_centre = dlg.cmb_pivot.currentData() == "center"
                    vals = lay_on_ground_values(face.normal, face.origin, get_body_center(self.doc.bodies[face.body_id]), about_centre)
                    for spn, v in zip((dlg.spn_dx, dlg.spn_dy, dlg.spn_dz, dlg.spn_rx, dlg.spn_ry, dlg.spn_rz), vals):
                        spn.setValue(round(v, 4))
                    dlg.btn_lay.setChecked(False)
                    self.status_label.setText(f"{self.doc.bodies[face.body_id].name}: face laid flat on XY. Adjust the numbers or press OK.")

        def on_points_toggled(on):
            if on:
                apply_pending()
                dlg.set_points(None, None)
                self.viewport.clear_move_gizmo()
                self.viewport.begin_point_pick()
                self.status_label.setText("Point to point: click a point on the body (an edge end, or move near a rounding "
                                          "for its hidden corner). It becomes the rotation pivot.")
            else:
                self.viewport.end_point_pick()
                update_handle()

        def on_point_picked(p):
            frm, _ = dlg.get_points()
            if p is None:                                   # Esc: keep what was picked so far
                dlg.btn_points.setChecked(False)
                self.status_label.setText("Point picking ended." if frm else "Point picking cancelled.")
                return
            if frm is None:
                if p["body"] is None:
                    self.status_label.setText("Point to point: first click a point on the body that should move.")
                    return
                dlg.select_body(p["body"])
                dlg.set_points(p, None)
                self.status_label.setText("Point to point: now click where that point should go (a point on another body "
                                          "or the origin), or press Esc to keep it just as the rotation pivot.")
                return
            if p["body"] == frm["body"]:
                self.status_label.setText("Point to point: the target must be on another body or the origin.")
                return
            dlg.set_points(frm, p)
            dlg.btn_points.setChecked(False)
            self.status_label.setText("Point to point: done. Rotate about the point or add an offset, then OK.")

        def cleanup():
            self.viewport.end_point_pick()
            self.viewport.point_pick_hidden_ok = None
            for sig, slot in (
                (self.viewport.point_picked, on_point_picked),
                (self.viewport.move_body_picked, on_face_picked),
                (self.viewport.body_clicked, dlg.select_body),
                (self.viewport.move_gizmo_dragged, on_gizmo_drag),
                (self.viewport.move_gizmo_finished, on_drag_finished),
                (self.viewport.move_gizmo_axis_selected, on_gizmo_axis_selected),
            ):
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
            self.viewport.end_plane_pick()
            self.viewport.clear_move_gizmo()
            self.viewport.set_preview(None)
            if current_hidden_id[0] and current_hidden_id[0] in self.doc.bodies:
                self.doc.bodies[current_hidden_id[0]].visible = True
                current_hidden_id[0] = None
            self.inspector.undock_tool()

        def on_finished(result):
            bid, dx, dy, dz, rx, ry, rz, pivot, exprs = dlg.get_values()
            frm, to = dlg.get_points()
            has_pending = pending()
            cleanup()
            if not result and committed:    # Cancel / Esc drops only what is not applied yet; each applied move
                self.status_label.setText(  # is its own undo step, so nothing done here is lost by a stray Esc
                    f"Move closed: {len(committed)} move(s) kept (Ctrl+Z takes them back one by one).")
                self.viewport.update()
                return
            if result and not has_pending:
                self.status_label.setText(f"Move: {len(committed)} move(s) applied." if committed else "Move: nothing to move.")
                self.viewport.update()
                return
            if result and bid and bid in self.doc.bodies:
                copy = dlg.chk_copy_body.isChecked()
                feat = self.doc.move_body(bid, dx, dy, dz, rx, ry, rz, pivot=pivot, exprs=exprs,
                                          from_point=frm, to_point=to, copy_body=copy,
                                      linked=copy and dlg.copy_linked())
                if feat:
                    b_name = self.doc.bodies[bid].name if bid in self.doc.bodies else bid
                    action = "Copied and moved" if copy else "Moved"
                    self.status_label.setText(f"{action} {b_name}: dx={dx:g}, dy={dy:g}, dz={dz:g} mm, rx={rx:g}°, ry={ry:g}°, rz={rz:g}°.")
                    self.viewport.update()
            else:
                self.status_label.setText("Move cancelled.")
                self.viewport.update()

        self._connect_debounced_preview(dlg, refresh_preview, interval_ms=30)
        dlg.btn_f2f.toggled.connect(on_face_to_face_toggled)
        dlg.btn_lay.toggled.connect(on_lay_toggled)
        dlg.btn_points.toggled.connect(on_points_toggled)
        self.viewport.point_picked.connect(on_point_picked)
        dlg.f2f_changed.connect(apply_face_to_face)
        dlg.axis_changed.connect(on_axis_changed)
        dlg.finished.connect(on_finished)
        self.viewport.move_gizmo_dragged.connect(on_gizmo_drag)
        self.viewport.move_gizmo_finished.connect(on_drag_finished)
        self.viewport.move_gizmo_axis_selected.connect(on_gizmo_axis_selected)
        self.viewport.move_body_picked.connect(on_face_picked)
        self.viewport.body_clicked.connect(dlg.select_body)
        self.viewport.begin_plane_pick("move_body")
        self.status_label.setText("Move / Rotate: drag the 3D arrows to move, or drag the circular rings to rotate (Fusion 360 style).")
        from omacad.ui.apply_button import add_apply_button, preview_anchor
        add_apply_button(self.viewport, dlg, lambda: preview_anchor(self.viewport) if pending() else None)

        refresh_preview()
        dlg.show()

    @leaves_sketch
    def prompt_scale_body(self):
        """Scale: a body larger or smaller, by a factor or to a size in mm, with a live preview."""
        from omacad.ui.apply_button import add_apply_button, preview_anchor
        from omacad.ui.dialogs.scale_dlg import ScaleBodyDialog
        if not self.doc.bodies:
            QMessageBox.information(self, "Scale", "There are no bodies to scale. Create a 3D body first!")
            return
        dlg = ScaleBodyDialog(self.doc, self, next((b for b in self.doc.selected_body_ids if b in self.doc.bodies), ""))
        self.dock(dlg)
        hidden = [None]                 # (body id, whether it was shown): the preview stands in for it

        def show_body():
            if hidden[0] is not None and hidden[0][0] in self.doc.bodies:
                self.doc.bodies[hidden[0][0]].visible = hidden[0][1]
            hidden[0] = None

        def preview():
            show_body()
            body = self.doc.bodies[dlg.body_id()]
            hidden[0] = (body.body_id, body.visible)
            body.visible = False
            self.viewport.set_preview(dlg.scaled(), "new_body")

        def finished(result):
            self.viewport.body_clicked.disconnect(dlg.select_body)
            show_body()
            self.viewport.set_preview(None)
            self.inspector.undock_tool()
            if result and any(abs(f - 1.0) > 1e-12 for f in dlg.scale()):
                feat = self.doc.scale_body(dlg.body_id(), **dlg.params())
                self.status_label.setText(f"{feat.name}: done. Double-click the step to change it.")
            else:
                self.status_label.setText("Scale: nothing changed." if result else "Scale cancelled.")
            self.viewport.update()

        self._connect_debounced_preview(dlg, preview, interval_ms=30)
        dlg.finished.connect(finished)
        self.viewport.body_clicked.connect(dlg.select_body)
        add_apply_button(self.viewport, dlg, lambda: preview_anchor(self.viewport))
        self.status_label.setText("Scale: type a factor, or the size the body should have. Click another body to scale that one.")
        preview()
        dlg.show()

    @leaves_sketch
    def prompt_joint(self, target_body_id: str = "", preselected_edge: Any = None):
        """Joint: Connects bodies with an interactive rotating hinge or sliding joint with min/max limits."""
        if not self.doc.bodies:
            QMessageBox.information(self, "Joint", "There are no bodies to connect with a joint. Create a 3D body first!")
            return

        selected_id = target_body_id or (next(iter(self.doc.selected_body_ids)) if self.doc.selected_body_ids else "")
        if not selected_id or selected_id not in self.doc.bodies:
            selected_id = next(iter(self.doc.bodies.keys()))

        dlg = JointDialog(self.doc, self, preselected_body_id=selected_id)
        self.dock(dlg)

        target_body = self.doc.bodies[selected_id]
        if preselected_edge is not None:
            jtype, orig, axis = infer_joint_from_edge(preselected_edge, target_body)
            dlg.set_inferred(jtype, orig, axis)
            dlg.btn_pick.setText(f"✅ Ledaxel vald: [{dlg.axis[0]:.1f}, {dlg.axis[1]:.1f}, {dlg.axis[2]:.1f}]")
        else:
            dlg.btn_pick.setChecked(True)

        def update_gizmo():
            bid = dlg.target_body_id()
            if not bid or bid not in self.doc.bodies:
                self.viewport.clear_joint_gizmo()
                return
            limits_en, mn, mx = dlg.limits()
            self.viewport.set_joint_gizmo(
                dlg.origin, dlg.axis,
                joint_type=dlg.joint_type(),
                value=dlg.current_value(),
                min_limit=mn, max_limit=mx,
                limits_enabled=limits_en
            )

        def refresh_preview():
            bid = dlg.target_body_id()
            if not bid or bid not in self.doc.bodies:
                self.viewport.set_display_override(None)
                self.viewport.set_preview(None)
                self.viewport.clear_joint_gizmo()
                return

            body = self.doc.bodies[bid]
            val = dlg.current_value()
            limits_en, mn, mx = dlg.limits()
            temp_feat = JointFeature("tmp", "tmp", bid, joint_type=dlg.joint_type(),
                                     origin=dlg.origin, axis=dlg.axis, value=val,
                                     limits_enabled=limits_en, min_limit=mn, max_limit=mx)
            mat = temp_feat.matrix()
            moved = body.manifold.transform(mat[:3, :])
            self.viewport.set_display_override({bid: moved})
            self.viewport.set_preview(None)
            update_gizmo()

        def on_gizmo_drag(val: float):
            dlg.set_current_value(val)

        def on_edge_picked(edge):
            if edge is not None:
                body = self.doc.bodies.get(dlg.target_body_id())
                jtype, orig, axis = infer_joint_from_edge(edge, body)
                dlg.set_inferred(jtype, orig, axis)
                dlg.btn_pick.setChecked(False)
                dlg.btn_pick.setText(f"✅ Ledaxel vald: [{dlg.axis[0]:.1f}, {dlg.axis[1]:.1f}, {dlg.axis[2]:.1f}]")
                self.viewport.end_edge_pick()
                refresh_preview()
                self.status_label.setText(f"Joint: Axel vald! Dra i 3D-handtaget eller skjutreglaget för att testa rörelsen [{dlg.spn_min.value():.0f}° .. {dlg.spn_max.value():.0f}°].")

        def on_pick_requested(on: bool):
            if on:
                self.viewport.begin_edge_pick(joint_axis=True)
                dlg.btn_pick.setText("🎯 Klicka på kant / cylinder i 3D…")
                self.status_label.setText("Joint: Klicka på en kant, cirkulär kant eller cylinderhål i 3D för att sätta ledaxeln.")
            else:
                self.viewport.end_edge_pick()
                dlg.btn_pick.setText("🎯 Välj kant / cylinder i 3D…")
                self.status_label.setText("Joint: Dra i 3D-handtaget eller skjutreglaget för att testa leden.")

        self.viewport.edge_picked.connect(on_edge_picked)
        self.viewport.joint_gizmo_dragged.connect(on_gizmo_drag)
        dlg.pick_requested.connect(on_pick_requested)

        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(40)
        timer.timeout.connect(refresh_preview)
        dlg.changed.connect(timer.start)

        def cleanup():
            self.viewport.end_edge_pick()
            try:
                self.viewport.edge_picked.disconnect(on_edge_picked)
            except Exception:
                pass
            try:
                self.viewport.joint_gizmo_dragged.disconnect(on_gizmo_drag)
            except Exception:
                pass
            self.viewport.end_edge_pick()
            self.viewport.clear_joint_gizmo()
            self.viewport.set_display_override(None)
            self.viewport.set_preview(None)
            self.inspector.undock_tool()

        def on_finished(result):
            timer.stop()
            cleanup()
            if result:
                bid = dlg.target_body_id()
                limits_en, mn, mx = dlg.limits()
                val = dlg.current_value()
                feat = self.doc.add_joint(
                    bid,
                    ref_body_id=dlg.ref_body_id(),
                    joint_type=dlg.joint_type(),
                    origin=dlg.origin,
                    axis=dlg.axis,
                    value=val,
                    limits_enabled=limits_en,
                    min_limit=mn,
                    max_limit=mx,
                )
                if feat:
                    t_name = self.doc.bodies.get(bid).name if bid in self.doc.bodies else bid
                    self.status_label.setText(f"Joint created on {t_name} ({dlg.joint_type()}: {val:g}).")
                    self.viewport.update()
            else:
                self.status_label.setText("Joint cancelled.")
                self.viewport.update()

        dlg.finished.connect(on_finished)
        self.status_label.setText("Joint: Drag the 3D handle or scrub the slider to articulate the joint between min/max limits.")
        refresh_preview()
        dlg.show()

    @leaves_sketch
    def prompt_joint_on_edge(self, edge: Any):
        """Opens Joint dialog pre-aligned to a picked 3D edge."""
        body_id = ""
        for bid, b in self.doc.bodies.items():
            if b.edges and any(e is edge for e in b.edges):
                body_id = bid
                break
        self.prompt_joint(target_body_id=body_id, preselected_edge=edge)

    def prompt_body_color(self, body_id: str = ""):
        """Prompt to change the color of a body or reset to default uncolored."""
        if not body_id:
            if self.doc.selected_body_ids:
                body_id = self.doc.selected_body_ids[0]
            elif self.doc.bodies:
                body_id = next(iter(self.doc.bodies))
        if not body_id or body_id not in self.doc.bodies:
            return

        body = self.doc.bodies[body_id]
        body_name = body.name or body_id

        # Determine current color
        cur_rgba = getattr(self.doc, "body_colors", {}).get(body_id)
        if cur_rgba is None:
            initial = QColor(int(body.color[0] * 255), int(body.color[1] * 255), int(body.color[2] * 255))
        else:
            initial = QColor(int(cur_rgba[0] * 255), int(cur_rgba[1] * 255), int(cur_rgba[2] * 255))

        dlg = QColorDialog(initial, self)
        dlg.setWindowTitle(f"Färg / Appearance – {body_name}")
        dlg.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)

        btn_reset = QPushButton("Återställ till ofärgad (Reset)")
        box = dlg.findChild(QDialogButtonBox)
        if box is not None:
            box.addButton(btn_reset, QDialogButtonBox.ButtonRole.ActionRole)
        elif dlg.layout() is not None:
            dlg.layout().addWidget(btn_reset)

        reset_clicked = [False]

        def on_reset():
            reset_clicked[0] = True
            dlg.accept()

        btn_reset.clicked.connect(on_reset)

        if dlg.exec():
            if reset_clicked[0]:
                self.doc.set_body_color(body_id, None)
                self.status_label.setText(f"Återställde {body_name} till ofärgad.")
            else:
                col = dlg.selectedColor()
                if col.isValid():
                    rgba = [col.redF(), col.greenF(), col.blueF(), 1.0]
                    self.doc.set_body_color(body_id, rgba)
                    self.status_label.setText(f"Ändrade färg på {body_name}.")
            self.viewport.update()

