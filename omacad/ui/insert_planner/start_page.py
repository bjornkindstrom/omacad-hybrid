"""The guide's first step: go on with an insert that is there already, or start a new one."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QWidget

from omacad.ui.insert_planner.guide import Page, Section, text_label
from omacad.ui.insert_planner.pictures import Picture

TOOLS = [
    ("tape", "Tape measure", "The inside of the game's box.", "A long ruler works too."),
    ("ruler", "Ruler with mm", "Cards, figures and piles.", "Cards of a common size are in a list: nothing to measure."),
    ("caliper", "Caliper (nice to have)", "Thickness and size of tokens.",
     "Without one: measure 10 tokens in a pile and divide by 10. You can type 21/10."),
    ("jug", "Measuring jug (dl or ml)", "Cubes and tokens that lie loose in a heap.", "Or a square box and the ruler."),
    ("box", "Small square box", "Instead of the jug: pour the heap in, measure length, width and depth.", "A food box will do."),
    ("book", "A book", "Press lightly on a pile of sleeved cards while you measure it.", "Your hand works too."),
]


class ToolsPage(Page):
    """What is good to have at hand."""
    intro = ("📐 <b>Type exactly what you measure, in mm.</b> Omacad adds the air that makes things easy to take out, so do not add any "
             "yourself. Fields can calculate: 21/10 is fine.")

    def __init__(self, planner):
        super().__init__(planner)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        for row, (key, name, use, instead) in enumerate(TOOLS):
            grid.addWidget(Picture(key, tool=True), row, 0)
            grid.addWidget(text_label(f"<b>{name}</b><br>{use}<br><i>{instead}</i>"), row, 1)
        self.lay.addLayout(grid)


class StartPage(Page):
    title = "What do you want to make?"
    start, go_on, remove = Signal(str), Signal(tuple), Signal(tuple)       # "game", "tray" or "example"; (kind, key) of planner.kept()

    def __init__(self, planner):
        super().__init__(planner)
        self.lbl_kept = QLabel("Go on with:")
        self.lst = QListWidget()
        self.lst.setMaximumHeight(190)
        self.lst.setAccessibleName("Go on with")
        self.lst.itemDoubleClicked.connect(lambda _item: self.leave())
        self.lst.currentRowChanged.connect(lambda _row: self._enable())
        self.lay.addWidget(self.lbl_kept)
        self.lay.addWidget(self.lst)
        self.buttons = QWidget()
        row = QHBoxLayout(self.buttons)
        row.setContentsMargins(0, 0, 0, 0)
        self.btn_go_on = self._button("Go on", "Opens it with all its settings, to change them (or double-click it)", self.leave)
        self.btn_remove = self._button("Remove…", "Only for those you have saved", lambda: self.remove.emit(self.chosen()[:2]))
        row.addWidget(self.btn_go_on, 1)
        row.addWidget(self.btn_remove)
        self.lay.addWidget(self.buttons)
        self.lay.addWidget(QLabel("Or start a new one:"))
        row = QHBoxLayout()
        self.btn_game = self._button("＋ A whole game", "Trays for everything in a game's box", lambda: self.start.emit("game"))
        self.btn_single = self._button("＋ Just one tray", "Quick: one tray for some cards, tokens or figures, and no box to measure",
                                       lambda: self.start.emit("tray"))
        for b in (self.btn_game, self.btn_single):
            b.setMinimumHeight(44)
            row.addWidget(b, 1)
        self.lay.addLayout(row)
        self.btn_example = self._button("Try an example: El Dorado", "The Quest for El Dorado with its contents filled in, to measure and correct",
                                        lambda: self.start.emit("example"))
        self.lay.addWidget(self.btn_example)
        self.lay.addWidget(text_label("What you were working on is kept when you start something new."))
        self.tools = Section(ToolsPage(planner), lambda: "What to measure with")
        self.lay.addWidget(self.tools)
        self.lay.addStretch(1)

    def _button(self, text, tip, slot) -> QPushButton:
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: slot())
        return b

    def chosen(self):
        """(kind, key, text) of the line that is marked, or None."""
        item = self.lst.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _enable(self):
        self.btn_remove.setEnabled(bool(self.chosen()) and self.chosen()[0] in ("saved game", "saved tray"))

    def leave(self) -> bool:
        if self.chosen():
            self.go_on.emit(self.chosen()[:2])
            return True
        self.start.emit("game")
        return True

    def fill(self):
        was = self.chosen()
        self.lst.clear()
        for one in self.planner.kept():
            item = QListWidgetItem(one[2])
            item.setData(Qt.ItemDataRole.UserRole, one)
            self.lst.addItem(item)
        now = self.planner.current()
        rows = [self.lst.item(i).data(Qt.ItemDataRole.UserRole)[:2] for i in range(self.lst.count())]
        self.lst.setCurrentRow(next((rows.index(w) for w in (was and was[:2], now) if w in rows), 0 if rows else -1))
        for w in (self.lbl_kept, self.lst, self.buttons):
            w.setVisible(bool(rows))
        self._enable()
        self.tools.load()
