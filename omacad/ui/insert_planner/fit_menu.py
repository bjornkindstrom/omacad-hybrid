"""The menu of the Test print buttons: the ring for one kind of token to a slicer or a file."""
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox

from omacad import applog, slicers
from omacad.hybrid_paths import DATA_DIR
from omacad.model.game_insert import fit_test

TIP = ("Prints only a low ring with the token's hole, not the tray. Try the token in it: too tight, raise Play around; the wrong shape, "
       "correct the outline")


def to_slicer(parent, cell, name, command) -> bool:
    path = DATA_DIR / "slicer" / slicers.file_name(f"{cell['name']} fit test")
    try:
        slicers.open_file(command, fit_test.save(cell, path))
    except OSError as error:
        applog.log("slicer", f"{name}: {error!r}")
        QMessageBox.warning(parent, "Test print", f"{name} could not be opened:\n{error}")
        return False
    return True


def to_file(parent, cell) -> bool:
    path, _ = QFileDialog.getSaveFileName(parent, "Test print", slicers.file_name(f"{cell['name']} fit test"), "3MF (*.3mf)")
    if not path:
        return False
    try:
        fit_test.save(cell, path if path.lower().endswith(".3mf") else path + ".3mf")
    except OSError as error:
        QMessageBox.warning(parent, "Test print", f"The test print could not be saved:\n{error}")
        return False
    return True


def menu(parent, cell) -> QMenu:
    out = QMenu(parent)
    for name, command in slicers.find_slicers().items():
        out.addAction(f"Open in {name}").triggered.connect(lambda _=False, n=name, c=command: to_slicer(parent, cell, n, c))
    out.addAction("Save as 3MF…").triggered.connect(lambda _=False: to_file(parent, cell))
    return out


def offer(button, cell):
    menu(button.window(), cell).exec(button.mapToGlobal(button.rect().bottomLeft()))
