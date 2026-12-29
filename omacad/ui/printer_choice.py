"""The printer's size as a choice: the known printers, or a size of one's own. Kept in one place, `print_check["bed"]`."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QLineEdit, QVBoxLayout, QWidget

from omacad.model.build_plate import PRINTERS, printers_of
from omacad.ui.settings import get_settings
from omacad.ui.viewport.build_plate_mixin import chosen_printer


def store_bed(bed, printer=None) -> None:
    """The size, and which printer it is: several have the same size."""
    limits = dict(get_settings().get("print_check") or {})
    new = {**limits, "bed": [float(v) for v in bed], "printer": printer}
    if new != limits:
        get_settings().set("print_check", new)


class PrinterChoice(QWidget):
    """Says `changed` when another printer or size is chosen; nothing is saved here."""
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

    def printer(self):
        """The name of the chosen printer; None for a size of one's own."""
        return self._printer

    def set_bed(self, bed) -> None:
        self._bed = [float(v) for v in bed]
        self._printer = next(iter(printers_of(self._bed, chosen_printer())), None)
        self.cmb.setCurrentIndex(self.cmb.findText(self._printer) if self._printer else self.cmb.count() - 1)
        self._show_size()

    def _show_size(self):
        self.txt.setText(" × ".join(f"{v:g}" for v in self._bed))
        self.txt.setVisible(self.cmb.currentData() is None)

    def _chosen(self, _index):
        size = self.cmb.currentData()
        name = self.cmb.currentText() if size is not None else None
        if size is not None and name != self._printer:
            self._bed, self._printer = list(size), name
            self.changed.emit()
        self._show_size()

    def _typed(self):
        from omacad.ui.print_tools import parse_size
        size = parse_size(self.txt.text())
        if size and size != self._bed:
            self._bed, self._printer = size, None
            self.changed.emit()
        self._show_size()                       # what cannot be read goes back to what it was
