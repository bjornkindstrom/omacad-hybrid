"""Command search at the pointer (S, as in Fusion): type a few letters, Enter runs the command. With nothing typed it
lists what was used last and what takes the selection."""
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QFrame, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from omacad.ui import commands, theme
from omacad.ui.help_topics import search, topics

ROWS = 8
NOT_LISTED = ("command_search", "repeat_last")


class CommandSearch(QFrame):
    def __init__(self, main_window):
        super().__init__(main_window, Qt.WindowType.Popup)
        self.main = main_window
        self.setObjectName("CommandSearch")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(330)
        theme.style(self, """
            QFrame#CommandSearch { background-color: #1E2228; border: 1px solid #4B5563; border-radius: 6px; }
            QListWidget { background: transparent; border: none; color: #E0E3E7; }
            QListWidget::item { padding: 4px; border-radius: 4px; }
            QListWidget::item:selected { background-color: #E26D28; color: #FFFFFF; }
        """, """
            QFrame#CommandSearch { background-color: @surface; border: 1px solid @border; border-radius: 6px; }
            QListWidget { background: transparent; border: none; color: @text; }
            QListWidget::item { padding: 4px; border-radius: 4px; }
            QListWidget::item:selected { background-color: @selection; color: @text; }
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        self.edt = QLineEdit()
        self.edt.setPlaceholderText("Command …")
        self.edt.textChanged.connect(self._fill)
        self.edt.installEventFilter(self)
        lay.addWidget(self.edt)
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setIconSize(QSize(20, 20))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda item: self._run(item.data(Qt.ItemDataRole.UserRole)))
        lay.addWidget(self.list)
        self._topics = [t for t in topics() if t.cid and t.cid not in NOT_LISTED]

    def open_at_pointer(self) -> None:
        self.edt.clear()
        self._fill("")
        at, screen = QCursor.pos(), QGuiApplication.screenAt(QCursor.pos()) or self.main.screen()
        box = screen.availableGeometry()
        self.move(max(box.left(), min(at.x() - 20, box.right() - self.width())),
                  max(box.top(), min(at.y() - 20, box.bottom() - self.height())))
        self.show()
        self.edt.setFocus()

    def _usable(self) -> list:
        """The commands that can start now: a sketch tool only in a sketch, a solid tool only outside one."""
        mode = "sketch" if self.main.doc.active_sketch is not None else "model"
        return [t for t in self._topics if mode in commands.get(t.cid).modes]

    def _suggested(self) -> list:
        usable = {t.cid: t for t in self._usable()}
        fitting = commands.SELECTION_BAR.get(self.main.viewport.selection_context(), [])
        cids = dict.fromkeys([*self.main.ribbon.recent_commands, *fitting])
        first = [usable[c] for c in cids if c in usable]
        return first + [t for c, t in usable.items() if c not in cids]

    def _found(self, query: str) -> list:
        """Names that start with what was typed come first: the last used, then the shortest (Fillet before Fill Face
        Pattern). The others stay in the help search's order."""
        hits, recent = search(query, self._usable()), self.main.ribbon.recent_commands
        typed = query.strip().lower()
        named = [t for t in hits if t.title.lower().startswith(typed)]
        named.sort(key=lambda t: (recent.index(t.cid) if t.cid in recent else len(recent), len(t.title)))
        return named + [t for t in hits if t not in named]

    def _fill(self, query: str) -> None:
        hits = self._found(query) if query.strip() else self._suggested()
        self.list.clear()
        for t in hits[:ROWS]:
            c = commands.get(t.cid)
            item = QListWidgetItem(theme.command_icon(t.cid, c.icon, 20), f"{t.title}   {t.shortcut}".rstrip())
            item.setData(Qt.ItemDataRole.UserRole, t.cid)
            item.setToolTip(c.tip)
            self.list.addItem(item)
        if not hits:
            item = QListWidgetItem("Nothing found")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)
        self.list.setCurrentRow(0 if hits else -1)
        self.list.setFixedHeight(max(1, self.list.count()) * max(26, self.list.sizeHintForRow(0)) + 4)
        self.adjustSize()

    def eventFilter(self, obj, event):
        if obj is self.edt and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                step = 1 if event.key() == Qt.Key.Key_Down else -1
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                item = self.list.currentItem()
                if item is not None:
                    self._run(item.data(Qt.ItemDataRole.UserRole))
                return True
        return super().eventFilter(obj, event)

    def _run(self, cid) -> None:
        if cid:
            self.hide()
            self.main.ribbon._emit_command(cid)
