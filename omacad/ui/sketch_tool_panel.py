"""Tool panel for the sketch tools (Björn #76): what to do next, and a field with a slider for every number the tool
takes (the same values as the Tab fields in the view). A value set here is locked until it is cleared or the tool
changes, so several shapes of the same size can be drawn in a row; empty fields follow the mouse."""

from typing import Dict, Optional

from PySide6.QtCore import QSignalBlocker, Signal, Qt, QRect
from PySide6.QtWidgets import QCheckBox, QFormLayout, QGroupBox, QLabel, QPushButton, QHBoxLayout, QWidget, QToolButton, QLayout

from omacad.ui import dyn_input
from omacad.ui.expr_spin import ExprDoubleSpinBox
from omacad.ui.numeric_slider import add_numeric_sliders

TITLES = {
    "SPLINE": "Spline", "CONTROL_SPLINE": "Control Point Spline", "LINE": "Line", "RECT": "Rectangle", "ROUNDED_RECT": "Rounded Rectangle", "CENTER_RECT": "Center Rectangle",
    "CENTER_ROUNDED_RECT": "Center Rounded Rectangle", "CIRCLE": "Circle", "SMART_CIRCLE": "Smart Circle",
    "POLYGON": "Polygon", "ARC": "3-Point Arc", "CENTER_ARC": "Center Point Arc", "POINT": "Point", "SLOT": "Slot", "ELLIPSE": "Ellipse", "TEXT": "Text", "OFFSET": "Offset", "MIRROR": "Mirror",
    "FILLET": "Fillet", "TRIM": "Trim", "CHAMFER": "Chamfer", "EXTEND": "Extend", "BREAK": "Break", "MOVE": "Move", "DIMENSION": "Dimension",
}
HINTS = {
    "SPLINE": "Click points; Enter finishes, Esc cancels.",
    "CONTROL_SPLINE": "Click control points; Enter finishes, Esc cancels.",
    "LINE": "Click the start, then the end. Lines chain on; right-click or Esc ends the chain.",
    "RECT": "Click one corner, then the opposite corner.",
    "ROUNDED_RECT": "Click one corner, then the opposite corner.",
    "CENTER_RECT": "Click the centre, then a corner.",
    "CENTER_ROUNDED_RECT": "Click the centre, then a corner.",
    "CIRCLE": "Click the centre, then a point on the circle.",
    "SMART_CIRCLE": "Type the diameter, Enter, then the distances to the nearest vertical and horizontal lines.",
    "POLYGON": "Click the centre, then a corner.",
    "ARC": "Click the start, then the end, then a point on the arc. It sticks where it meets a line smoothly.",
    "POINT": "Click where a point goes; on an end, centre or line it stays there.",
    "CENTER_ARC": "Click the centre, then the start, then move round to the end and click (it can pass 180°).",
    "SLOT": "Click the first centre, then the second, then how wide.",
    "ELLIPSE": "Click the centre, then the end of the long axis (it sets the tilt), then how wide.",
    "TEXT": "Click where the text goes (two clicks for Text In Box).",
    "TRIM": "Click the piece of a line, circle or arc to remove.",
    "CHAMFER": "Click a corner where two lines meet, then type the distance along each line.",
    "EXTEND": "Click near the end of a line: it grows to the next curve it points at.",
    "BREAK": "Click a line where it should be cut in two (snaps to a crossing nearby).",
    "DIMENSION": "Click a line, circle, two points or two lines, then where the dimension goes.",
    "MOVE": "Click the elements, Enter, then the base point and where it goes. Or type X / Y here.",
}
UNITS = {"Angle": "°", "Start angle": "°", "Sweep angle": "°", "Sides": ""}
RANGES = {"Start angle": (-360.0, 360.0), "Sweep angle": (-dyn_input.CENTER_ARC_MAX_SWEEP, dyn_input.CENTER_ARC_MAX_SWEEP), "Angle": (-360.0, 360.0), "Sides": (3.0, 200.0), "X": (-100000.0, 100000.0), "Y": (-100000.0, 100000.0)}
DEFAULTS_NOT_LOCKS = ("Sides", "Radius")     # these set the palette's default instead of locking one shape


class SketchToolPanel(QGroupBox):
    """Fields follow the live values while drawing; editing one locks it (emits `locked`)."""

    locked = Signal(str, float)      # field name, value
    field_unlocked = Signal(str)
    unlocked = Signal()              # Clear: every field follows the mouse again
    default_changed = Signal(str, float)

    def __init__(self, parent=None):
        super().__init__("Tool", parent)
        self.form = QFormLayout(self)
        self.form.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.form.addRow(self.hint)
        self.lock_buttons = {}
        self.spins: Dict[str, ExprDoubleSpinBox] = {}
        self.locks: Dict[str, float] = {}
        self.tool: Optional[str] = None
        self.chk_copy: Optional[QCheckBox] = None

    def show_tool(self, tool: str, axis_names=("X", "Y")) -> None:
        """Rebuild for `tool`; hidden for tools with their own panel or nothing to show."""
        self.tool = tool
        self.locks = {}
        self.spins = {}
        self.lock_buttons = {}
        self.chk_copy = None
        while self.form.rowCount() > 1:     # row 0 is the hint
            self.form.removeRow(1)
        if tool not in TITLES:
            self.hide()
            return
        self.setTitle(TITLES[tool])
        u_lbl, v_lbl = axis_names
        hint = HINTS.get(tool, "")
        if tool == "MOVE":
            hint = f"Click the elements, Enter, then the base point and where it goes. Or type {u_lbl} / {v_lbl} here."
        self.set_hint(hint)
        label_map = {"X": u_lbl, "Y": v_lbl} if tool == "MOVE" else {}
        for name in dyn_input.FIELDS.get(tool, []):
            lbl = label_map.get(name, name)
            spin = ExprDoubleSpinBox()
            lo, hi = RANGES.get(name, (0.0, 100000.0))
            spin.setRange(lo, hi)
            spin.setDecimals(0 if name == "Sides" else 2)
            spin.setSingleStep(1.0 if name in ("Sides", "Angle") else 0.5)
            spin.setSuffix(UNITS.get(name, " mm"))
            spin.setToolTip(f"{lbl}: type or drag to fix a drawing value. Click its lock to follow the mouse." if not self._is_default_field(name)
                            else f"{lbl} for the next shapes.")
            spin.valueChanged.connect(lambda v, n=name: self._edited(n, v))
            spin.setAccessibleName(lbl)
            label = QWidget()
            row = QHBoxLayout(label)
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(QLabel(lbl))
            if not self._is_default_field(name):
                button = QToolButton()
                button.setText("○")
                button.setAccessibleName(f"Fixed drawing value: {lbl}")
                button.setToolTip("Fix this drawing value for repeated shapes. Dimensions and relations on the resulting geometry are edited separately.")
                button.clicked.connect(lambda _=False, n=name: self.toggle_lock(n))
                self.lock_buttons[name] = button
                row.addWidget(button)
            self.form.addRow(label, spin)
            spin.show()  # newly added fields must not look intentionally hidden to NumericSlider
            self.spins[name] = spin
        if tool == "MOVE":
            self.chk_copy = QCheckBox("Copy (keep the originals)")
            self.chk_copy.setToolTip("Move a copy of the picked elements and leave the originals where they are.")
            self.form.addRow(self.chk_copy)
        if any(not self._is_default_field(n) for n in self.spins):
            clear = QPushButton("Follow the mouse")
            clear.setToolTip("Clear the typed values: every field follows the mouse again.")
            clear.setAutoDefault(False)
            clear.clicked.connect(self.clear_locks)
            self.form.addRow(clear)
        add_numeric_sliders(self)
        self.set_stage()
        self.show()

    def set_stage(self, second=None):
        if self.tool not in ("ELLIPSE", "SLOT", "CENTER_ARC"):
            return
        names = dyn_input.FIELDS[self.tool]
        active = names[:2] if second is None else names[2:]
        for index, name in enumerate(names, 1):
            self.form.setRowVisible(index, name in active)

    def _is_default_field(self, name: str) -> bool:
        return name == "Sides" or (name == "Radius" and self.tool in ("ROUNDED_RECT", "CENTER_ROUNDED_RECT"))

    def _edited(self, name: str, value: float) -> None:
        if self._is_default_field(name):
            self.default_changed.emit(name, value)
            return
        self.locks[name] = value
        self._mark(name, True)
        self.locked.emit(name, value)

    def _mark(self, name: str, on: bool) -> None:
        spin = self.spins.get(name)
        if spin is not None:
            font = spin.font()
            button = self.lock_buttons.get(name)
            if button is not None:
                button.setText("🔒" if on else "○")
                button.setToolTip("Fixed drawing value — click to follow the mouse. Kept until the tool changes; geometry dimensions are edited separately."
                                  if on else "Follow mouse — click to fix this drawing value.")
            font.setBold(on)
            spin.setFont(font)

    def toggle_lock(self, name):
        if name in self.locks:
            del self.locks[name]
            self._mark(name, False)
            self.field_unlocked.emit(name)
        else:
            self._edited(name, self.spins[name].value())

    def clear_locks(self, names=None) -> None:
        # QPushButton.clicked supplies a bool; an explicit list clears only this drawing step.
        names = list(self.locks) if names is None or isinstance(names, bool) else names
        for name in names:
            self._mark(name, False)
            self.locks.pop(name, None)
        self.unlocked.emit()

    def set_hint(self, text: str) -> None:
        if self.hint.text() != text:
            self.hint.setText(text)
            self._fit_hint()

    def _fit_hint(self):
        width = max(80, self.contentsRect().width() - self.form.contentsMargins().left() - self.form.contentsMargins().right())
        height = self.hint.fontMetrics().boundingRect(QRect(0, 0, width, 10000), Qt.TextFlag.TextWordWrap, self.hint.text()).height()
        self.hint.setMinimumHeight(height + 4)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_hint()

    def set_values(self, values: Dict[str, float]) -> None:
        """Show live (or default) values in the fields that are not locked, without emitting anything."""
        for name, v in values.items():
            spin = self.spins.get(name)
            if spin is not None and name not in self.locks and not spin.hasFocus():
                with QSignalBlocker(spin):
                    spin.setValue(v)
                parent = spin.parentWidget()
                if hasattr(parent, "sync"):
                    parent.sync()

    def lock_from_typing(self, name: str, value: float) -> None:
        """A value typed in the view's Tab field: show it here as locked too."""
        spin = self.spins.get(name)
        if spin is None or self._is_default_field(name):
            return
        self.locks[name] = value
        with QSignalBlocker(spin):
            spin.setValue(value)
        self._mark(name, True)
