"""The guide's step with the trays of a game: a list of them, and one tray at a time to fill."""
from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSpinBox, QVBoxLayout,
                               QWidget)

from omacad.model.game_insert import fill
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner.guide import AllKindsPage, text_label

NEW = ""                    # the open tray before anything lies in it: there is no such tray in the plan yet


class TraysPage(AllKindsPage):
    title = "The trays"
    intro = "Make one tray at a time: press New tray, say what should lie in it, and press Done."
    turned = Signal()                   # a tray was opened or closed

    def __init__(self, planner):
        super().__init__(planner)
        self.open_id = None             # the tray that is open; None: the list is shown
        self.editor = QWidget()
        self.editor.setLayout(self.lay)                         # all of the page for one tray, with a list before it
        self.lbl_intro.setText("Everything you add here lies in this tray.")
        self.name_row = QWidget()
        form = QFormLayout(self.name_row)
        form.setContentsMargins(0, 0, 0, 0)
        self.txt_tray = QLineEdit()
        self.txt_tray.textEdited.connect(lambda _t: self._store())
        form.addRow("Name of the tray:", self.txt_tray)
        self.lay.insertWidget(1, self.name_row)
        self.fill_box = QWidget()                               # for a tray that only fills the room that is left
        form = QFormLayout(self.fill_box)
        form.setContentsMargins(0, 0, 0, 0)
        self.txt_extra, self.spn_parts, self.chk_extra_lid = QLineEdit(), QSpinBox(), QCheckBox("Lid")
        self.txt_extra.textEdited.connect(lambda _t: self._store())
        self.spn_parts.setToolTip("Side by side along the tray, as many as there is room for")
        self.spn_parts.valueChanged.connect(lambda _v: self._store())
        self.chk_extra_lid.toggled.connect(lambda _on: self._store())
        form.addRow("Name:", self.txt_extra)
        form.addRow("Compartments:", self.spn_parts)
        form.addRow("", self.chk_extra_lid)
        self.lay.insertWidget(2, self.fill_box)
        self.btn_next_tray = self._button("＋ One more tray", "This tray is done: start on the next one", lambda: self.open(NEW))
        self.lay.addWidget(self.btn_next_tray)
        self.lay.addStretch(0)
        self.extra(lambda: False, self.tray_box, when=lambda: self.entry is not None and len(self.trays()) > 1)

        self.overview = QWidget()
        lay = QVBoxLayout(self.overview)
        lay.setContentsMargins(4, 4, 8, 4)
        lay.addWidget(text_label(self.title, 4))
        lay.addWidget(text_label(self.intro))
        self.btn_new = self._button("＋ New tray", "One more tray, to fill with cards, tokens or figures", lambda: self.open(NEW))
        self.btn_new.setMinimumHeight(44)
        lay.addWidget(self.btn_new)
        self.lst_trays = QListWidget()
        self.lst_trays.setIconSize(QSize(14, 30))
        self.lst_trays.setWordWrap(True)
        self.lst_trays.setAccessibleName("Trays")
        self.lst_trays.currentRowChanged.connect(self._tray_chosen)
        self.lst_trays.itemDoubleClicked.connect(lambda _item: self.edit())
        lay.addWidget(self.lst_trays, 1)
        self.btn_fill = self._button("", "Empty trays, as few and as large as they can be, for what is not measured or comes later. They follow "
                                     "along when the other trays change", self.fill_room)
        lay.addWidget(self.btn_fill)
        row = QHBoxLayout()
        self.btn_edit = self._button("Change…", "What lies in the tray, and its settings. Or double-click it", self.edit)
        self.btn_drop = self._button("Remove", "Takes away the tray and what lies in it (Ctrl+Z brings it back)", self.drop)
        for b in (self.btn_edit, self.btn_drop):
            row.addWidget(b)
        lay.addLayout(row)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        for w in (self.overview, self.editor):
            outer.addWidget(w)

    def _button(self, text, tip, slot) -> QPushButton:
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: slot())
        return b

    # ---- the list ---------------------------------------------------------------------------------------------------
    def trays(self) -> list:
        return [t for t in self.plan["trays"] if not t["spacer"] and t["cells"]]

    def tray(self):
        """The open tray, or None."""
        return next((t for t in self.trays() if t["id"] == self.open_id), None)

    def chosen(self):
        """The tray marked in the list, or None."""
        found, row = self.trays(), self.lst_trays.currentRow()
        return found[row] if 0 <= row < len(found) else None

    def _told(self, tray) -> str:
        if "fill" in tray:
            parts = len(tray["cells"])
            return f"{tray['name']}\nempty, fills the room" + (f", {parts} compartments" if parts > 1 else "") + (", lid" if tray["lid"] else "")
        holds = ", ".join(f"{c['count']} × {c['name']}" if "count" in c else c["name"] for c in P.contents(tray))
        more = [f"one for each of the {self.plan['players']} players"] * bool(tray["per_player"]) + ["lid"] * bool(tray["lid"])
        return f"{tray['name']}\n{holds}" + (f"  ({', '.join(more)})" if more else "")

    def _fill_list(self):
        found, row = self.trays(), self.lst_trays.currentRow()
        self.lst_trays.blockSignals(True)
        self.lst_trays.clear()
        for t in found:
            pix = QPixmap(14, 30)
            pix.fill(QColor.fromRgbF(*t["color"]))
            self.lst_trays.addItem(QListWidgetItem(QIcon(pix), self._told(t)))
        self.lst_trays.setCurrentRow(max(0, min(row, len(found) - 1)) if found else -1)
        self.lst_trays.blockSignals(False)
        for w in (self.lst_trays, self.btn_edit, self.btn_drop, self.btn_fill):
            w.setVisible(bool(found))
        self.btn_fill.setText("Do not fill the rest" if fill.is_on(self.plan) else "Fill the rest with trays")
        self._enable()

    def _enable(self):
        self.btn_drop.setEnabled(bool(self.chosen()) and "fill" not in self.chosen())      # it would be made again

    def fill_room(self):
        """Fills what is left of the box with empty trays, or takes those away."""
        if fill.is_on(self.plan):
            self.plan["fill"] = None
            self.planner.set_auto(True)                         # frames where they were
        else:
            self.plan["fill"] = []
            if not self.planner.auto:                           # around the trays that were moved by hand
                fill.fill(self.plan)
        self.planner.refresh()
        self.load()

    def _tray_chosen(self, _row):
        self._enable()
        if self.chosen():
            self.entry_chosen.emit(self.chosen()["id"])

    def point_at(self, tray_id: str):
        """A tray was clicked in the box."""
        row = next((i for i, t in enumerate(self.trays()) if t["id"] == tray_id), -1)
        if row >= 0 and self.open_id is None:
            self.lst_trays.blockSignals(True)
            self.lst_trays.setCurrentRow(row)
            self.lst_trays.blockSignals(False)
            self._enable()

    # ---- one tray ---------------------------------------------------------------------------------------------------
    def open(self, tray_id):
        """Opens a tray, a NEW one, or with None the list."""
        was = self.tray()
        if tray_id is None and was:                             # it stays the chosen one
            self.lst_trays.setCurrentRow(next(i for i, t in enumerate(self.trays()) if t is was))
        self.open_id = tray_id
        self.lst.setCurrentRow(-1)
        self.turned.emit()

    def edit(self):
        if self.chosen():
            self.open(self.chosen()["id"])

    def drop(self):
        tray = self.chosen()
        if tray:
            self.plan["trays"] = [t for t in self.plan["trays"] if t is not tray]
            self.plan["places"] = [p for p in self.plan["places"] if p["tray"] != tray["id"]]
            self.load()
            self.changed.emit()

    def leave(self) -> bool:
        if self.open_id is None:
            return False
        self.open(None)
        return True

    def next_text(self) -> str:
        return super().next_text() if self.open_id is None else "✓ Done"

    def fill(self):
        if self.open_id and self.tray() is None:                # undone, or another game
            self.open_id = None
        editing = self.open_id is not None
        self.overview.setVisible(not editing)
        self.editor.setVisible(editing)
        self._fill_list()
        super().fill()
        self.btn_next_tray.setVisible(self.tray() is not None)

    def entries(self) -> list:
        tray = self.tray()
        return [(tray, c) for c in P.contents(tray)] if tray and "fill" not in tray else []

    def _show_entry(self):
        super()._show_entry()
        tray = self.tray()
        self.lbl_title.setText("Change the tray" if tray else "New tray")
        for w in (self.picture, self.lbl_air_added):            # nothing to measure yet
            w.setVisible(self.entry is not None)
        extra = tray is not None and "fill" in tray
        self.lbl_skip.setText("Or choose what to put in it, and it gets as small as that needs:" if extra else "Choose what to put in it:")
        self.fill_box.setVisible(extra)
        if extra:
            place = next(p for p in self.plan["places"] if p["tray"] == tray["id"])
            self.spn_parts.setRange(1, fill.most_parts(self.plan, place["w"]))
            self.spn_parts.setValue(len(tray["cells"]))
            self.txt_extra.setText(tray["name"])
            self.chk_extra_lid.setChecked(tray["lid"])
        self.name_row.setVisible(bool(tray) and not extra and len(tray["cells"]) > 1)      # else it has the name of what lies in it
        self.txt_tray.setText(tray["name"] if tray else "")
        self.chk_each.setText(f"One tray for each of the {self.plan['players']} players")

    def store(self):
        tray = self.tray()
        if tray and "fill" in tray:
            fill.choose(self.plan, tray, self.txt_extra.text(), self.chk_extra_lid.isChecked(), self.spn_parts.value())
            return
        if tray and len(tray["cells"]) > 1:
            tray["name"] = self.txt_tray.text().strip() or tray["cells"][0]["name"]
        super().store()

    def settle(self):
        """What is added goes into the open tray; into a new one when none is."""
        tray, new = self.tray(), self.plan["trays"][-1]
        if tray is None:
            self.open_id = new["id"]
            return
        if "fill" in tray:                                      # it is a tray like the others now
            fill.use(self.plan, tray, new)
            self.plan["trays"].pop()
            return
        tray["cells"] += new["cells"]
        tray["lid"] = tray["lid"] or new["lid"]
        self.plan["trays"].pop()

    def _take_out(self, tray, cell):
        super()._take_out(tray, cell)
        if tray["id"] == self.open_id and not tray["cells"]:
            self.open_id = NEW

    def follow(self, cell):
        self.open_id = next(t["id"] for t in self.trays() if any(c is cell for c in P.contents(t)))
