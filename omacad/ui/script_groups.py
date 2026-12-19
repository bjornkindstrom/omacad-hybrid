"""Edit setting buttons…: drag a script's settings between the buttons of its panel."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea, QToolButton,
                               QVBoxLayout, QWidget)

from omacad.scripting.groups import layout_for, save_layout, script_layout

COLUMNS = 4


class _Column(QFrame):
    """One button (name + its settings), or one of the fixed lists "Always visible" and "Hidden"."""

    def __init__(self, dialog, label: str, names, tip: str = "", fixed: bool = False):
        super().__init__()
        self.fixed = fixed
        self.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        head = QHBoxLayout()
        head.setSpacing(2)
        if fixed:
            self.title = QLabel(label)
            self.title.setStyleSheet("font-weight: 600;")
            head.addWidget(self.title, 1)
        else:
            self.title = QLineEdit(label)
            self.title.setPlaceholderText("Button name")
            self.title.setMinimumWidth(110)
            self.title.setCursorPosition(0)
            head.addWidget(self.title, 1)
            for text, hint, slot in (("◀", "Move this button earlier", lambda: dialog.move_group(self, -1)),
                                     ("▶", "Move this button later", lambda: dialog.move_group(self, 1)),
                                     ("✕", "Remove this button; its settings become always visible",
                                      lambda: dialog.remove_group(self))):
                b = QToolButton()
                b.setText(text)
                b.setToolTip(hint)
                b.setAutoRaise(True)
                b.setStyleSheet("padding: 0; margin: 0;")
                b.setFixedWidth(22)
                b.clicked.connect(slot)
                head.addWidget(b)
        lay.addLayout(head)
        self.list = QListWidget()
        self.list.setToolTip(tip)
        self.list.setMinimumSize(190, 170)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(lambda pos: dialog.item_menu(self, pos))
        lay.addWidget(self.list, 1)
        for n in names:
            self.add(dialog.params[n])

    def add(self, param) -> None:
        item = QListWidgetItem(param.title)
        item.setData(Qt.ItemDataRole.UserRole, param.name)
        item.setToolTip(param.help or param.title)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)     # a drop goes between settings, never over one
        self.list.addItem(item)

    def names(self) -> list:
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]

    def label(self) -> str:
        return self.title.text().strip()


class ScriptGroupsDialog(QDialog):
    def __init__(self, info, layout, parent=None):
        super().__init__(parent)
        self.info = info
        self.params = {p.name: p for p in info.params}
        self.setWindowTitle("Setting buttons — " + info.name)
        self.resize(980, 680)
        lay = QVBoxLayout(self)
        intro = QLabel("Each box is a button in the script's panel; pressing it shows its settings under it. Drag settings "
                       "between the boxes (Ctrl or Shift selects several), or right-click them to move them. Hidden "
                       "settings keep their values.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        lay.addWidget(self.area, 1)
        row = QHBoxLayout()
        self.btn_add = QPushButton("Add button")
        self.btn_add.clicked.connect(lambda: self.add_group())
        self.btn_reset = QPushButton("Reset to the script's own")
        self.btn_reset.setToolTip("Puts back the buttons the script suggests (nothing is kept until you press Save)")
        self.btn_reset.clicked.connect(lambda: self.show_layout(script_layout(info)))
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        self.btn_save = QPushButton("Save")
        self.btn_save.clicked.connect(self.accept)
        for b in (self.btn_add, self.btn_reset, btn_cancel, self.btn_save):
            b.setAutoDefault(False)                   # Enter in a name field only ends the typing
        row.addWidget(self.btn_add)
        row.addWidget(self.btn_reset)
        row.addStretch()
        row.addWidget(btn_cancel)
        row.addWidget(self.btn_save)
        lay.addLayout(row)
        self.show_layout(layout)

    def show_layout(self, layout) -> None:
        self.board = QWidget()
        self.grid = QGridLayout(self.board)
        self.top = _Column(self, "Always visible", layout["top"], "Shown above the buttons", fixed=True)
        self.groups = [_Column(self, g["label"], g["params"]) for g in layout["groups"]]
        self.hidden = _Column(self, "Hidden", layout["hidden"], "Not shown in the panel", fixed=True)
        self._arrange()
        self.area.setWidget(self.board)

    def columns(self) -> list:
        return [self.top, *self.groups, self.hidden]

    def _arrange(self) -> None:
        for i, col in enumerate(self.columns()):
            self.grid.addWidget(col, i // COLUMNS, i % COLUMNS)

    def add_group(self, label: str = ""):
        col = _Column(self, label or f"Group {len(self.groups) + 1}", [])
        self.groups.append(col)
        self._arrange()
        col.title.setFocus()
        col.title.selectAll()
        return col

    def remove_group(self, col) -> None:
        self.move_items(col, self.top, all_items=True)
        self.groups.remove(col)
        self.grid.removeWidget(col)
        col.hide()
        col.deleteLater()
        self._arrange()

    def move_group(self, col, step: int) -> None:
        i = self.groups.index(col)
        j = max(0, min(len(self.groups) - 1, i + step))
        self.groups.insert(j, self.groups.pop(i))
        self._arrange()

    def move_items(self, source, target, all_items: bool = False) -> None:
        rows = range(source.list.count()) if all_items else sorted(source.list.row(i) for i in source.list.selectedItems())
        names = source.names()
        moved = [names[r] for r in rows]
        for r in reversed(list(rows)):
            source.list.takeItem(r)
        for n in moved:
            target.add(self.params[n])

    def item_menu(self, col, pos) -> None:
        if not col.list.selectedItems():
            return
        menu = QMenu(self)
        actions = {menu.addAction(f"Move to {c.label() or 'unnamed button'}"): c for c in self.columns() if c is not col}
        menu.addSeparator()
        new = menu.addAction("Move to a new button")
        chosen = menu.exec(col.list.viewport().mapToGlobal(pos))
        if chosen is new:
            self.move_items(col, self.add_group())
        elif chosen in actions:
            self.move_items(col, actions[chosen])

    def layout_data(self) -> dict:
        return {"top": self.top.names(), "hidden": self.hidden.names(),
                "groups": [{"label": c.label(), "params": c.names()} for c in self.groups]}


def configure_groups(parent, path):
    """Opens the editor for the script; gives the saved layout, or None when it was cancelled."""
    from omacad.scripting.loader import read_info
    info = read_info(path)
    if info.error or not info.params:
        QMessageBox.information(parent, "Setting buttons", info.error or "This script has no settings.")
        return None
    dlg = ScriptGroupsDialog(info, layout_for(info), parent)
    try:
        return save_layout(info, dlg.layout_data()) if dlg.exec() else None
    finally:
        dlg.deleteLater()
