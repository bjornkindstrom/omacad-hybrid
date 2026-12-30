"""The menu of the buttons that print something small beside the trays: to a slicer or a file."""
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox

from omacad import applog, slicers
from omacad.hybrid_paths import DATA_DIR
from omacad.model.game_insert import fit_test, photo_square

TIP = ("Prints only a low ring with the token's hole, not the tray. Try the token in it: too tight, raise Play around; the wrong shape, "
       "correct the outline")


def _ring(cell) -> tuple:
    """(title of the messages, name of the file, what saves it)"""
    return "Test print", f"{cell['name']} fit test", lambda path, _slots: fit_test.save(cell, path)


SQUARE = "Photo square", "Photo square", lambda path, _slots: photo_square.save(path)


def _to_slicer(parent, what, name, command) -> bool:
    title, file, save = what
    path = DATA_DIR / "slicer" / slicers.file_name(file)
    try:
        slicers.open_file(command, save(path, name == "OrcaSlicer"))
    except OSError as error:
        applog.log("slicer", f"{name}: {error!r}")
        QMessageBox.warning(parent, title, f"{name} could not be opened:\n{error}")
        return False
    return True


def _to_file(parent, what) -> bool:
    title, file, save = what
    path, _ = QFileDialog.getSaveFileName(parent, title, slicers.file_name(file), "3MF (*.3mf)")
    if not path:
        return False
    try:
        save(path if path.lower().endswith(".3mf") else path + ".3mf", False)
    except OSError as error:
        QMessageBox.warning(parent, title, f"It could not be saved:\n{error}")
        return False
    return True


def to_slicer(parent, cell, name, command) -> bool:
    return _to_slicer(parent, _ring(cell), name, command)


def to_file(parent, cell) -> bool:
    return _to_file(parent, _ring(cell))


def menu_for(parent, what) -> QMenu:
    """`what`: (title of the messages, name of the file, what saves it: called with a path, and whether the slicer wants filament numbers
    instead of colours)."""
    out = QMenu(parent)
    for name, command in slicers.find_slicers().items():
        out.addAction(f"Open in {name}").triggered.connect(lambda _=False, n=name, c=command: _to_slicer(parent, what, n, c))
    out.addAction("Save as 3MF…").triggered.connect(lambda _=False: _to_file(parent, what))
    return out


def menu(parent, cell) -> QMenu:
    return menu_for(parent, _ring(cell))


def square_menu(parent) -> QMenu:
    return menu_for(parent, SQUARE)


def show_below(out: QMenu, button):
    out.exec(button.mapToGlobal(button.rect().bottomLeft()))


def offer(button, cell):
    show_below(menu(button.window(), cell), button)


def offer_square(button):
    show_below(square_menu(button.window()), button)
