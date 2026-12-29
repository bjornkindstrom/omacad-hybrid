"""The pages of the measuring guide. Each asks for one thing, shows how to measure it, and writes it into the plan."""
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from omacad.model.game_insert import plan as P
from omacad.ui.expr_spin import ExprDoubleSpinBox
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
UNITS = {"dl": 1.0, "ml": 100.0, "litres": 0.1}


def text_label(text: str, size: int = 0) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    if size:
        font = label.font()
        font.setPointSize(font.pointSize() + size)
        font.setBold(True)
        label.setFont(font)
    return label


class Page(QWidget):
    changed = Signal()
    title, intro, needs, picture_name = "", "", "", ""

    def __init__(self, planner):
        super().__init__()
        self.planner, self.loading, self._keys = planner, False, {}
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(4, 4, 8, 4)
        self.lay.addWidget(text_label(self.title, 4))
        self.lay.addWidget(text_label(self.intro))
        if self.needs:
            self.lbl_needs = text_label(f"📏 You need: {self.needs}")
            self.lay.addWidget(self.lbl_needs)
        self.picture = None
        if self.picture_name:
            self.picture = Picture(self.picture_name)
            self.lay.addWidget(self.picture, 1)

    @property
    def plan(self) -> dict:
        return self.planner.plan

    def number(self, form, label, key, lo, hi, tip="", decimals=1, suffix=" mm"):
        spin = ExprDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setDecimals(decimals)
        spin.setSuffix(suffix)
        return self._row(form, label, key, spin, tip)

    def whole(self, form, label, key, lo, hi, tip="", special=""):
        spin = QSpinBox()
        spin.setRange(lo, hi)
        if special:
            spin.setSpecialValueText(special)
        return self._row(form, label, key, spin, tip)

    def _row(self, form, label, key, spin, tip):
        spin.setToolTip(tip)
        spin.setAccessibleName(label)
        spin.valueChanged.connect(lambda _v: self._store())
        spin.installEventFilter(self)
        self._keys[spin] = key
        form.addRow(label, spin)
        return spin

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.FocusIn and watched in self._keys and self.picture is not None:
            self.show_picture(self._keys[watched])
        return super().eventFilter(watched, event)

    def first_size(self) -> str:
        """The size lit up in the picture until a field is chosen."""
        return {"box": "length", "boards": "top", "loose": "dl"}.get(self.picture_name, "w")

    def show_picture(self, active=""):
        if self.picture is not None:
            self.picture.show_picture(self.picture_name, active, self.values())

    def values(self) -> dict:
        return {}

    def _store(self):
        if not self.loading:
            self.store()
            self.show_picture(self.picture.active if self.picture else "")
            self.changed.emit()

    def store(self):
        """Fields into the plan."""

    def load(self):
        """The plan into the fields."""
        self.loading = True
        try:
            self.fill()
        finally:
            self.loading = False
        self.show_picture(self.first_size())

    def fill(self):
        pass


class ToolsPage(Page):
    title = "Get ready"
    intro = ("This guide asks for one thing at a time and shows how to measure it. The box to the right fills with trays as "
             "you go. All sizes are in mm, and fields can calculate: 21/10 is fine. Fetch these first:")
    new_game, example = Signal(), Signal()

    def __init__(self, planner):
        super().__init__(planner)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        for row, (key, name, use, instead) in enumerate(TOOLS):
            grid.addWidget(Picture(key, tool=True), row, 0)
            grid.addWidget(text_label(f"<b>{name}</b><br>{use}<br><i>{instead}</i>"), row, 1)
        self.lay.addLayout(grid)
        self.lay.addWidget(text_label("Also the game itself, and the sleeves you use."))
        row = QHBoxLayout()
        self.btn_new = QPushButton("New game")
        self.btn_new.setToolTip("Start with an empty box (Ctrl+Z brings the old one back)")
        self.btn_new.clicked.connect(lambda: self.new_game.emit())
        self.btn_example = QPushButton("Example: El Dorado")
        self.btn_example.setToolTip("The Quest for El Dorado with its contents filled in, to measure and correct")
        self.btn_example.clicked.connect(lambda: self.example.emit())
        for b in (self.btn_new, self.btn_example):
            b.setAutoDefault(False)
            row.addWidget(b)
        self.lay.addLayout(row)
        self.lay.addStretch(1)


class BoxPage(Page):
    title = "The box"
    intro = ("Measure inside the bottom half, down at the floor where it is narrowest. The height is from the floor to the "
             "edge; if the cover's own depth leaves room above that, add it.")
    needs, picture_name = "tape measure", "box"

    def __init__(self, planner):
        super().__init__(planner)
        form = QFormLayout()
        self.lay.addLayout(form)
        self.txt_name = QLineEdit()
        self.txt_name.textEdited.connect(lambda _t: self._store())
        form.addRow("Game:", self.txt_name)
        self.spn = [self.number(form, label, key, 20, 900, tip) for label, key, tip in (
            ("Length inside:", "length", "Inside, along the floor"), ("Width inside:", "width", "Inside, along the floor"),
            ("Height inside:", "height", "From the floor up to where the cover closes"))]
        self.lbl_note = text_label("")
        self.lay.addWidget(self.lbl_note)

    def values(self):
        return dict(zip(("length", "width", "height"), self.plan["box"]))

    def store(self):
        self.plan["box"] = [s.value() for s in self.spn]
        self.plan["name"] = self.txt_name.text().strip() or "Game insert"

    def fill(self):
        self.txt_name.setText(self.plan["name"])
        for spin, v in zip(self.spn, self.plan["box"]):
            spin.setValue(v)
        self.lbl_note.setText(f"⚠ {self.plan['note']}" if self.plan["note"] else "")
        self.lbl_note.setVisible(bool(self.plan["note"]))


class BoardsPage(Page):
    title = "What lies on top"
    intro = ("Pile the boards, mats and the rule book as they will lie in the box, and measure how high they are together. They "
             "lie on the trays and keep everything in place.")
    needs, picture_name = "ruler", "boards"

    def __init__(self, planner):
        super().__init__(planner)
        form = QFormLayout()
        self.lay.addLayout(form)
        self.spn_top = self.number(form, "Height of the pile:", "top", 0, 500)

    def values(self):
        return {"top": self.plan["top"]}

    def store(self):
        self.plan["top"] = self.spn_top.value()

    def fill(self):
        self.spn_top.setValue(self.plan["top"])


class PlayersPage(Page):
    title = "The players"
    intro = ("How many can play? What each player needs of their own (starting cards, figures) can lie in one tray per player: "
             "hand them out and start. You choose which contents that is on the next pages.")
    picture_name = "players"

    def __init__(self, planner):
        super().__init__(planner)
        form = QFormLayout()
        self.lay.addLayout(form)
        self.spn_players = self.whole(form, "Players:", "players", 1, 12)

    def values(self):
        return {"players": self.plan["players"]}

    def store(self):
        self.plan["players"] = self.spn_players.value()

    def fill(self):
        self.spn_players.setValue(self.plan["players"])


class ContentsPage(Page):
    """A list of contents of some kinds, with the form of the one that is chosen."""
    kinds = ()
    add_labels = {}
    entry_chosen = Signal(str)          # the id of the tray it lies in

    def __init__(self, planner):
        super().__init__(planner)
        self.lst = QListWidget()
        self.lst.setMaximumHeight(92)
        self.lst.currentRowChanged.connect(self._chosen)
        self.lay.insertWidget(self.lay.count() - 1, self.lst)
        row = QHBoxLayout()
        self.btn_add = {}
        for kind in self.kinds:
            b = QPushButton(self.add_labels[kind])
            b.clicked.connect(lambda _=False, k=kind: self.add(k))
            self.btn_add[kind] = b
            row.addWidget(b)
        self.btn_remove = QPushButton("Remove")
        self.btn_remove.clicked.connect(self.remove)
        row.addWidget(self.btn_remove)
        for i in range(row.count()):
            row.itemAt(i).widget().setAutoDefault(False)
        self.lay.insertLayout(self.lay.count() - 1, row)
        self.forms = QStackedWidget()
        self.fields = {}
        for kind in self.kinds:
            page = QWidget()
            form = QFormLayout(page)
            form.setContentsMargins(0, 0, 0, 0)
            name = QLineEdit()
            name.textEdited.connect(lambda _t: self._store())
            form.addRow("Name:", name)
            self.fields[kind] = {"name": name}
            getattr(self, f"build_{kind}")(form, self.fields[kind])
            self.forms.addWidget(page)
        self.lay.addWidget(self.forms)
        form = QFormLayout()
        self.cmb_tray = QComboBox()
        self.cmb_tray.setToolTip("Put it in a tray of its own, or beside something else in the same tray")
        self.cmb_tray.activated.connect(lambda _i: self.move_to_tray())
        form.addRow("Lies in:", self.cmb_tray)
        self.lay.addLayout(form)
        self.chk_each = QCheckBox("One tray for each player")
        self.chk_each.setToolTip("Counts are then for one player")
        self.chk_lid = QCheckBox("Lid")
        self.chk_lid.setToolTip("A tray right on top closes it too, but only a lid holds when the box stands on its side")
        for c in (self.chk_each, self.chk_lid):
            c.toggled.connect(lambda _on: self._store())
        row = QHBoxLayout()
        row.addWidget(self.chk_each)
        row.addWidget(self.chk_lid)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.entry = None               # (tray, cell) being shown

    # ---- the list ---------------------------------------------------------------------------------------------------
    def entries(self) -> list:
        return [(t, c) for t in self.plan["trays"] for c in t["cells"] if c["kind"] in self.kinds]

    def fill(self):
        row = self.lst.currentRow()
        self.lst.blockSignals(True)
        self.lst.clear()
        found = self.entries()
        for tray, cell in found:
            self.lst.addItem(QListWidgetItem(self._line(tray, cell)))
        self.lst.setCurrentRow(max(0, min(row, len(found) - 1)) if found else -1)
        self.lst.blockSignals(False)
        self._show_entry()

    def _line(self, tray, cell) -> str:
        many = f"{cell['count']} × " if "count" in cell else ""
        each = " for each player" if tray["per_player"] else ""
        return f"{many}{cell['name']}{each}"

    def _chosen(self, _row):
        was, self.loading = self.loading, True
        self._show_entry()
        self.loading = was
        self.show_picture(self.first_size())
        if self.entry:
            self.entry_chosen.emit(self.entry[0]["id"])

    def _show_entry(self):
        found, row = self.entries(), self.lst.currentRow()
        self.entry = found[row] if 0 <= row < len(found) else None
        for w in (self.forms, self.cmb_tray, self.chk_each, self.chk_lid, self.btn_remove):
            w.setEnabled(self.entry is not None)
        if self.entry is None:
            return
        tray, cell = self.entry
        self.picture_name = cell["kind"]
        self.forms.setCurrentIndex(self.kinds.index(cell["kind"]))
        fields = self.fields[cell["kind"]]
        fields["name"].setText(cell["name"])
        getattr(self, f"fill_{cell['kind']}")(cell, fields)
        self.chk_each.setChecked(tray["per_player"])
        self.chk_lid.setChecked(tray["lid"])
        self.cmb_tray.clear()
        alone = len(tray["cells"]) == 1
        self.cmb_tray.addItem("A tray of its own", tray["id"] if alone else None)
        for t in self.plan["trays"]:
            if not t["spacer"] and not (alone and t is tray):
                self.cmb_tray.addItem(f"With {', '.join(c['name'] for c in t['cells'] if c is not cell)}", t["id"])
        self.cmb_tray.setCurrentIndex(max(0, self.cmb_tray.findData(tray["id"])))

    def values(self):
        if not self.entry:
            return {}
        cell = self.entry[1]
        out = {k: v for k, v in cell.items() if isinstance(v, (int, float))}
        out.update({f"heap{i}": v for i, v in enumerate(cell.get("heap", ()))})
        return out

    def add(self, kind):
        cell = P.new_cell(kind)
        taken = {c["name"] for t in self.plan["trays"] for c in t["cells"]}
        base, n = cell["name"], 2
        while cell["name"] in taken:
            cell["name"], n = f"{base} {n}", n + 1
        P.new_tray(self.plan, cell["name"], [cell])
        self.load()
        self.lst.setCurrentRow(next(i for i, (_t, c) in enumerate(self.entries()) if c is cell))
        self.fields[kind]["name"].setFocus()
        self.fields[kind]["name"].selectAll()
        self.changed.emit()

    def remove(self):
        if self.entry:
            self._take_out(*self.entry)
            self.load()
            self.changed.emit()

    def _take_out(self, tray, cell):
        tray["cells"] = [c for c in tray["cells"] if c is not cell]
        if not tray["cells"]:
            self.plan["trays"] = [t for t in self.plan["trays"] if t is not tray]
            self.plan["places"] = [p for p in self.plan["places"] if p["tray"] != tray["id"]]

    def move_to_tray(self):
        if self.loading or not self.entry:
            return
        tray, cell = self.entry
        to = self.cmb_tray.currentData()
        if to == tray["id"]:
            return
        self._take_out(tray, cell)
        if to is None:
            P.new_tray(self.plan, cell["name"], [cell], per_player=tray["per_player"])
        else:
            other = next(t for t in self.plan["trays"] if t["id"] == to)
            other["cells"].append(cell)
            other["lid"] = other["lid"] or cell["kind"] != "cards"
        self.load()
        self.lst.setCurrentRow(next(i for i, (_t, c) in enumerate(self.entries()) if c is cell))
        self.changed.emit()

    def store(self):
        if not self.entry:
            return
        tray, cell = self.entry
        fields = self.fields[cell["kind"]]
        old, new = cell["name"], fields["name"].text().strip() or P.KINDS[cell["kind"]]
        if tray["name"] == old:
            tray["name"] = new
        cell["name"] = new
        getattr(self, f"store_{cell['kind']}")(cell, fields)
        tray["per_player"], tray["lid"] = self.chk_each.isChecked(), self.chk_lid.isChecked()
        item = self.lst.currentItem()
        if item is not None:
            item.setText(self._line(tray, cell))


def _spins(names):
    """fill/store for number fields that have the same name in the cell."""
    def fill(_self, cell, f):
        for n in names:
            f[n].setValue(cell[n])

    def store(_self, cell, f):
        for n in names:
            cell[n] = f[n].value()
    return fill, store


class CardsPage(ContentsPage):
    title = "The cards"
    intro = ("One line for each deck you want to pick up on its own. Decks lie flat with a notch for the fingers, so you can "
             "play straight from the tray.")
    needs, picture_name = "ruler, and a book to press with", "cards"
    kinds, add_labels = ("cards",), {"cards": "＋ Deck"}

    def build_cards(self, form, f):
        f["count"] = self.whole(form, "Number of cards:", "count", 1, 2000)
        f["size"] = QComboBox()
        for name, size in P.CARD_SIZES.items():
            f["size"].addItem(name, size)
        f["size"].addItem("Other size", None)
        f["size"].activated.connect(lambda _i: self._size_chosen())
        form.addRow("Card size:", f["size"])
        f["w"] = self.number(form, "Card width:", "w", 10, 250, "The card itself, without its sleeve")
        f["h"] = self.number(form, "Card height:", "h", 10, 250, "The card itself, without its sleeve")
        f["sleeve"] = QComboBox()
        f["sleeve"].addItems(list(P.SLEEVES))
        f["sleeve"].setToolTip("How thick your sleeves are. Measure a pile of 50 below to be sure")
        f["sleeve"].currentIndexChanged.connect(lambda _i: self._store())
        form.addRow("Sleeves:", f["sleeve"])
        f["pile50"] = self.number(form, "50 cards are:", "pile50", 0, 100, "Height of 50 cards in their sleeves, pressed "
                                  "lightly together. 0 = calculated from the kind of sleeve")
        f["pile50"].setSpecialValueText("from the sleeves")
        f["piles"] = self.whole(form, "Piles:", "piles", 0, 20, "How many piles side by side", "as few as fit")
        f["standing"] = QCheckBox("Stand on edge, to flip through")
        f["standing"].toggled.connect(lambda _on: self._store())
        form.addRow("", f["standing"])

    def _size_chosen(self):
        f = self.fields["cards"]
        size = f["size"].currentData()
        if size and not self.loading:
            f["w"].setValue(size[0])
            f["h"].setValue(size[1])

    def _match_size(self, cell, f):
        i = next((i for i, s in enumerate(P.CARD_SIZES.values()) if s == (cell["w"], cell["h"])), len(P.CARD_SIZES))
        f["size"].setCurrentIndex(i)

    def fill_cards(self, cell, f):
        for n in ("count", "w", "h", "pile50", "piles"):
            f[n].setValue(cell[n])
        f["sleeve"].setCurrentText(cell["sleeve"])
        f["standing"].setChecked(cell["standing"])
        self._match_size(cell, f)

    def store_cards(self, cell, f):
        for n in ("count", "w", "h", "pile50", "piles"):
            cell[n] = f[n].value()
        cell["sleeve"], cell["standing"] = f["sleeve"].currentText(), f["standing"].isChecked()
        self._match_size(cell, f)


class TokensPage(ContentsPage):
    title = "Tokens and cubes"
    intro = ("Flat tokens of one size: put them in piles. Cubes, coins and mixed bits: keep them as a loose heap in a tray with "
             "a rounded edge, easy to scoop from.")
    needs, picture_name = "caliper or ruler for piles; measuring jug or a square box for heaps", "stack"
    kinds, add_labels = ("stack", "loose"), {"stack": "＋ In piles", "loose": "＋ Loose heap"}

    def build_stack(self, form, f):
        f["count"] = self.whole(form, "Number:", "count", 1, 2000)
        f["w"] = self.number(form, "Width:", "w", 3, 200, "Across the widest place")
        f["h"] = self.number(form, "Length:", "h", 3, 200, "The other way; the same for round and square tokens")
        f["t"] = self.number(form, "Thickness of one:", "t", 0.2, 60, "Measure 10 in a pile and type for example 21/10", 2)
        f["piles"] = self.whole(form, "Piles:", "piles", 0, 40, "How many piles side by side", "as few as fit")

    fill_stack, store_stack = _spins(("count", "w", "h", "t", "piles"))

    def build_loose(self, form, f):
        f["dl"] = self.number(form, "In the jug:", "dl", 0, 5000, "Pour them in, shake level, read the mark", 2, "")
        f["unit"] = QComboBox()
        f["unit"].addItems(list(UNITS))
        f["unit"].setAccessibleName("Unit of the jug")
        f["unit"].activated.connect(lambda _i: self._unit_chosen())
        form.addRow("The jug shows:", f["unit"])
        for i, label in enumerate(("Or box length:", "Box width:", "Depth of heap:")):
            f[f"heap{i}"] = self.number(form, label, f"heap{i}", 0, 500, "Only without a jug: when all three are filled in, "
                                        "they are used instead")

    def _unit_chosen(self):
        if self.entry:
            was, self.loading = self.loading, True
            self.fill_loose(self.entry[1], self.fields["loose"])
            self.loading = was

    def fill_loose(self, cell, f):
        f["dl"].setValue(cell["dl"] * UNITS[f["unit"].currentText()])
        for i in range(3):
            f[f"heap{i}"].setValue(cell["heap"][i])

    def store_loose(self, cell, f):
        cell["dl"] = f["dl"].value() / UNITS[f["unit"].currentText()]
        cell["heap"] = [f[f"heap{i}"].value() for i in range(3)]


class PiecesPage(ContentsPage):
    title = "Figures and odd pieces"
    intro = "Figures, markers, bridges, dice: measure the largest of each kind at its widest, and count them."
    needs, picture_name = "ruler", "pieces"
    kinds, add_labels = ("pieces",), {"pieces": "＋ Pieces"}

    def build_pieces(self, form, f):
        f["count"] = self.whole(form, "Number:", "count", 1, 1000)
        f["w"] = self.number(form, "Width:", "w", 1, 300)
        f["h"] = self.number(form, "Depth:", "h", 1, 300)
        f["l"] = self.number(form, "Height:", "l", 1, 300)

    fill_pieces, store_pieces = _spins(("count", "w", "h", "l"))


class FinishPage(Page):
    title = "Ready to print"
    intro = ("Drag the trays in the plan if you want them elsewhere. Everything prints without supports, as it lies. Print one "
             "small tray with its lid first and try the fit.")
    chosen = Signal(int)
    put, export = Signal(str), Signal()

    def __init__(self, planner):
        super().__init__(planner)
        self.lbl_weight = text_label("")
        self.lay.addWidget(self.lbl_weight)
        self.lst_checks = QListWidget()
        self.lst_checks.setWordWrap(True)
        self.lst_checks.setToolTip("Click a line to see which tray it is about")
        self.lst_checks.currentItemChanged.connect(
            lambda item, _old: item and self.chosen.emit(item.data(Qt.ItemDataRole.UserRole)))
        self.lay.addWidget(self.lst_checks, 1)
        form = QFormLayout()
        self.lay.addLayout(form)
        self.spn = {key: self.number(form, label, key, lo, hi, tip, 2) for label, key, lo, hi, tip in (
            ("Walls:", "wall", 0.4, 3, "0.8 mm is two lines from a 0.4 nozzle"),
            ("Floor:", "floor", 0.2, 3, "0.6 mm is three layers of 0.2"),
            ("Between trays:", "gap", 0.1, 5, "Play from tray to tray"),
            ("To the box:", "side", 0, 10, "Play from the trays to the sides of the box"))}
        self.chk_light = QCheckBox("Holes in the floor under cards (saves filament)")
        self.chk_light.toggled.connect(lambda _on: self._store())
        self.lay.addWidget(self.chk_light)
        self.cmb_layout = QComboBox()
        self.cmb_layout.addItem("Standing in the box", "box")
        self.cmb_layout.addItem("Laid out on build plates", "plates")
        form = QFormLayout()
        form.addRow("In the model:", self.cmb_layout)
        self.lay.addLayout(form)
        row = QHBoxLayout()
        self.btn_put = QPushButton("Put in the model")
        self.btn_put.clicked.connect(lambda: self.put.emit(self.cmb_layout.currentData()))
        self.btn_export = QPushButton("Export build plates…")
        self.btn_export.setToolTip("One 3MF for each full plate, ready for the slicer")
        self.btn_export.clicked.connect(lambda: self.export.emit())
        for b in (self.btn_put, self.btn_export):
            b.setAutoDefault(False)
            row.addWidget(b)
        self.lay.addLayout(row)

    def store(self):
        for key, spin in self.spn.items():
            self.plan[key] = spin.value()
        self.plan["light"] = self.chk_light.isChecked()

    def fill(self):
        for key, spin in self.spn.items():
            spin.setValue(self.plan[key])
        self.chk_light.setChecked(self.plan["light"])

    def show_result(self, found, weight, parts, plates):
        self.lbl_weight.setText(f"<b>{parts} parts, about {weight:.0f} g of PLA</b> on {plates} build plate{'s' * (plates != 1)}."
                                if parts else "No trays yet.")
        self.lst_checks.blockSignals(True)
        self.lst_checks.clear()
        for c in found:
            item = QListWidgetItem(("⛔ " if c.level == "error" else "⚠ ") + c.text)
            item.setData(Qt.ItemDataRole.UserRole, c.places[0] if c.places else -1)
            self.lst_checks.addItem(item)
        if not found and parts:
            item = QListWidgetItem("✅ Everything fits and lies still.")
            item.setData(Qt.ItemDataRole.UserRole, -1)
            self.lst_checks.addItem(item)
        self.lst_checks.blockSignals(False)
        ok = bool(parts) and not any(c.level == "error" for c in found)
        self.btn_export.setEnabled(ok)
        self.btn_put.setEnabled(bool(parts))
