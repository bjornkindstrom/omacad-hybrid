"""Texts for the bottom of one compartment: one for all of it, and one for each pile when there are several."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QLineEdit, QWidget

from omacad.model.game_insert import marks
from omacad.model.game_insert import plan as P

ACROSS = 2
TIP = (f"Sunk into the floor. Long texts are set in several lines, down to {marks.LOW:g} mm high, or {marks.LOW_CAPITALS:g} mm "
       "in CAPITALS: the least a 0.4 mm nozzle prints so that it can be read. A - alone: no text")


class MarkFields(QWidget):
    edited = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(4)
        self.all = self._field("Text in the bottom", TIP)
        self.grid.addWidget(self.all, 0, 0, 1, ACROSS)
        self.each = []

    def _field(self, name, tip) -> QLineEdit:
        w = QLineEdit()
        w.setAccessibleName(name)
        w.setToolTip(tip)
        w.textEdited.connect(lambda _t: self.edited.emit())
        return w

    def show_cell(self, plan, tray, index: int):
        """A field is only written to when it says something else, so that one can go on typing."""
        cell = tray["cells"][index]
        many = marks.holes(plan, tray, index)
        while len(self.each) < many > 1:
            n = len(self.each)
            self.each.append(self._field(f"Text under pile {n + 1}", f"Under pile {n + 1}, counted from the back left as seen from above. "
                                         f"Empty: as in the field above. {TIP}"))
            self.grid.addWidget(self.each[n], 1 + n // ACROSS, n % ACROSS)
        own = cell.get("marks") or []
        usual = P.mark_of(plan, cell)
        self.all.setPlaceholderText(cell["name"] if plan.get("marks") else "no text")
        for n, w in enumerate(self.each):
            w.setVisible(n < many and many > 1)
            w.setPlaceholderText(f"{n + 1}: {usual}" if usual else f"Pile {n + 1}")
            self._write(w, own[n] if n < len(own) else "")
        self._write(self.all, cell.get("mark", ""))

    @staticmethod
    def _write(field, text):
        if field.text().strip() != text:
            field.setText(text)

    def store(self, cell):
        for key in ("mark", "marks"):
            cell.pop(key, None)
        if self.all.text().strip():
            cell["mark"] = self.all.text().strip()
        each = [w.text().strip() for w in self.each]
        while each and not each[-1]:
            each.pop()
        if each:
            cell["marks"] = each
