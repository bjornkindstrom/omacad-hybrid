"""Auto Constrain: tick what to keep of the relations and dimensions that would fully define the open sketch."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout)

from omacad.model import sketch_autoconstrain


class AutoConstrainDialog(QDialog):
    def __init__(self, doc, sketch, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Auto Constrain")
        self.doc, self.sketch, self.view = doc, sketch, view
        self.items = []
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        kinds = QHBoxLayout()
        self.chk_relations = QCheckBox("Relations")
        self.chk_dimensions = QCheckBox("Dimensions")
        for box, tip in ((self.chk_relations, "Relations the drawing already meets, such as Horizontal, Equal or At origin"),
                         (self.chk_dimensions, "Dimensions with the size and place the elements have now")):
            box.setChecked(True)
            box.setToolTip(tip)
            box.toggled.connect(self.suggest)
            kinds.addWidget(box)
        layout.addLayout(kinds)
        self.lbl_result = QLabel()
        self.lbl_result.setWordWrap(True)
        layout.addWidget(self.lbl_result)
        self.list = QListWidget()
        self.list.setMouseTracking(True)
        self.list.setMinimumHeight(260)
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setToolTip("Point at a row to see its elements in the sketch; untick what you do not want")
        self.list.itemEntered.connect(self._light_up)
        self.list.currentItemChanged.connect(lambda item, _old: self._light_up(item))
        self.list.itemChanged.connect(lambda _item: self._count())
        layout.addWidget(self.list)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok: QPushButton = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Add")
        self.ok.setDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.finished.connect(lambda _r: self.view.highlight_sketch_entities())
        self.suggest()

    def suggest(self) -> None:
        self.items = sketch_autoconstrain.plan(self.sketch, self.chk_relations.isChecked(), self.chk_dimensions.isChecked())
        self.list.blockSignals(True)
        self.list.clear()
        for item in self.items:
            row = QListWidgetItem(item.label)
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(Qt.CheckState.Checked)
            self.list.addItem(row)
        self.list.blockSignals(False)
        self._count()

    def kept(self) -> list:
        return [s for i, s in enumerate(self.items) if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def _count(self) -> None:
        n = len(self.kept())
        self.ok.setEnabled(n > 0)
        if self.items:
            left = len(self.items) - n
            text = f"{n} to add" + (f", {left} left out: those elements stay free to move" if left else "")
        elif self.sketch.dof == 0:
            text = "The sketch is already fully defined."
        elif len(self.sketch.entities) > sketch_autoconstrain.MAX_ELEMENTS:
            text = f"The sketch has more than {sketch_autoconstrain.MAX_ELEMENTS} elements: too many to try out."
        else:
            text = "Nothing found that would hold the sketch without changing it."
        self.lbl_result.setText(text)

    def _light_up(self, item) -> None:
        row = self.list.row(item) if item is not None else -1
        refs = [r for r in self.items[row].refs if self.sketch.get_entity(r)] if 0 <= row < len(self.items) else []
        self.view.highlight_sketch_entities(refs)

    def leaveEvent(self, event) -> None:
        QTimer.singleShot(0, self, lambda: self._light_up(None))
        super().leaveEvent(event)

    def accept(self) -> None:
        if self.kept() and not self.doc.apply_suggestions(self.sketch.sketch_id, self.kept()):
            self.lbl_result.setText(self.doc.last_message)
            return
        super().accept()
