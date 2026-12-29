"""The printer's size as a choice: the known printers, or a size of one's own. Kept in one place, `print_check["bed"]`."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QLineEdit, QVBoxLayout, QWidget

from omacad.model.build_plate import PRINTERS
from omacad.ui.settings import get_settings


def store_bed(bed) -> None:
    limits = dict(get_settings().get("print_check") or {})
    if list(limits.get("bed") or ()) != [float(v) for v in bed]:
        get_settings().set("print_check", {**limits, "bed": [float(v) for v in bed]})


class PrinterChoice(QWidget):
    """Says `changed` when another size is chosen; nothing is saved here."""
    changed = Signal()

    def __init__(self, bed, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.cmb = QComboBox()
        self.cmb.setAccessibleName("Printer")
        self.cmb.setToolTip("The size of the build plate, the same as in View > Printer")
        for name, size in PRINTERS.items():
            self.cmb.addItem(name, [float(v) for v in size])
        self.cmb.addItem("Other size", None)
        self.txt = QLineEdit()
        self.txt.setAccessibleName("Printer size")
        self.txt.setToolTip("Width × depth × height in mm, for example 256 × 256 × 256")
        lay.addWidget(self.cmb)
        lay.addWidget(self.txt)
        self.set_bed(bed)
        self.cmb.activated.connect(self._chosen)
        self.txt.editingFinished.connect(self._typed)

    def bed(self) -> list:
        return list(self._bed)

    def set_bed(self, bed) -> None:
        self._bed = [float(v) for v in bed]
        known = next((i for i in range(self.cmb.count()) if self.cmb.itemData(i) == self._bed), self.cmb.count() - 1)
        self.cmb.setCurrentIndex(known)
        self._show_size()

    def _show_size(self):
        self.txt.setText(" × ".join(f"{v:g}" for v in self._bed))
        self.txt.setVisible(self.cmb.currentData() is None)

    def _chosen(self, _index):
        size = self.cmb.currentData()
        if size is not None and list(size) != self._bed:
            self._bed = list(size)
            self.changed.emit()
        self._show_size()

    def _typed(self):
        from omacad.ui.print_tools import parse_size
        size = parse_size(self.txt.text())
        if size and size != self._bed:
            self._bed = size
            self.changed.emit()
        self._show_size()                       # what cannot be read goes back to what it was
