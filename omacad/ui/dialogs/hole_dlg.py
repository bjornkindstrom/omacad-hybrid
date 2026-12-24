"""Parametric Hole command settings."""
import math
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFormLayout, QComboBox, QCheckBox, QLabel, QPushButton, QWidget, QHBoxLayout, QDoubleSpinBox
from omacad.model import print_holes
from omacad.ui.dialogs.base import BaseFeatureDialog
from omacad.ui.expr_spin import ExprDoubleSpinBox
from omacad.ui.settings import get_settings
from omacad.ui.theme_icons import tool_icon


class HoleDialog(BaseFeatureDialog):
    changed = Signal()
    pick_requested = Signal()
    place_requested = Signal()
    all_corners_requested = Signal()

    def __init__(self, parent=None, values=None, editing=False, embedded=False):
        super().__init__("Hole", parent, embedded)
        v = values or {}
        form = QFormLayout()
        self._row_labels = {}
        self.points = list(v.get("points", []))
        self.plane = None
        self.lbl_points = QLabel(f"{len(self.points)} point(s) selected" if self.points else "No points selected")
        self.btn_pick = QPushButton("Pick face")
        self.btn_pick.clicked.connect(self.pick_requested.emit)
        self._row(form, "Face or plane", "📍", self.btn_pick)
        self.btn_place = QPushButton("Place holes")
        self.btn_place.clicked.connect(self.place_requested.emit)
        self.btn_place.setEnabled(False)
        self._row(form, "Centres", "🎯", self.btn_place)
        self.btn_all_corners = QPushButton("In all corners")
        self.btn_all_corners.setToolTip("Place matching holes at all corners of the surface with chamfer")
        self.btn_all_corners.clicked.connect(self.all_corners_requested.emit)
        self.btn_all_corners.setEnabled(False)
        self._row(form, "All corners", "🔳", self.btn_all_corners)
        self._row(form, "Placed points", "🔵", self.lbl_points)
        self.cmb_fit = QComboBox()
        self.cmb_fit.addItem("Own measures", None)
        for fit, text in print_holes.FITS:
            self.cmb_fit.addItem(text, fit)
        self.cmb_fit.setToolTip("Fills in the hole for a screw that goes through freely, one whose cap head sinks in, one with a "
                                "countersunk head, or a brass insert that is melted in. Every value can still be changed.")
        self._row(form, "Made for", "🔩", self.cmb_fit)
        self.cmb_size = QComboBox()
        self.cmb_size.setToolTip("Thread size of the screw or insert")
        self._row(form, "Size", "📏", self.cmb_size)
        self.spn_extra = QDoubleSpinBox()
        self.spn_extra.setRange(-0.5, 1.0)
        self.spn_extra.setSingleStep(0.05)
        self.spn_extra.setSuffix(" mm")
        self.spn_extra.setToolTip("Added to every diameter: raise it if holes come out too tight on your printer. Remembered.")
        self._row(form, "Printer extra", "↔️", self.spn_extra)
        self.chk_teardrop = QCheckBox("Drop shape")
        self.chk_teardrop.setChecked(bool(v.get("teardrop", False)))
        self.chk_teardrop.setToolTip("Holes that lie down get a 45° roof, so they print without support. "
                                     "Upright holes stay round. Up is Z.")
        self._row(form, "Lying holes", "💧", self.chk_teardrop)
        self.cmb_type = QComboBox()
        self.cmb_type.addItem(tool_icon("🕳️", 18), "Simple", "simple")
        self.cmb_type.addItem(tool_icon("🔩", 18), "Counterbore", "counterbore")
        self.cmb_type.addItem(tool_icon("🔺", 18), "Countersink", "countersink")
        self.cmb_type.setCurrentIndex(max(0, self.cmb_type.findData(v.get("hole_type", "simple"))))
        self._row(form, "Hole type", "🕳️", self.cmb_type)
        self.spn_diameter = self._spin(v.get("diameter", 6.0), 0.01, "Hole diameter")
        self._row(form, "Hole diameter", "📏", self.spn_diameter)
        self.chk_through = QCheckBox("Through all")
        self.chk_through.setChecked(bool(v.get("through", False)))
        self._row(form, "Extent", "⬇️", self.chk_through)
        self.spn_depth = self._spin(v.get("depth", 10.0), 0.01, "Hole depth")
        self._row(form, "Hole depth", "↕️", self.spn_depth)
        self.spn_cb_diameter = self._spin(v.get("cb_diameter", 12.0), 0.01, "Counterbore diameter")
        self._row(form, "Head diameter", "📏", self.spn_cb_diameter)
        self.spn_cb_depth = self._spin(v.get("cb_depth", 4.0), 0.01, "Counterbore depth")
        self._row(form, "Head depth", "⬇️", self.spn_cb_depth)
        self.spn_cs_diameter = self._spin(v.get("cs_diameter", 12.0), 0.01, "Countersink diameter")
        self._row(form, "Head diameter", "📏", self.spn_cs_diameter)
        self.spn_cs_angle = self._spin(v.get("cs_angle", 90.0), 10.0, "Countersink angle", 170.0, " °")
        self._row(form, "Head angle", "⌒", self.spn_cs_angle)
        self.cmb_tip = QComboBox()
        self.cmb_tip.addItem(tool_icon("➖", 18), "Flat", "flat")
        self.cmb_tip.addItem(tool_icon("🔻", 18), "Angled drill point", "angle")
        self.cmb_tip.setCurrentIndex(max(0, self.cmb_tip.findData(v.get("tip", "flat"))))
        self._row(form, "Drill point", "🔻", self.cmb_tip)
        self.spn_tip_angle = self._spin(v.get("tip_angle", 118.0), 10.0, "Drill tip angle", 170.0, " °")
        self._row(form, "Tip angle", "⌒", self.spn_tip_angle)
        old_angle = float(v.get("chamfer_angle", 45.0))
        legacy_depth = float(v.get("chamfer", 0.0)) / max(0.01745, math.tan(math.radians(old_angle)))
        self.spn_chamfer_depth = self._spin(v.get("chamfer_depth", legacy_depth), 0.0,
                                             "Maximum axial reach from the selected start face. Chamfer size and angle also limit its actual depth.")
        self._row(form, "Max chamfer depth", "◢", self.spn_chamfer_depth)
        self.spn_chamfer_angle = self._spin(v.get("chamfer_angle", 45.0), 1.0, "Chamfer angle from top face", 89.0, " °")
        self._row(form, "Chamfer angle", "⌒", self.spn_chamfer_angle)
        for combo in (self.cmb_fit, self.cmb_size):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)       # so that two share a row; the longest text is checked by a test
        self.pair_form_rows(form, [
            (self.btn_pick, self.btn_place),
            (self.cmb_fit, self.cmb_size),
            (self.spn_extra, self.chk_teardrop),
            (self.cmb_type, self.chk_through),
            (self.spn_diameter, self.spn_depth),
            (self.spn_cb_diameter, self.spn_cb_depth),
            (self.spn_cs_diameter, self.spn_cs_angle),
            (self.cmb_tip, self.spn_tip_angle),
            (self.spn_chamfer_depth, self.spn_chamfer_angle)])
        self.main_layout.addLayout(form)
        self.add_buttons()
        self.cmb_type.currentIndexChanged.connect(self._sync)
        self.chk_through.toggled.connect(self._sync)
        self.cmb_tip.currentIndexChanged.connect(self._sync)
        for w in (self.spn_diameter, self.spn_depth, self.spn_cb_diameter, self.spn_cb_depth,
                  self.spn_cs_diameter, self.spn_cs_angle, self.spn_tip_angle, self.spn_chamfer_depth,
                  self.spn_chamfer_angle):
            w.valueChanged.connect(self._measure_changed)
        self._filling = False
        self.spn_extra.setValue(float(get_settings().get("print_hole_extra", 0.0)))
        if print_holes.recognise(self.values(), self.spn_extra.value()) is None and print_holes.recognise(self.values()):
            self.spn_extra.setValue(0.0)             # made before the printer's extra was set
        self._name_measures()
        self.cmb_fit.currentIndexChanged.connect(self._fit_chosen)
        self.cmb_size.currentIndexChanged.connect(self._fill)
        self.spn_extra.valueChanged.connect(self._extra_changed)
        self.chk_teardrop.toggled.connect(lambda _: self.changed.emit())
        self._sync()

    # ---- Screw and insert sizes ------------------------------------------------------------------
    def _list_sizes(self, fit, size=None):
        """The sizes that exist for `fit`; keeps the chosen one if it can."""
        size = size or self.cmb_size.currentData() or "M3"
        self.cmb_size.blockSignals(True)
        self.cmb_size.clear()
        for name in print_holes.sizes_for(fit):
            self.cmb_size.addItem(name, name)
        at = self.cmb_size.findData(size)
        self.cmb_size.setCurrentIndex(at if at >= 0 else self.cmb_size.findData("M3"))
        self.cmb_size.blockSignals(False)

    def _fit_chosen(self, *_):
        fit = self.cmb_fit.currentData()
        if fit:
            self._list_sizes(fit)
            self.chk_teardrop.setChecked(True)
        self._fill()

    def _extra_changed(self, value):
        get_settings().set("print_hole_extra", round(value, 3))
        self._fill()

    def _fill(self, *_):
        """Put the measures of the chosen screw or insert in the fields."""
        fit = self.cmb_fit.currentData()
        if fit:
            v = print_holes.hole_values(fit, self.cmb_size.currentData(), self.spn_extra.value())
            self._filling = True
            self.cmb_type.setCurrentIndex(self.cmb_type.findData(v["hole_type"]))
            self.chk_through.setChecked(v["through"])
            for key, field in (("diameter", self.spn_diameter), ("depth", self.spn_depth),
                               ("cb_diameter", self.spn_cb_diameter), ("cb_depth", self.spn_cb_depth),
                               ("cs_diameter", self.spn_cs_diameter), ("cs_angle", self.spn_cs_angle)):
                if key in v:
                    field.set_expression(str(v[key]))        # a plain number: a formula there goes
            if "tip" in v:
                self.cmb_tip.setCurrentIndex(self.cmb_tip.findData(v["tip"]))
            self._filling = False
        self._show_fields()

    def _name_measures(self):
        """Show the screw or insert the measures belong to, or "Own measures" once one of them was changed."""
        known = print_holes.recognise(self.values(), self.spn_extra.value())
        if known is not None and known[0] == self.cmb_fit.currentData() and known[1] == self.cmb_size.currentData():
            return
        self.cmb_fit.blockSignals(True)
        self.cmb_fit.setCurrentIndex(self.cmb_fit.findData(known[0]) if known else 0)
        self.cmb_fit.blockSignals(False)
        if known:
            self._list_sizes(*known)

    def _measure_changed(self, *_):
        if not self._filling:
            self._sync()

    def _row(self, form, text, symbol, field):
        label = QWidget()
        layout = QHBoxLayout(label)
        layout.setContentsMargins(0, 0, 5, 0)
        layout.setSpacing(6)
        icon = QLabel()
        icon.setPixmap(tool_icon(symbol, 16).pixmap(16, 16))
        icon.setFixedSize(16, 16)
        caption = QLabel(text)
        layout.addWidget(icon)
        layout.addWidget(caption)
        layout.addStretch(1)
        form.addRow(label, field)
        self._row_labels[field] = label

    @staticmethod
    def _spin(value, minimum, tooltip, maximum=10000.0, suffix=" mm"):
        w = ExprDoubleSpinBox()
        w.setRange(minimum, maximum)
        w.setDecimals(3)
        w.setSuffix(suffix)
        w.setValue(float(value))
        w.setToolTip(tooltip)
        return w

    def _sync(self, *_):
        if not self._filling:
            self._name_measures()
            self._show_fields()

    def _show_fields(self):
        kind = self.cmb_type.currentData()
        made_for = self.cmb_fit.currentData() is not None
        for w, show in ((self.cmb_size, made_for), (self.spn_extra, made_for),
                        (self.spn_depth, not self.chk_through.isChecked()),
                        (self.spn_cb_diameter, kind == "counterbore"),
                        (self.spn_cb_depth, kind == "counterbore"),
                        (self.spn_cs_diameter, kind == "countersink"),
                        (self.spn_cs_angle, kind == "countersink"),
                        (self.cmb_tip, not self.chk_through.isChecked()),
                        (self.spn_tip_angle, not self.chk_through.isChecked() and self.cmb_tip.currentData() == "angle"),
                        (self.spn_chamfer_depth, kind != "countersink"),
                        (self.spn_chamfer_angle, kind != "countersink")):
            w.setVisible(show)
            if w in self._row_labels:
                self._row_labels[w].setVisible(show)
        self.changed.emit()

    def set_points(self, points):
        self.points = list(points)
        prefix = f"Plane: {self.plane.name}; " if self.plane is not None else ""
        self.lbl_points.setText(f"{prefix}{len(self.points)} point(s) placed" if self.points else f"{prefix}No points placed")

    def set_plane(self, plane):
        self.plane = plane
        self.btn_place.setEnabled(plane is not None)
        self.btn_all_corners.setEnabled(plane is not None)
        if plane is not None:
            self.lbl_points.setText(f"Plane: {plane.name}; {len(self.points)} point(s) selected")

    def set_placing(self, active: bool):
        """Update button label to indicate placing state."""
        if active:
            self.btn_place.setText("Esc pauses")
        else:
            self.btn_place.setText("Place holes")

    def values(self):
        return {"points": self.points, "hole_type": self.cmb_type.currentData(),
                "diameter": self.spn_diameter.value(), "depth": self.spn_depth.value(),
                "through": self.chk_through.isChecked(), "cb_diameter": self.spn_cb_diameter.value(),
                "cb_depth": self.spn_cb_depth.value(), "cs_diameter": self.spn_cs_diameter.value(),
                "cs_angle": self.spn_cs_angle.value(), "tip": self.cmb_tip.currentData(),
                "tip_angle": self.spn_tip_angle.value(), "chamfer_depth": self.spn_chamfer_depth.value(),
                "chamfer_angle": self.spn_chamfer_angle.value(), "teardrop": self.chk_teardrop.isChecked()}

    def get_expressions(self):
        fields = {"diameter": self.spn_diameter, "depth": self.spn_depth,
                  "cb_diameter": self.spn_cb_diameter, "cb_depth": self.spn_cb_depth,
                  "cs_diameter": self.spn_cs_diameter, "cs_angle": self.spn_cs_angle,
                  "tip_angle": self.spn_tip_angle, "chamfer_depth": self.spn_chamfer_depth,
                  "chamfer_angle": self.spn_chamfer_angle}
        return {key: field.expression() for key, field in fields.items() if field.expression()}
