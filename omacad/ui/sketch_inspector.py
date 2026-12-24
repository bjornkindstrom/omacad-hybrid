"""Sketch relations/dimensions manager and geometry diagnostics cards for InspectorPanel."""
from PySide6.QtCore import Qt, QEvent
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QListWidget,
    QListWidgetItem, QPushButton, QDoubleSpinBox, QCheckBox,
)

from omacad.model.sketch_diagnostics import scan_sketch


def _constraint_label(c, sketch=None) -> str:
    from omacad.model.sketch_relations import relation_name
    kind = relation_name(sketch, c.ctype)
    refs = ", ".join(c.refs) if c.refs else "—"
    return f"{kind} · {refs}"


def _dimension_label(d) -> str:
    unit = "°" if d.dim_type == "ANGLE" else "mm"
    name = (d.name or d.dim_type).replace("_", " ").title()
    if d.is_reference:
        val = f"({d.value:g} {unit}) [Ref]"
    else:
        val = f"{d.expr or f'{d.value:g}'} {unit}"
    refs = ", ".join([d.target_entity_id, *d.refs])
    return f"{name} · {val} · {refs}"


class SketchRelationsWidget(QWidget):
    """Filterable list of sketch constraints and dimensions with hover highlight, zoom, mode toggle, and undoable delete."""

    def __init__(self, doc, sketch, viewport=None, selected_entities=None, state=None, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.sketch = sketch
        self.viewport = viewport
        self.selected_entities = set(selected_entities or ())
        self.state = state if state is not None else {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(6)

        filters = QHBoxLayout()
        filters.setSpacing(4)
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("All", "all")
        self.scope_combo.addItem("Selected", "selected")
        saved_scope = self.state.get("scope", "all")
        idx = self.scope_combo.findData(saved_scope)
        if idx >= 0:
            self.scope_combo.setCurrentIndex(idx)

        self.type_combo = QComboBox()
        self._populate_types()
        saved_type = self.state.get("type", "all")
        t_idx = self.type_combo.findData(saved_type)
        if t_idx >= 0:
            self.type_combo.setCurrentIndex(t_idx)

        for combo in (self.scope_combo, self.type_combo):      # a long relation name must not make the panel wider than it is
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        filters.addWidget(self.scope_combo, 1)
        filters.addWidget(self.type_combo, 1)
        layout.addLayout(filters)

        self.list_widget = QListWidget()
        self.list_widget.setMouseTracking(True)
        self.list_widget.setMaximumHeight(140)
        self.list_widget.viewport().installEventFilter(self)
        layout.addWidget(self.list_widget)

        actions = QHBoxLayout()
        actions.setSpacing(4)
        self.btn_zoom = QPushButton("Zoom")
        self.btn_toggle_ref = QPushButton("Make Reference")
        self.btn_delete = QPushButton("Delete")
        actions.addWidget(self.btn_zoom)
        actions.addWidget(self.btn_toggle_ref)
        actions.addWidget(self.btn_delete)
        layout.addLayout(actions)

        self.scope_combo.currentIndexChanged.connect(self._on_filter_changed)
        self.type_combo.currentIndexChanged.connect(self._on_filter_changed)
        self.list_widget.itemEntered.connect(self._on_item_hovered)
        self.list_widget.currentItemChanged.connect(self._on_selection_changed)
        self.list_widget.itemDoubleClicked.connect(lambda _item: self._zoom_selected())
        self.btn_zoom.clicked.connect(self._zoom_selected)
        self.btn_toggle_ref.clicked.connect(self._toggle_reference_selected)
        self.btn_delete.clicked.connect(self._delete_selected)

        self._populate_items()

    def _populate_types(self):
        from omacad.model.sketch_relations import relation_name
        self.type_combo.clear()
        self.type_combo.addItem("All types", "all")
        self.type_combo.addItem("Constraints", "constraints")
        self.type_combo.addItem("Dimensions", "dimensions")
        self.type_combo.addItem("Reference dims", "reference")
        seen = set()
        for c in self.sketch.constraints:
            if c.ctype not in seen:
                seen.add(c.ctype)
                self.type_combo.addItem(relation_name(self.sketch, c.ctype), f"c:{c.ctype}")
        for d in self.sketch.dimensions:
            if d.dim_type not in seen:
                seen.add(d.dim_type)
                self.type_combo.addItem(d.dim_type.replace("_", " ").title(), f"d:{d.dim_type}")

    def _on_filter_changed(self):
        self.state["scope"] = self.scope_combo.currentData()
        self.state["type"] = self.type_combo.currentData()
        self._populate_items()

    def _matches_scope(self, refs) -> bool:
        if self.scope_combo.currentData() != "selected":
            return True
        return bool(self.selected_entities and (set(refs) & self.selected_entities))

    def _populate_items(self):
        self.list_widget.clear()
        t_filter = self.type_combo.currentData()
        for c in self.sketch.constraints:
            if not self._matches_scope(c.refs):
                continue
            if t_filter in ("dimensions", "reference") or (isinstance(t_filter, str) and t_filter.startswith("d:")):
                continue
            if isinstance(t_filter, str) and t_filter.startswith("c:") and c.ctype != t_filter[2:]:
                continue
            item = QListWidgetItem(_constraint_label(c, self.sketch))
            item.setData(Qt.ItemDataRole.UserRole, ("constraint", c.cid, list(c.refs), False))
            self.list_widget.addItem(item)

        for d in self.sketch.dimensions:
            refs = [d.target_entity_id, *d.refs]
            if not self._matches_scope(refs):
                continue
            if t_filter == "constraints" or (isinstance(t_filter, str) and t_filter.startswith("c:")):
                continue
            if t_filter == "reference" and not d.is_reference:
                continue
            if isinstance(t_filter, str) and t_filter.startswith("d:") and d.dim_type != t_filter[2:]:
                continue
            item = QListWidgetItem(_dimension_label(d))
            item.setData(Qt.ItemDataRole.UserRole, ("dimension", d.dim_id, refs, bool(d.is_reference)))
            self.list_widget.addItem(item)

        if self.list_widget.count() == 0:
            msg = "Select sketch geometry to filter." if (
                self.scope_combo.currentData() == "selected" and not self.selected_entities
            ) else "No matching relations or dimensions."
            empty = QListWidgetItem(msg)
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_widget.addItem(empty)
        self._update_buttons()

    def _current_payload(self):
        item = self.list_widget.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _update_buttons(self):
        payload = self._current_payload()
        has_item = payload is not None
        self.btn_zoom.setEnabled(has_item and self.viewport is not None)
        self.btn_delete.setEnabled(has_item)
        if has_item and payload[0] == "dimension":
            self.btn_toggle_ref.setEnabled(True)
            self.btn_toggle_ref.setText("Make Driving" if payload[3] else "Make Reference")
        else:
            self.btn_toggle_ref.setEnabled(False)
            self.btn_toggle_ref.setText("Make Reference")

    def _highlight(self, payload):
        if self.viewport is None or not hasattr(self.viewport, "highlight_sketch_entities"):
            return
        if not payload:
            self.viewport.highlight_sketch_entities()
            return
        kind, item_id, refs, _ = payload
        self.viewport.highlight_sketch_entities(refs, dim_id=item_id if kind == "dimension" else None)

    def _on_item_hovered(self, item):
        self._highlight(item.data(Qt.ItemDataRole.UserRole) if item is not None else None)

    def _on_selection_changed(self, current, _previous):
        self._update_buttons()
        self._highlight(current.data(Qt.ItemDataRole.UserRole) if current is not None else None)

    def eventFilter(self, obj, event):
        if obj is self.list_widget.viewport() and event.type() == QEvent.Type.Leave:
            self._highlight(None)
        return super().eventFilter(obj, event)

    def _zoom_selected(self):
        payload = self._current_payload()
        if payload and self.viewport is not None and hasattr(self.viewport, "zoom_to_sketch_entities"):
            self.viewport.zoom_to_sketch_entities(payload[2])

    def _toggle_reference_selected(self):
        payload = self._current_payload()
        if not payload or payload[0] != "dimension":
            return
        _, dim_id, _, is_ref = payload
        self.doc.set_dimension_reference(self.sketch.sketch_id, dim_id, not is_ref)
        if self.viewport is not None and hasattr(self.viewport, "status_message"):
            self.viewport.status_message.emit(self.doc.last_message)

    def _delete_selected(self):
        payload = self._current_payload()
        if not payload:
            return
        kind, item_id, _, _ = payload
        if self.viewport is not None and hasattr(self.viewport, "highlight_sketch_entities"):
            self.viewport.highlight_sketch_entities()
        if kind == "constraint":
            self.doc.remove_constraint(self.sketch.sketch_id, item_id)
        else:
            self.doc.remove_dimension(self.sketch.sketch_id, item_id)
        if self.viewport is not None and hasattr(self.viewport, "status_message"):
            self.viewport.status_message.emit(self.doc.last_message)


class SketchDiagnosticsWidget(QWidget):
    """Read-only scan for overlapping, duplicate, short, or degenerate sketch geometry with preview & undoable cleanup."""

    def __init__(self, doc, sketch, viewport=None, state=None, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.sketch = sketch
        self.viewport = viewport
        self.state = state if state is not None else {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(6)

        self.btn_toggle = QPushButton()
        self.btn_toggle.setCheckable(True)
        expanded = bool(self.state.get("expanded", False))
        self.btn_toggle.setChecked(expanded)
        self.btn_toggle.setText("Geometry check ▾" if expanded else "Geometry check ▸")
        layout.addWidget(self.btn_toggle)

        self.body = QWidget()
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(6)

        controls = QHBoxLayout()
        controls.setSpacing(4)
        self.spn_tol = QDoubleSpinBox()
        self.spn_tol.setRange(0.001, 5.0)
        self.spn_tol.setDecimals(3)
        self.spn_tol.setSingleStep(0.005)
        self.spn_tol.setSuffix(" mm")
        self.spn_tol.setValue(float(self.state.get("tolerance", 0.01)))
        self.btn_scan = QPushButton("Scan")
        controls.addWidget(QLabel("Tol:"))
        controls.addWidget(self.spn_tol, 1)
        controls.addWidget(self.btn_scan)
        body_layout.addLayout(controls)

        self.chk_construction = QCheckBox("Include construction")
        self.chk_construction.setChecked(bool(self.state.get("include_construction", False)))
        body_layout.addWidget(self.chk_construction)

        self.issues_list = QListWidget()
        self.issues_list.setMouseTracking(True)
        self.issues_list.setMaximumHeight(110)
        self.issues_list.viewport().installEventFilter(self)
        body_layout.addWidget(self.issues_list)

        actions = QHBoxLayout()
        actions.setSpacing(4)
        self.btn_zoom = QPushButton("Zoom")
        self.btn_remove = QPushButton("Remove")
        self.btn_remove.setToolTip("Remove the redundant or short element as a single undoable step.")
        actions.addWidget(self.btn_zoom)
        actions.addWidget(self.btn_remove)
        body_layout.addLayout(actions)

        layout.addWidget(self.body)
        self.body.setVisible(expanded)

        self.btn_toggle.toggled.connect(self._on_toggled)
        self.btn_scan.clicked.connect(self.run_scan)
        self.spn_tol.valueChanged.connect(lambda v: self.state.__setitem__("tolerance", float(v)))
        self.chk_construction.toggled.connect(lambda v: self.state.__setitem__("include_construction", bool(v)))
        self.issues_list.itemEntered.connect(self._on_issue_hovered)
        self.issues_list.currentItemChanged.connect(self._on_issue_selected)
        self.issues_list.itemDoubleClicked.connect(lambda _item: self._zoom_issue())
        self.btn_zoom.clicked.connect(self._zoom_issue)
        self.btn_remove.clicked.connect(self._remove_issue_entity)

        if self.state.get("scanned"):
            self.run_scan()
        else:
            self._update_buttons()

    def _on_toggled(self, on: bool):
        self.state["expanded"] = bool(on)
        self.body.setVisible(on)
        self.btn_toggle.setText("Geometry check ▾" if on else "Geometry check ▸")
        if on and not self.state.get("scanned"):
            self.run_scan()

    def run_scan(self):
        self.state["scanned"] = True
        self.state["tolerance"] = float(self.spn_tol.value())
        self.state["include_construction"] = bool(self.chk_construction.isChecked())
        issues = scan_sketch(
            self.sketch,
            tolerance=self.spn_tol.value(),
            include_construction=self.chk_construction.isChecked(),
        )
        self.issues_list.clear()
        for issue in issues:
            ids = ", ".join(issue.entity_ids)
            item = QListWidgetItem(f"{issue.message} ({ids})")
            item.setData(Qt.ItemDataRole.UserRole, issue)
            self.issues_list.addItem(item)
        if not issues:
            empty = QListWidgetItem("No overlap, duplicate, or short-segment issues found.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.issues_list.addItem(empty)
        self._update_buttons()
        return issues

    def _current_issue(self):
        item = self.issues_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _update_buttons(self):
        issue = self._current_issue()
        has_issue = issue is not None
        self.btn_zoom.setEnabled(has_issue and self.viewport is not None)
        self.btn_remove.setEnabled(has_issue and bool(issue.entity_ids))
        if has_issue:
            self.btn_remove.setText("Delete short" if issue.kind in ("short", "degenerate") else "Remove extra")
        else:
            self.btn_remove.setText("Remove")

    def _highlight(self, issue):
        if self.viewport is not None and hasattr(self.viewport, "highlight_sketch_entities"):
            self.viewport.highlight_sketch_entities(issue.entity_ids if issue is not None else ())

    def _on_issue_hovered(self, item):
        self._highlight(item.data(Qt.ItemDataRole.UserRole) if item is not None else None)

    def _on_issue_selected(self, current, _previous):
        self._update_buttons()
        self._highlight(current.data(Qt.ItemDataRole.UserRole) if current is not None else None)

    def eventFilter(self, obj, event):
        if obj is self.issues_list.viewport() and event.type() == QEvent.Type.Leave:
            self._highlight(None)
        return super().eventFilter(obj, event)

    def _zoom_issue(self):
        issue = self._current_issue()
        if issue is not None and self.viewport is not None and hasattr(self.viewport, "zoom_to_sketch_entities"):
            self.viewport.zoom_to_sketch_entities(issue.entity_ids, issue.points)

    def _remove_issue_entity(self):
        issue = self._current_issue()
        if issue is None or not issue.entity_ids:
            return
        target = issue.entity_ids[0] if issue.kind in ("short", "degenerate") or len(issue.entity_ids) == 1 else issue.entity_ids[1]
        if self.viewport is not None and hasattr(self.viewport, "highlight_sketch_entities"):
            self.viewport.highlight_sketch_entities()
        self.doc.delete_sketch_entities(self.sketch.sketch_id, [target])
        if self.viewport is not None and hasattr(self.viewport, "status_message"):
            self.viewport.status_message.emit(f"Removed {target} from {self.sketch.name}.")
