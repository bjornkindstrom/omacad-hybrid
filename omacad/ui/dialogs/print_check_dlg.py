"""Inspect > Print Check panel: the limits, what was found, and a click on a finding to see only that one."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton

from omacad.ui.dialogs.base import BaseFeatureDialog
from omacad.ui.expr_spin import ExprDoubleSpinBox

MARKS = {"solid": "⛔", "size": "⛔", "overlap": "🟥", "loose": "⚠️", "thin": "🟪", "overhang": "🟧"}


class PrintCheckDialog(BaseFeatureDialog):
    check_requested = Signal()
    slicer_requested = Signal()
    issues_chosen = Signal(list)        # what to mark in the view

    def __init__(self, values: dict, scope: str, parent=None):
        super().__init__("Print Check", parent)
        info = QLabel(f"Checks {scope} the way it stands in the model, each body on its own lowest point.")
        info.setWordWrap(True)
        self.main_layout.addWidget(info)
        form = QFormLayout()
        self.spn_angle = self._number(form, "Overhang limit:", values["angle"], 0.0, 89.0, "°",
                                      "Measured from an upright wall: 45° prints without support on most printers")
        self.spn_wall = self._number(form, "Thinnest wall:", values["wall"], 0.0, 20.0, " mm",
                                     "Two lines of a 0.4 mm nozzle are 0.8 mm. 0 = do not check")
        self.spn_x = self._number(form, "Printer X:", values["bed"][0], 1.0, 5000.0, " mm", "The printer's width")
        self.spn_y = self._number(form, "Printer Y:", values["bed"][1], 1.0, 5000.0, " mm", "The printer's depth")
        self.spn_z = self._number(form, "Printer Z:", values["bed"][2], 1.0, 5000.0, " mm", "The printer's height")
        self.main_layout.addLayout(form)
        self.lbl_result = QLabel()
        self.lbl_result.setWordWrap(True)
        self.main_layout.addWidget(self.lbl_result)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setMinimumHeight(150)
        self.list.currentRowChanged.connect(self._chosen)
        self.main_layout.addWidget(self.list)
        row = QHBoxLayout()
        self.btn_check = QPushButton("Check again")
        self.btn_check.clicked.connect(self.check_requested)
        self.btn_slicer = QPushButton("Open in Slicer")
        self.btn_slicer.clicked.connect(self.slicer_requested)
        self.btn_close = QPushButton("Close")
        self.btn_close.setObjectName("PrimaryButton")
        self.btn_close.clicked.connect(self.accept)
        for button in (self.btn_slicer, self.btn_check, self.btn_close):
            button.setAutoDefault(False)
        self.main_layout.addWidget(self.btn_slicer)     # a row of its own: three buttons in one row cut their texts
        row.addWidget(self.btn_check)
        row.addWidget(self.btn_close)
        self.main_layout.addLayout(row)
        self.issues = []

    @staticmethod
    def _number(form, label, value, low, high, suffix, tip) -> ExprDoubleSpinBox:
        spin = ExprDoubleSpinBox()
        spin.setProperty("has_tool_slider", True)       # limits, not sizes to try out: no slider under each
        spin.setRange(low, high)
        spin.setDecimals(2)
        spin.setSuffix(suffix)
        spin.setValue(value)
        spin.setToolTip(tip)
        form.addRow(label, spin)
        return spin

    def values(self) -> dict:
        return {"angle": self.spn_angle.value(), "wall": self.spn_wall.value(),
                "bed": [self.spn_x.value(), self.spn_y.value(), self.spn_z.value()]}

    def show_issues(self, issues) -> None:
        self.issues = list(issues)
        self.list.blockSignals(True)
        self.list.clear()
        if issues:
            self.list.addItem(QListWidgetItem("Show all"))
            for issue in issues:
                self.list.addItem(QListWidgetItem(f"{MARKS[issue.kind]} {issue.text}"))
            self.list.setCurrentRow(0)
        self.list.blockSignals(False)
        self.list.setVisible(bool(issues))
        self.lbl_result.setText(f"{len(issues)} to look at. Click one to see only that." if issues else
                                "✅ Nothing found: no steep overhangs, thin walls, loose pieces or bodies in each other.")
        self.issues_chosen.emit(self.issues)

    def _chosen(self, row: int) -> None:
        if row >= 0:
            self.issues_chosen.emit(self.issues if row == 0 else [self.issues[row - 1]])
