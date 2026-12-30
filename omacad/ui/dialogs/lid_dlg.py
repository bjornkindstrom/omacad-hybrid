"""Settings for a fitted slip-over lid."""
from PySide6.QtCore import Signal
import numpy as np
from PySide6.QtWidgets import (QFormLayout, QComboBox, QDoubleSpinBox, QLabel, QCheckBox, QSpinBox,
                               QPushButton, QHBoxLayout, QWidget)
from omacad.ui.dialogs.base import BaseFeatureDialog, show_fields
from omacad.model.features.lid import LidFeature


class LidDialog(BaseFeatureDialog):
    changed = Signal()
    REMOVE_MM = 3.0

    def __init__(self, doc, parent=None):
        super().__init__("Make a lid", parent)
        form = QFormLayout()
        self.body = QComboBox()
        for bid, body in doc.bodies.items():
            self.body.addItem(body.name, bid)
        if doc.selected_body_ids:
            self.select_body(doc.selected_body_ids[0])
        form.addRow("Body", self.body)
        self.direction = QComboBox()
        self.direction.addItems(list(LidFeature.DIRECTIONS))
        form.addRow("Opening direction", self.direction)
        self.edge_kind = QComboBox()
        for label, value in (("None", "none"), ("Chamfer", "chamfer"), ("Fillet", "fillet")):
            self.edge_kind.addItem(label, value)
        form.addRow("Top outer edge", self.edge_kind)
        self.grip = QComboBox()
        for label, value in (("None", "none"), ("Barbs (one per side)", "barbs"),
                             ("Bead (all round)", "bead"), ("Crush ribs", "ribs")):
            self.grip.addItem(label, value)
        self.grip.setToolTip("Holds the lid on when the part is turned upside down. Barbs: short ramps in the middle "
                             "of each side, easy on and harder off. Bead: one ridge all round. Crush ribs: narrow "
                             "vertical ribs. Grip size is how far they reach past the body's wall.")
        self.grip.setCurrentIndex(self.grip.findData("barbs"))      # a smooth lid only lies on: it does not hold
        form.addRow("Grip", self.grip)
        self.fields = {}
        for key, label, value, minimum in (("clearance", "Fit clearance", .25, 0),
                                         ("thickness", "Lid / wall thickness", 2, .05),
                                         ("overlap", "Overlap", 5, .05),
                                         ("edge_size", "Chamfer size / fillet radius", .5, .01),
                                         ("grip_size", "Grip size", .4, .01),
                                         ("grip_height", "Grip height", 2, .05),
                                         ("grip_length", "Grip length", 0, 0)):
            spin = QDoubleSpinBox()
            spin.setRange(minimum, 10000)
            spin.setDecimals(2)
            spin.setSuffix(" mm")
            spin.setValue(value)
            spin.valueChanged.connect(self.changed)
            self.fields[key] = spin
            form.addRow(label, spin)
        self.fields["grip_length"].setSpecialValueText("Auto")
        self.fields["grip_length"].setRange(0, 10000)
        self.fields["grip_length"].setValue(0)
        self.fields["grip_length"].setToolTip("Length of each grip along the wall. Auto: barbs a third of the side "
                                              "(shared between the grips on it), ribs 1 mm.")
        self.grip_count = QSpinBox()
        self.grip_count.setRange(0, 50)
        self.grip_count.setSpecialValueText("Auto")
        self.grip_count.setToolTip("Grips on each side, evenly spaced. Auto: barbs one, ribs about every 15 mm.")
        self.grip_count.valueChanged.connect(self.changed)
        form.addRow("Grips per side", self.grip_count)
        # exact places: click on the body's wall where a grip should go (again on it to remove it)
        self.grip_points = []
        self._viewport = None
        self.btn_place = QPushButton("Click to place grips")
        self.btn_place.setCheckable(True)
        self.btn_place.setToolTip("Click on the body's wall (or rim) where each grip should sit; click a placed one "
                                  "again to remove it. Placed grips replace Grips per side.")
        self.btn_place.toggled.connect(self._placing)
        self.btn_clear = QPushButton("Clear")
        self.btn_clear.clicked.connect(self.clear_points)
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.btn_place, 1)
        lay.addWidget(self.btn_clear)
        form.addRow(row)
        self.place_row, self.form = row, form
        self.lbl_points = QLabel()
        self.lbl_points.setWordWrap(True)
        form.addRow(self.lbl_points)
        self.groove = QCheckBox("Cut a matching groove in the body")
        self.groove.setChecked(True)
        self.groove.setToolTip("Barbs and bead click into a groove cut into the body's wall (fit clearance all "
                               "round), so the lid stays on upside down. Crush ribs only press on the wall.")
        self.groove.toggled.connect(self.changed)
        form.addRow(self.groove)
        self.follow_edges = QCheckBox("Follow the rim's fillet / chamfer")
        self.follow_edges.setChecked(True)
        self.follow_edges.setToolTip("The inside of the lid hugs a rounded or chamfered rim (fit clearance kept) "
                                     "instead of leaving a square gap over it. Off: a straight cavity.")
        self.follow_edges.toggled.connect(self.changed)
        form.addRow(self.follow_edges)
        self.message = QLabel("A separate slip-over lid. Choose the opening direction; the source stays intact.")
        self.message.setWordWrap(True)
        form.addRow(self.message)
        self.main_layout.addLayout(form)
        self.add_buttons()
        self.body.currentIndexChanged.connect(self.changed)
        self.direction.currentIndexChanged.connect(self.changed)
        self.edge_kind.currentIndexChanged.connect(self.changed)
        self.edge_kind.currentIndexChanged.connect(self._edge_fields)
        self._edge_fields()
        self.grip.currentIndexChanged.connect(self.changed)
        self.grip.currentIndexChanged.connect(self._grip_fields)
        self._grip_fields()

    def _edge_fields(self):
        on = self.edge_kind.currentData() != "none"
        self.fields["edge_size"].setEnabled(on)
        show_fields(self.form, [self.fields["edge_size"]], on)

    def _grip_fields(self):
        grip = self.grip.currentData()
        on = grip != "none"
        for key in ("grip_size", "grip_height"):
            self.fields[key].setEnabled(on)
        self.groove.setEnabled(grip in ("barbs", "bead"))
        placeable = grip in ("barbs", "ribs")   # the bead goes all round
        self.fields["grip_length"].setEnabled(placeable)
        self.grip_count.setEnabled(placeable and not self.grip_points)
        self.btn_place.setEnabled(placeable and self._viewport is not None)
        self.btn_clear.setEnabled(placeable and bool(self.grip_points))
        if not placeable and self.btn_place.isChecked():
            self.btn_place.setChecked(False)
        # only what the chosen grip uses
        show_fields(self.form, [self.fields["grip_size"], self.fields["grip_height"]], on)
        show_fields(self.form, [self.groove], grip in ("barbs", "bead"))
        show_fields(self.form, [self.fields["grip_length"], self.grip_count, self.place_row, self.lbl_points], placeable)
        self.lbl_points.setText(f"{len(self.grip_points)} grip(s) placed by hand; shown in red in the preview."
                                if self.grip_points else "Grips are shown in red in the preview.")

    def attach(self, viewport):
        """Lets grips be placed by clicking on the body in `viewport` (its surface-point picking)."""
        self._viewport = viewport
        viewport.step_point_clicked.connect(self.toggle_point)
        self.finished.connect(self._detach)
        self._grip_fields()

    def _detach(self, *_):
        if self._viewport is not None:
            self._viewport.pick_step_mode = False
            try:
                self._viewport.step_point_clicked.disconnect(self.toggle_point)
            except (RuntimeError, TypeError):
                pass
            self._viewport = None

    def _placing(self, on):
        if self._viewport is not None:
            self._viewport.pick_step_mode = on

    def set_points(self, points):
        self.grip_points = [list(map(float, p)) for p in points]
        self._grip_fields()

    def toggle_point(self, point):
        """Adds a grip at a clicked point, or removes the placed one within REMOVE_MM of it."""
        p = np.asarray(point, dtype=float)
        near = [i for i, q in enumerate(self.grip_points) if np.linalg.norm(np.asarray(q) - p) < self.REMOVE_MM]
        if near:
            del self.grip_points[near[0]]
        else:
            self.grip_points.append([float(c) for c in p])
        self._grip_fields()
        self.changed.emit()

    def clear_points(self):
        self.grip_points = []
        self._grip_fields()
        self.changed.emit()

    def select_body(self, bid):
        index = self.body.findData(bid)
        if index >= 0:
            self.body.setCurrentIndex(index)

    def values(self):
        return self.body.currentData(), dict(direction=self.direction.currentText(), edge_kind=self.edge_kind.currentData(),
                                            grip=self.grip.currentData(),
                                            groove=self.groove.isEnabled() and self.groove.isChecked(),
                                            follow_edges=self.follow_edges.isChecked(),
                                            grip_count=self.grip_count.value(),
                                            grip_points=[list(p) for p in self.grip_points]
                                            if self.grip.currentData() in ("barbs", "ribs") else [],
                                            **{k: w.value() for k, w in self.fields.items()})
