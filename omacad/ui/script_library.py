"""Virtual folders and local thumbnails for the Scripts window."""
from PySide6.QtCore import QIODevice, QSaveFile, Qt, Signal
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QInputDialog, QMessageBox, QStyle

from omacad.ui.settings import get_settings


def icon_path(path):
    return path.parent / ".icons" / (path.stem + ".png")


def capture_icon(viewport, path):
    from omacad.ui.media_export import cropped_to_model, model_image
    if not any(b.visible for b in viewport.doc.bodies.values()):
        raise ValueError("Show a model before taking a picture.")
    image = model_image(viewport)
    if image.isNull():
        raise ValueError("Could not capture the 3D view.")
    image = cropped_to_model(image)
    if max(image.width(), image.height()) > 512:
        image = image.scaled(512, 512, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    target = icon_path(path)
    target.parent.mkdir(exist_ok=True)
    out = QSaveFile(str(target))
    if not out.open(QIODevice.WriteOnly) or not image.save(out, "PNG") or not out.commit():
        raise OSError(out.errorString())


class ScriptFolders(QListWidget):
    moved = Signal(str, str)

    def __init__(self, scripts, root):
        super().__init__()
        self.scripts = scripts
        self.key = str(root.resolve())
        self.setMaximumWidth(185)
        self.setDragDropMode(self.DragDropMode.DropOnly)
        self.addItem("All scripts")
        for name in (get_settings().get("script_folders") or {}).get(self.key, []):
            self.add_folder(name)
        self.setCurrentRow(0)

    def add_folder(self, name):
        self.addItem(QListWidgetItem(self.style().standardIcon(QStyle.SP_DirIcon), name))

    def edit_folder(self, rename=False):
        old = self.currentItem().text() if rename else ""
        name, ok = QInputDialog.getText(self, "Rename folder" if rename else "New folder",
                                        "Folder name", text=old)
        name = name.strip()
        if not ok or not name or name == old:
            return
        if self.findItems(name, Qt.MatchFixedString):
            QMessageBox.warning(self, "Scripts", "That folder already exists.")
            return
        settings = get_settings()
        folders = dict(settings.get("script_folders") or {})
        changes = {}
        if rename:
            self.currentItem().setText(name)
            assignments = dict(settings.get("script_locations") or {})
            for info in self.scripts.infos:
                key = str(info.path.resolve())
                if assignments.get(key) == old:
                    assignments[key] = name
            changes["script_locations"] = assignments
        else:
            self.add_folder(name)
        folders[self.key] = [self.item(i).text() for i in range(1, self.count())]
        settings.update(dict(changes, script_folders=folders))

    def dropEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        info = self.scripts._info()
        if event.source() is self.scripts.list and item and info:
            self.moved.emit(str(info.path.resolve()), item.text() if self.row(item) else "")
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()
