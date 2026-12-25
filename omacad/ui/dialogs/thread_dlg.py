"""
Omacad - Thread & Coil Dialog
3D-Print optimized parametric thread dialog, docked in the right side panel.
"""

from typing import Optional
from PySide6.QtWidgets import (
    QFormLayout, QComboBox, QCheckBox, QLabel, QHBoxLayout, QPushButton, QGroupBox, QListWidget, QListWidgetItem,
)
from PySide6.QtCore import Qt, Signal
from omacad.model.document import Document
from omacad.ui.expr_spin import ExprDoubleSpinBox
from omacad.ui.dialogs.base import BaseFeatureDialog, show_fields


# Standard 3D-printing friendly thread presets: (Name, Dia, Pitch)
THREAD_PRESETS = [
    ("Custom", 0.0, 0.0),
    ("M6  (Pitch 1.25 mm)", 6.0, 1.25),
    ("M8  (Pitch 1.50 mm)", 8.0, 1.50),
    ("M10 (Pitch 2.00 mm)", 10.0, 2.00),
    ("M12 (Pitch 2.00 mm)", 12.0, 2.00),
    ("M14 (Pitch 2.00 mm)", 14.0, 2.00),
    ("M16 (Pitch 2.50 mm)", 16.0, 2.50),
    ("M20 (Pitch 2.50 mm)", 20.0, 2.50),
    ("M24 (Pitch 3.00 mm)", 24.0, 3.00),
    ("M30 (Pitch 3.50 mm)", 30.0, 3.50),
]


DEFAULT_LEAD_IN_TURNS = 0.3   # the short lead-in: works best for coils
LEAD_INS = (   # (label, taper on, turns the thread fades in and out over)
    ("Smooth ends", True, 0.75),
    ("Smooth ends, short", True, 0.3),
    ("None (full to the ends)", False, 0.75),
)


class ThreadDialog(BaseFeatureDialog):
    """Dialog for creating 3D-printable or CAD threads and coils."""

    changed = Signal()
    pick_face_requested = Signal()

    def __init__(self, doc: Document, parent=None, preselected_body_id: Optional[str] = None):
        super().__init__("Create Thread / Coil", parent)
        self.doc = doc
        self.plane_origin = None
        self.plane_normal = None
        self.plane_u = None
        self.plane_v = None

        self.body_ids = list(doc.bodies.keys())
        body_names = [doc.bodies[bid].name for bid in self.body_ids]

        form = QFormLayout()

        # Thread Type (Male bolt or Female nut/hole)
        self.cmb_type = QComboBox()
        self.cmb_type.addItem("Male (bolt)", False)
        self.cmb_type.addItem("Female (nut, hole)", True)
        self.cmb_type.currentIndexChanged.connect(self._on_type_changed)
        form.addRow("Thread Type:", self.cmb_type)

        # Presets
        self.cmb_preset = QComboBox()
        for name, dia, p in THREAD_PRESETS:
            self.cmb_preset.addItem(name, (dia, p))
        self.cmb_preset.setCurrentIndex(3)  # default to M10
        self.cmb_preset.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow("Preset:", self.cmb_preset)

        # Diameter
        self.spn_dia = ExprDoubleSpinBox()
        self.spn_dia.setRange(1.0, 500.0)
        self.spn_dia.setValue(10.0)
        self.spn_dia.setSuffix(" mm")
        self.spn_dia.valueChanged.connect(self._on_dim_changed)
        form.addRow("Diameter (D):", self.spn_dia)

        # Pitch
        self.spn_pitch = ExprDoubleSpinBox()
        self.spn_pitch.setRange(0.2, 50.0)
        self.spn_pitch.setValue(2.0)
        self.spn_pitch.setSuffix(" mm")
        self.spn_pitch.valueChanged.connect(self._on_dim_changed)
        form.addRow("Pitch:", self.spn_pitch)

        # Length
        self.spn_length = ExprDoubleSpinBox()
        self.spn_length.setRange(0.5, 2000.0)
        self.spn_length.setValue(25.0)
        self.spn_length.setSuffix(" mm")
        self.spn_length.valueChanged.connect(lambda _: self.changed.emit())
        self.spn_length.setToolTip("At least one turn (the pitch) long.")
        form.addRow("Length:", self.spn_length)

        # Target Body / Application Mode
        self.cmb_target = QComboBox()
        self.cmb_target.addItem("New body", None)
        for bid, bname in zip(self.body_ids, body_names):
            self.cmb_target.addItem(f"Apply to: {bname}", bid)
        if preselected_body_id and preselected_body_id in self.body_ids:
            idx = self.cmb_target.findData(preselected_body_id)
            if idx >= 0:
                self.cmb_target.setCurrentIndex(idx)
        self.cmb_target.currentIndexChanged.connect(self._on_target_changed)
        form.addRow("Target:", self.cmb_target)

        # 3D Printing & Profile Group
        grp_3d = QGroupBox("Gängprofil & Optimeringar")
        grp_lay = QFormLayout(grp_3d)      # a form, so the panel rule keeps every choice whole

        # Profile type selector
        self.cmb_profile = QComboBox()
        for label, key, tip in (("Trapezoid 45°", "trapezoidal_45", "Prints without support"),
                                ("Round", "round", "A round coil or thread"),
                                ("ISO 60°", "iso_60", "Standard metric thread")):
            self.cmb_profile.addItem(label, key)
            self.cmb_profile.setItemData(self.cmb_profile.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.cmb_profile.currentIndexChanged.connect(lambda _: self.changed.emit())
        grp_lay.addRow("Profile:", self.cmb_profile)

        # Clearance row
        self.spn_clearance = ExprDoubleSpinBox()
        self.spn_clearance.setRange(0.0, 2.0)
        self.spn_clearance.setSingleStep(0.05)
        self.spn_clearance.setValue(0.0)
        self.spn_clearance.setSuffix(" mm")
        self.spn_clearance.setToolTip("Set a gap between mating threads, for example for 3D printing.")
        self.spn_clearance.valueChanged.connect(lambda _: self.changed.emit())
        grp_lay.addRow("Clearance:", self.spn_clearance)

        self.cmb_taper = QComboBox()
        for label, on, turns in LEAD_INS:
            self.cmb_taper.addItem(label, (on, turns))
        self.cmb_taper.setToolTip("Fasar in och ut gängans start och slut så bulten glider i muttern utan att skära snett. "
                                  "Short fasar på en tredjedels varv i stället för tre kvarts.")
        self.set_lead_in(True, DEFAULT_LEAD_IN_TURNS)
        self.cmb_taper.currentIndexChanged.connect(lambda _: self.changed.emit())
        grp_lay.addRow("Lead-in:", self.cmb_taper)

        self.chk_run_out = QCheckBox("Run out at open ends")
        self.chk_run_out.setToolTip("A thread in a hole runs on out through an end that opens into the air, so the screw "
                                    "finds it, instead of starting with a blunt step in the mouth.")
        self.chk_run_out.setChecked(True)
        self.chk_run_out.toggled.connect(lambda _: self.changed.emit())
        grp_lay.addRow("", self.chk_run_out)

        form.addRow(grp_3d)

        # Placement Face button & label
        self.btn_face = QPushButton("Pick face…")
        self.btn_face.setToolTip("Click a face, a plane, or the outside or inside of a cylinder in the 3D view.")
        self.btn_face.setAutoDefault(False)
        self.btn_face.clicked.connect(self.pick_face_requested)
        self.lbl_face = QLabel("Default: XY ground plane")
        self.lbl_face.setWordWrap(True)
        self.lbl_face.setStyleSheet("color: #9AA0A6; font-size: 11px;")
        face_row = QHBoxLayout()
        face_row.setContentsMargins(0, 0, 0, 0)
        face_row.addWidget(self.btn_face)
        face_row.addWidget(self.lbl_face, 1)
        form.addRow("Start Face:", face_row)

        # Where along the cylinder the thread sits (only when a cylinder was picked: its length is known)
        self.host_length = None
        self.cmb_anchor = QComboBox()
        self.cmb_anchor.addItem("Bottom", "bottom")
        self.cmb_anchor.addItem("Top", "top")
        self.cmb_anchor.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.spn_gap = ExprDoubleSpinBox()
        self.spn_gap.setRange(0.0, 2000.0)
        self.spn_gap.setValue(0.0)
        self.spn_gap.setSuffix(" mm")
        self.spn_gap.setToolTip("Free space kept between the cylinder end and the start of the thread.")
        self.spn_gap.valueChanged.connect(lambda _: self.changed.emit())
        anchor_row = QHBoxLayout()
        anchor_row.setContentsMargins(0, 0, 0, 0)
        anchor_row.addWidget(self.cmb_anchor, 1)
        anchor_row.addWidget(self.spn_gap)
        form.addRow("Place at:", anchor_row)
        self.host_diameter = None          # the picked cylinder's diameter (None: no cylinder)
        self.chk_follow = QCheckBox("Follow the cylinder")
        self.chk_follow.setToolTip("The thread keeps sitting on the cylinder when an earlier step (Offset Face ...) changes "
                                   "its diameter. The difference between the typed diameter and the cylinder's is kept.")
        self.chk_follow.toggled.connect(self._follow_toggled)
        form.addRow("", self.chk_follow)
        self.pair_form_rows(form, [
            (self.cmb_type, self.cmb_preset),
            (self.spn_dia, self.spn_pitch),
            (self.spn_length, self.cmb_target)])
        self._update_anchor_enabled()

        self.main_layout.addLayout(form)
        self.add_buttons()

    def _follow_toggled(self, on: bool):
        if on and self.host_diameter is not None and abs(self.spn_dia.value() - self.host_diameter) > 1e-6 \
                and not getattr(self, "_loading", False):
            self.spn_dia.setValue(self.host_diameter)       # switching it on: take the cylinder's diameter as it is now
        self.changed.emit()

    def set_host(self, diameter, follow: bool):
        """Used when editing an existing thread: the cylinder's diameter as it is now, and whether the thread follows it."""
        self.host_diameter = diameter
        self._loading = True
        try:
            self.chk_follow.setChecked(bool(follow) and diameter is not None)
        finally:
            self._loading = False
        self._update_anchor_enabled()

    def _update_anchor_enabled(self):
        known = self.host_length is not None
        self.chk_follow.setEnabled(known and self.host_diameter is not None)
        if not (known and self.host_diameter is not None):
            self.chk_follow.setChecked(False)
        for w in (self.cmb_anchor, self.spn_gap):
            w.setEnabled(known)
            w.setToolTip("Pick a cylinder (outside or inside) to choose which end the thread starts from." if not known
                         else w.toolTip())

    def set_anchor(self, anchor: str, gap: float, host_length):
        """Used when editing an existing thread."""
        self.host_length = host_length
        self.cmb_anchor.setCurrentIndex(max(0, self.cmb_anchor.findData(anchor)))
        self.spn_gap.setValue(float(gap))
        self._update_anchor_enabled()

    def select_body(self, body_id: str):
        """Allows interactive clicking in 3D viewport to update selected body."""
        idx = self.cmb_target.findData(body_id)
        if idx >= 0:
            self.cmb_target.setCurrentIndex(idx)

    def _on_type_changed(self):
        is_female = self.cmb_type.currentData()
        # If female, automatically default operation suggestion to apply on existing body if available
        if is_female and self.cmb_target.currentIndex() == 0 and len(self.body_ids) > 0:
            self.cmb_target.setCurrentIndex(1)
        self.changed.emit()

    def _on_preset_changed(self):
        data = self.cmb_preset.currentData()
        if data and data[0] > 0.0:
            self.spn_dia.blockSignals(True)
            self.spn_pitch.blockSignals(True)
            self.spn_dia.setValue(data[0])
            self.spn_pitch.setValue(data[1])
            self.spn_dia.blockSignals(False)
            self.spn_pitch.blockSignals(False)
        self.changed.emit()

    def _on_dim_changed(self):
        # Switch preset combo to Custom if values don't match
        cur_dia = self.spn_dia.value()
        cur_pitch = self.spn_pitch.value()
        self.spn_length.setMinimum(cur_pitch)      # a thread is at least one turn long (the kernel would stretch it silently)
        matched = False
        for idx in range(1, self.cmb_preset.count()):
            d, p = self.cmb_preset.itemData(idx)
            if abs(cur_dia - d) < 1e-3 and abs(cur_pitch - p) < 1e-3:
                self.cmb_preset.blockSignals(True)
                self.cmb_preset.setCurrentIndex(idx)
                self.cmb_preset.blockSignals(False)
                matched = True
                break
        if not matched:
            self.cmb_preset.blockSignals(True)
            self.cmb_preset.setCurrentIndex(0)  # Custom
            self.cmb_preset.blockSignals(False)
        self.changed.emit()

    def _on_target_changed(self):
        self.changed.emit()

    def set_plane(self, plane):
        if plane is None:
            self.host_length = None
            self.host_diameter = None
            self._update_anchor_enabled()
            self.plane_origin = None
            self.plane_normal = None
            self.plane_u = None
            self.plane_v = None
            self.lbl_face.setText("Default: XY ground plane")
            self.changed.emit()
            return

        self.host_length = None            # a plain face has no "other end"
        self.host_diameter = None
        self._update_anchor_enabled()
        self.plane_origin = list(map(float, plane.origin))
        self.plane_normal = list(map(float, plane.normal))
        self.plane_u = list(map(float, plane.u_axis)) if hasattr(plane, "u_axis") else None
        self.plane_v = list(map(float, plane.v_axis)) if hasattr(plane, "v_axis") else None
        p_name = getattr(plane, "name", "Selected Face")
        self.lbl_face.setText(f"{p_name}")
        self.changed.emit()

    def apply_cylinder_info(self, info: dict, body_id: Optional[str] = None):
        """Automatically configure thread settings from a clicked cylindrical surface (inside or outside)."""
        dia = float(info["diameter"])
        length = float(info["length"])
        is_internal = bool(info["is_internal"])

        self.spn_dia.blockSignals(True)
        self.spn_length.blockSignals(True)
        self.cmb_type.blockSignals(True)
        self.cmb_target.blockSignals(True)

        self.spn_dia.setValue(dia)
        self.spn_length.setValue(length)

        # Thread Type: Female if inside hole, Male if outside cylinder
        self.cmb_type.setCurrentIndex(1 if is_internal else 0)

        # Select target body if given
        if body_id and body_id in self.body_ids:
            idx = self.cmb_target.findData(body_id)
            if idx >= 0:
                self.cmb_target.setCurrentIndex(idx)

        # Automatically select recommended pitch for measured diameter
        # First check standard presets (e.g. M6, M8, M10, M12, M14, M16, M20, M24, M30)
        found_preset = False
        for p_idx in range(1, self.cmb_preset.count()):
            pd, pp = self.cmb_preset.itemData(p_idx)
            if abs(dia - pd) < 0.2:
                self.spn_pitch.blockSignals(True)
                self.spn_pitch.setValue(pp)
                self.spn_pitch.blockSignals(False)
                self.cmb_preset.blockSignals(True)
                self.cmb_preset.setCurrentIndex(p_idx)
                self.cmb_preset.blockSignals(False)
                found_preset = True
                break
        if not found_preset:
            # Automatic recommended pitch for 3D printing based on diameter
            if dia <= 3.5:
                rec_pitch = 0.7
            elif dia <= 5.5:
                rec_pitch = 1.0
            elif dia <= 7.0:
                rec_pitch = 1.25
            elif dia <= 9.0:
                rec_pitch = 1.5
            elif dia <= 15.0:
                rec_pitch = 2.0
            elif dia <= 22.0:
                rec_pitch = 2.5
            elif dia <= 28.0:
                rec_pitch = 3.0
            else:
                rec_pitch = 3.5
            self.spn_pitch.blockSignals(True)
            self.spn_pitch.setValue(rec_pitch)
            self.spn_pitch.blockSignals(False)

        # Plane placement along cylinder axis and bottom origin
        self.plane_origin = list(map(float, info["origin"]))
        self.plane_normal = list(map(float, info["axis"]))
        self.plane_u = list(map(float, info.get("u_axis", [1, 0, 0])))
        self.plane_v = list(map(float, info.get("v_axis", [0, 1, 0])))

        self.host_length = length
        self.host_diameter = dia
        self._update_anchor_enabled()
        self._loading = True
        try:
            self.chk_follow.setChecked(True)               # a thread on a cylinder follows it by default
        finally:
            self._loading = False
        kind_desc = "Internal hole" if is_internal else "External cylinder"
        self.lbl_face.setText(f"{kind_desc} (Ø{dia:g} mm, L={length:g} mm)")

        self.spn_dia.blockSignals(False)
        self.spn_length.blockSignals(False)
        self.cmb_type.blockSignals(False)
        self.cmb_target.blockSignals(False)

        self._on_dim_changed()
        self.changed.emit()

    def set_lead_in(self, on: bool, turns: float) -> None:
        """Selects the lead-in entry that matches a thread step's settings (the nearest length when it was edited)."""
        best = min(range(self.cmb_taper.count()),
                   key=lambda i: (self.cmb_taper.itemData(i)[0] != on, abs(self.cmb_taper.itemData(i)[1] - turns) if on else 0))
        self.cmb_taper.setCurrentIndex(best)

    def get_expressions(self) -> dict:
        out = {"diameter": self.spn_dia.expression(), "pitch": self.spn_pitch.expression(),
               "length": self.spn_length.expression(), "clearance": self.spn_clearance.expression(),
               "anchor_gap": self.spn_gap.expression()}
        return {k: v for k, v in out.items() if v}

    def get_values(self):
        is_female = bool(self.cmb_type.currentData())
        target_bid = self.cmb_target.currentData()
        profile_type = str(self.cmb_profile.currentData() or "trapezoidal_45")
        op = "cut" if (target_bid and is_female) else ("join" if target_bid else "new_body")

        return {
            "diameter": self.spn_dia.value(),
            "pitch": self.spn_pitch.value(),
            "length": self.spn_length.value(),
            "is_female": is_female,
            "clearance": self.spn_clearance.value(),
            "profile": profile_type,
            "taper_lead_in": bool(self.cmb_taper.currentData()[0]),
            "taper_turns": float(self.cmb_taper.currentData()[1]),
            "run_out": bool(op == "cut" and self.chk_run_out.isChecked()),
            "target_body_id": target_bid,
            "operation": op,
            "plane_origin": self.plane_origin,
            "plane_normal": self.plane_normal,
            "plane_u": self.plane_u,
            "plane_v": self.plane_v,
            "anchor": str(self.cmb_anchor.currentData() or "bottom"),
            "anchor_gap": self.spn_gap.value(),
            "host_length": self.host_length,
            "follow_host": bool(self.chk_follow.isChecked() and self.chk_follow.isEnabled()),
            "host_offset": (self.spn_dia.value() - self.host_diameter) if self.host_diameter is not None else 0.0,
        }




class ThreadPinDialog(BaseFeatureDialog):
    """Create a plain placement cylinder ('Thread Pin') to move into position before Cut Thread."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__("Thread Pin", parent)

        grp = QGroupBox("Pin Size")
        form = QFormLayout(grp)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.spn_dia = ExprDoubleSpinBox()
        self.spn_dia.setRange(2.0, 300.0)
        self.spn_dia.setValue(10.0)
        self.spn_dia.setSingleStep(1.0)
        self.spn_dia.setSuffix(" mm")
        self.spn_dia.valueChanged.connect(lambda _: self.changed.emit())
        form.addRow("Diameter:", self.spn_dia)

        self.spn_length = ExprDoubleSpinBox()
        self.spn_length.setRange(2.0, 500.0)
        self.spn_length.setValue(25.0)
        self.spn_length.setSingleStep(1.0)
        self.spn_length.setSuffix(" mm")
        self.spn_length.valueChanged.connect(lambda _: self.changed.emit())
        form.addRow("Length:", self.spn_length)

        self.main_layout.addWidget(grp)
        note = QLabel("Move this pin into place (M), then run Cut Thread.")
        note.setWordWrap(True)
        self.main_layout.addWidget(note)
        self.add_buttons()

    def get_values(self) -> dict:
        return {"diameter": self.spn_dia.value(), "length": self.spn_length.value()}

    def get_expressions(self) -> dict:
        out = {"radius": f"({self.spn_dia.expression()}) / 2" if self.spn_dia.expression() else "",
               "height": self.spn_length.expression()}
        return {k: v for k, v in out.items() if v}


class CutThreadDialog(BaseFeatureDialog):
    """Thread a placed cylinder pin, cut it into one or more target bodies, and apply clearance + lead-in chamfer."""

    changed = Signal()

    @staticmethod
    def _boxes_overlap(bb_a, bb_b) -> bool:
        return (
            bb_a[0] <= bb_b[3] and bb_a[3] >= bb_b[0]
            and bb_a[1] <= bb_b[4] and bb_a[4] >= bb_b[1]
            and bb_a[2] <= bb_b[5] and bb_a[5] >= bb_b[2]
        )

    def __init__(self, doc, parent=None, selected_ids=None):
        super().__init__("Cut Thread", parent)
        self.doc = doc
        self._bodies = list(doc.bodies.values()) if doc else []

        grp = QGroupBox("Bodies")
        form = QFormLayout(grp)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.lst_targets = QListWidget()
        self.lst_targets.setMaximumHeight(min(120, max(54, len(self._bodies) * 24 + 8)))
        self.cmb_pin = QComboBox()
        for b in self._bodies:
            self.cmb_pin.addItem(b.name, b.body_id)

        # Smart defaults: pick a Thread Pin (or second body) as pin, and overlapping/selected bodies as targets
        sel = list(selected_ids or [])
        pin_idx = next((i for i, b in enumerate(self._bodies) if "Thread Pin" in b.name or "Cylinder" in b.name), -1)
        if len(sel) >= 2:
            if pin_idx >= 0 and self._bodies[pin_idx].body_id in sel:
                p_idx = pin_idx
            else:
                p_idx = next((i for i, b in enumerate(self._bodies) if b.body_id == sel[-1]), 0)
            self.cmb_pin.setCurrentIndex(p_idx)
            pin_id = self.cmb_pin.currentData()
            default_targets = {bid for bid in sel if bid != pin_id}
        else:
            if pin_idx >= 0 and len(self._bodies) >= 2:
                self.cmb_pin.setCurrentIndex(pin_idx)
            elif len(self._bodies) >= 2:
                self.cmb_pin.setCurrentIndex(1)
            default_targets = self._default_target_ids(self.cmb_pin.currentData())

        self._populate_targets(default_targets)
        self.lst_targets.itemChanged.connect(lambda _: self.changed.emit())
        self.cmb_pin.currentIndexChanged.connect(self._on_pin_changed)
        form.addRow("Target Bodies:", self.lst_targets)
        form.addRow("Thread Pin:", self.cmb_pin)
        self.main_layout.addWidget(grp)

        grp_t = QGroupBox("Thread, Tolerance & Chamfer")
        form_t = QFormLayout(grp_t)
        form_t.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.cmb_profile = QComboBox()
        self.cmb_profile.addItem("3D Print (45° Trapezoidal)", "trapezoidal_45")
        self.cmb_profile.addItem("ISO Metric (60°)", "iso_60")
        self.cmb_profile.addItem("Bottle / Jar (Round)", "round")
        self.cmb_profile.currentIndexChanged.connect(lambda _: self.changed.emit())
        form_t.addRow("Profile:", self.cmb_profile)

        self.spn_pitch = ExprDoubleSpinBox()
        self.spn_pitch.setRange(0.4, 20.0)
        self.spn_pitch.setValue(2.0)
        self.spn_pitch.setSingleStep(0.25)
        self.spn_pitch.setSuffix(" mm")
        self.spn_pitch.valueChanged.connect(lambda _: self.changed.emit())
        form_t.addRow("Pitch:", self.spn_pitch)

        self.spn_clearance = ExprDoubleSpinBox()
        self.spn_clearance.setRange(0.0, 2.0)
        self.spn_clearance.setValue(0.2)
        self.spn_clearance.setSingleStep(0.05)
        self.spn_clearance.setSuffix(" mm")
        self.spn_clearance.setToolTip("3D-printer clearance gap between screw and hole.")
        self.spn_clearance.valueChanged.connect(lambda _: self.changed.emit())
        form_t.addRow("Clearance:", self.spn_clearance)

        self.chk_chamfer = QCheckBox("Lead-in chamfer (hole & screw)")
        self.chk_chamfer.setChecked(True)
        self.chk_chamfer.toggled.connect(lambda on: (show_fields(form_t, [self.spn_chamfer], on), self.changed.emit()))
        form_t.addRow(self.chk_chamfer)

        self.spn_chamfer = ExprDoubleSpinBox()
        self.spn_chamfer.setRange(0.1, 10.0)
        self.spn_chamfer.setValue(1.0)
        self.spn_chamfer.setSingleStep(0.2)
        self.spn_chamfer.setSuffix(" mm")
        self.spn_chamfer.valueChanged.connect(lambda _: self.changed.emit())
        form_t.addRow("Chamfer size:", self.spn_chamfer)
        show_fields(form_t, [self.spn_chamfer], self.chk_chamfer.isChecked())

        self.chk_keep_screw = QCheckBox("Keep screw body")
        self.chk_keep_screw.setChecked(True)
        self.chk_keep_screw.toggled.connect(lambda _: self.changed.emit())
        form_t.addRow(self.chk_keep_screw)

        self.main_layout.addWidget(grp_t)
        self.add_buttons()

    def _default_target_ids(self, pin_id: Optional[str]) -> set:
        pin = self.doc.bodies.get(pin_id) if (self.doc and pin_id) else None
        others = [b for b in self._bodies if b.body_id != pin_id]
        if not others:
            return set()
        if pin is not None and pin.manifold is not None:
            pin_bb = pin.manifold.bounding_box()
            overlapping = {
                b.body_id for b in others
                if b.manifold is not None and self._boxes_overlap(b.manifold.bounding_box(), pin_bb)
            }
            if overlapping:
                return overlapping
        return {others[0].body_id}

    def _populate_targets(self, checked_ids: set) -> None:
        pin_id = self.cmb_pin.currentData()
        self.lst_targets.blockSignals(True)
        self.lst_targets.clear()
        for b in self._bodies:
            if b.body_id == pin_id:
                continue
            item = QListWidgetItem(b.name)
            item.setData(Qt.ItemDataRole.UserRole, b.body_id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if b.body_id in checked_ids else Qt.CheckState.Unchecked)
            self.lst_targets.addItem(item)
        self.lst_targets.blockSignals(False)

    def _on_pin_changed(self, _index: int) -> None:
        pin_id = self.cmb_pin.currentData()
        checked = {bid for bid in self.target_body_ids() if bid != pin_id}
        if not checked:
            checked = self._default_target_ids(pin_id)
        self._populate_targets(checked)
        self.changed.emit()

    def target_body_ids(self) -> list:
        return [
            self.lst_targets.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.lst_targets.count())
            if self.lst_targets.item(i).checkState() == Qt.CheckState.Checked
        ]

    def get_values(self) -> dict:
        target_ids = self.target_body_ids()
        return {
            "target_body_id": target_ids[0] if target_ids else None,
            "target_body_ids": target_ids,
            "pin_body_id": self.cmb_pin.currentData(),
            "pitch": self.spn_pitch.value(),
            "profile": str(self.cmb_profile.currentData() or "trapezoidal_45"),
            "clearance": self.spn_clearance.value(),
            "chamfer": self.spn_chamfer.value() if self.chk_chamfer.isChecked() else 0.0,
            "keep_screw": self.chk_keep_screw.isChecked(),
        }

    def get_expressions(self) -> dict:
        out = {
            "pitch": self.spn_pitch.expression(),
            "clearance": self.spn_clearance.expression(),
            "chamfer": self.spn_chamfer.expression() if self.chk_chamfer.isChecked() else "",
        }
        return {k: v for k, v in out.items() if v}
