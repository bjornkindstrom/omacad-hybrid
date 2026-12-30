"""The guide's step where the trays are designed: what is chosen on the board, and what can be done with it."""
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QGridLayout, QGroupBox, QLineEdit, QPushButton

from omacad.model.game_insert import design
from omacad.model.game_insert import plan as P
from omacad.model.game_insert import tokens
from omacad.ui.insert_planner.guide import Page, text_label
from omacad.ui.insert_planner.mark_fields import MarkFields

REACH = (("Omacad chooses", "auto"), ("Front", "front"), ("Back", "back"), ("Left", "left"), ("Right", "right"), ("No opening", "none"))
TAG_SIDE = REACH[:-1]
RAISED = (("Omacad chooses", None), ("Just under the lid", True), ("Down on the floor", False))
TURN = (("Omacad chooses", None), ("As measured", False), ("Turned", True))
HOLE = (("Omacad chooses", None), ("Hole (saves plastic)", True), ("Whole floor", False))


class DesignPage(Page):
    title = "Design the trays"
    intro = ("All trays are below the box. Drag a compartment to a side of another one, or to its middle to change places; also "
             "between trays. Drag walls to share out the room. Nothing gets too small for its contents.")

    def __init__(self, planner):
        super().__init__(planner)
        self.lbl_told = text_label("")
        self.lay.addWidget(self.lbl_told)
        self.lbl_air = text_label("")
        self.lay.addWidget(self.lbl_air)
        self.box_tray, form = self._group("Tray")
        self.txt_name = self._text(form, "Name:")
        self.txt_label = self._text(form, "On the lid:", "Letters on the lid. Empty for none")
        self.txt_tag = self._text(form, "In the side:", "A strip with this text in a slot in the tray's side, easy to change. # becomes the "
                                  "player's number")
        self.cmb_tag = self._choice(form, "Which side:", TAG_SIDE)
        self.cmb_color = self._choice(form, "Colour:", [("", list(c)) for c in P.COLORS])
        self.cmb_color.setIconSize(QSize(60, 14))
        for i, c in enumerate(P.COLORS):
            pix = QPixmap(60, 14)
            pix.fill(QColor.fromRgbF(*c))
            self.cmb_color.setItemIcon(i, QIcon(pix))
        self.spn = [self.number(form, label, key, 0, limit, "The tray gets at least this large. Omacad may still make it larger "
                                "to fill the box") for label, key, limit in (
            ("Length at least:", "least_w", 600), ("Width at least:", "least_d", 600), ("Height at least:", "least_h", 400))]
        for spin in self.spn:
            spin.setSpecialValueText("as small as it can be")
            spin.setKeyboardTracking(False)
        grid = QGridLayout()
        self.chk_lid = self._check("Lid", "Needed when the box is stored on its side")
        self.chk_each = self._check("One for each player", "Counts are then for one player")
        self.chk_bag = self._check("No tray: a flat bag on top", "Small parts in a zip bag that lies spread out on the trays")
        grid.addWidget(self.chk_lid, 0, 0)
        grid.addWidget(self.chk_each, 0, 1)
        grid.addWidget(self.chk_bag, 1, 0, 1, 2)
        self.btn_reset = self._button("Omacad's own design", "Forget the changes to this tray", self._reset)
        grid.addWidget(self.btn_reset, 2, 0, 1, 2)
        form.addRow(grid)
        self.box_cell, form = self._group("Compartment")
        self.cmb_reach = self._choice(form, "Reach in from:", REACH)
        self.txt_cell_tag = self._text(form, "Label:", "A strip with this text in a slot in the side by this compartment, easy to change")
        self.cmb_cell_tag = self._choice(form, "Which side:", TAG_SIDE)
        self.marks = MarkFields()
        self.marks.edited.connect(self._store)
        form.addRow("In the bottom:", self.marks)
        self.cmb_raised = self._choice(form, "Pile lies:", RAISED)
        self.cmb_turn = self._choice(form, "Turned:", TURN)
        self.cmb_hole = self._choice(form, "Floor:", HOLE)
        grid = QGridLayout()
        self.btn_split = self._button("Split in two", "Shares the contents between two compartments", self._split)
        self.btn_empty = self._button("Add empty beside", "A spare compartment beside this one", self._empty)
        self.btn_alone = self._button("Tray of its own", "Moves it to a new tray", self._alone)
        self.btn_remove = self._button("Remove", "Only an empty compartment: contents are removed where they were measured", self._remove)
        for i, b in enumerate((self.btn_split, self.btn_empty, self.btn_alone, self.btn_remove)):
            grid.addWidget(b, i // 2, i % 2)
        form.addRow(grid)
        self.lay.addStretch(1)

    def is_changed(self) -> bool:
        """Trays that were changed here."""
        return any(t.get("least") or t.get("label") or t.get("tag") or t.get("bag") or t.get("layout") and t["layout"] != t.get("made")
                   or any(k in c for c in t["cells"] for k in ("reach", "raised", "turn", "hole", "tag")) for t in self.plan["trays"])

    # ---- fields -----------------------------------------------------------------------------------------------------
    def _group(self, title):
        box = QGroupBox(title)
        form = QFormLayout(box)
        self.lay.addWidget(box)
        return box, form

    def _text(self, form, label, tip=""):
        w = QLineEdit()
        w.setToolTip(tip)
        w.setAccessibleName(label)
        w.textEdited.connect(lambda _t: self._store())
        form.addRow(label, w)
        return w

    def _choice(self, form, label, values):
        w = QComboBox()
        for text, value in values:
            w.addItem(text, value)
        w.setAccessibleName(label)
        w.activated.connect(lambda _i: self._store())
        form.addRow(label, w)
        return w

    def _check(self, text, tip):
        w = QCheckBox(text)
        w.setToolTip(tip)
        w.toggled.connect(lambda _on: self._store())
        return w

    def _button(self, text, tip, slot):
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: self._do(slot))
        return b

    # ---- what is chosen ---------------------------------------------------------------------------------------------
    @property
    def board(self):
        return self.planner.board

    def chosen(self):
        """(tray, index of the compartment or -1)."""
        tray = self.board.tray()
        return tray, design.index_of(tray, self.board.cell_key) if tray and self.board.cell_key else -1

    def tell(self, text: str):
        self.lbl_told.setText(f"💡 {text}" if text else "")

    def fill(self):
        tray, index = self.chosen()
        self.lbl_air.setText(tokens.air_told(self.plan, self.planner.placed, tray) if tray else "")
        self.lbl_air.setVisible(bool(self.lbl_air.text()))
        cell = tray["cells"][index] if index >= 0 else None
        self.box_tray.setEnabled(tray is not None)
        self.box_cell.setEnabled(cell is not None)
        self.box_tray.setTitle(f"Tray: {tray['name']}" if tray else "Tray: click one on the board")
        self.box_cell.setTitle(f"Compartment: {P.title(cell)}" if cell else "Compartment: click one on the board")
        if tray:
            for field, text in ((self.txt_name, tray["name"]), (self.txt_label, tray.get("label", "")), (self.txt_tag, tray.get("tag", ""))):
                if field.text() != text:
                    field.setText(text)
            self.txt_label.setEnabled(tray["lid"])
            self.cmb_tag.setCurrentIndex(self.cmb_tag.findData(tray.get("tag_side", "auto")))
            self.chk_each.setEnabled(self.plan.get("own", True))
            self.cmb_color.setCurrentIndex(next((i for i, c in enumerate(P.COLORS) if list(c) == list(tray["color"])), -1))
            for spin, v in zip(self.spn, tray.get("least") or (0.0, 0.0, 0.0)):
                spin.setValue(v)
            self.chk_lid.setChecked(tray["lid"])
            self.chk_each.setChecked(tray["per_player"])
            self.chk_bag.setChecked(bool(tray.get("bag")))
            self.chk_bag.setEnabled(bool(tray.get("bag")) or all(c["kind"] != "cards" for c in tray["cells"]))
            self.btn_reset.setEnabled(bool(tray.get("layout") or tray.get("least")))
        if cell:
            pile = cell["kind"] in ("cards", "stack")
            if self.txt_cell_tag.text() != cell.get("tag", ""):
                self.txt_cell_tag.setText(cell.get("tag", ""))
            self.marks.show_cell(self.plan, tray, index)
            self.cmb_cell_tag.setCurrentIndex(self.cmb_cell_tag.findData(cell.get("tag_side", "auto")))
            for combo, key in ((self.cmb_reach, "reach"), (self.cmb_raised, "raised"), (self.cmb_turn, "turn"), (self.cmb_hole, "hole")):
                value = cell.get(key, "auto" if key == "reach" else None)
                combo.setCurrentIndex(next(i for i in range(combo.count()) if combo.itemData(i) == value))
            self.cmb_reach.setEnabled(cell["kind"] == "loose" or pile and not cell.get("standing") and cell.get("way") not in ("lean", "box"))
            self.cmb_raised.setEnabled(pile and not cell.get("over") and not cell.get("way"))
            self.cmb_hole.setEnabled(pile)
            self.cmb_turn.setEnabled(cell["kind"] != "loose")
            self.btn_split.setEnabled(cell.get("count", 2) > 1)
            self.btn_alone.setEnabled(len(tray["cells"]) > 1)
            self.btn_remove.setEnabled(cell["kind"] == "loose" and P.heap_volume(cell) <= 0)

    def store(self):
        tray, index = self.chosen()
        if tray is None:
            return
        old = tray["name"]
        tray["name"], tray["label"] = self.txt_name.text().strip() or old, self.txt_label.text().strip()
        if self._tag(tray, self.txt_tag, self.cmb_tag):
            self._own(tray, index)
        if self.cmb_color.currentIndex() >= 0:
            tray["color"] = list(self.cmb_color.currentData())
        least = [s.value() for s in self.spn]
        if least != list(tray.get("least") or (0.0, 0.0, 0.0)):
            tray["least"] = least
            for p in self.plan["places"]:
                if p["tray"] == tray["id"]:
                    p.update({k: v for k, v in zip("wdh", least) if v > 0})
        tray["lid"], tray["per_player"] = self.chk_lid.isChecked(), self.chk_each.isChecked()
        tray.pop("bag", None)
        if self.chk_bag.isChecked():
            tray["bag"] = True
        if index < 0:
            return
        cell, before = tray["cells"][index], {}
        for combo, key, usual in ((self.cmb_reach, "reach", "auto"), (self.cmb_raised, "raised", None), (self.cmb_turn, "turn", None),
                                  (self.cmb_hole, "hole", None)):
            before[key] = cell.pop(key, usual)
            if combo.currentData() != usual:
                cell[key] = combo.currentData()
        self.marks.store(cell)
        changed = self._tag(cell, self.txt_cell_tag, self.cmb_cell_tag)
        if changed or any(cell.get(k, "auto" if k == "reach" else None) != v for k, v in before.items()):
            self._own(tray, index)

    def _own(self, tray, index):
        """From now on a design of its own; the chosen compartment stays chosen."""
        design.start(tray)
        if index >= 0:
            self.board.cell_key = tray["cells"][index]["id"]

    @staticmethod
    def _tag(what, field, side) -> bool:
        """The label's text and side into a tray or a compartment. True when they changed."""
        new = {"tag": field.text().strip(), "tag_side": side.currentData() or "auto"}
        old = {"tag": what.get("tag", ""), "tag_side": what.get("tag_side", "auto")}
        for k, usual in (("tag", ""), ("tag_side", "auto")):
            what.pop(k, None)
            if new[k] != usual:
                what[k] = new[k]
        return new != old

    def _store(self):
        if not self.loading:
            self.store()
            self.changed.emit()

    # ---- buttons ----------------------------------------------------------------------------------------------------
    def _do(self, slot):
        tray, index = self.chosen()
        if tray is not None:
            slot(tray, self.board.cell_key)
            self.changed.emit()
            self.planner.refresh()

    def _side(self, tray, key) -> str:
        """Beside it along its longer side."""
        sheet = next((s for s in self.board.sheets if s.tray is tray), None)
        r = self.board.cells(sheet).get(key) if sheet else None
        return "back" if r is not None and r.height() > r.width() else "right"

    def _reset(self, tray, _key):
        design.reset(tray)

    def _split(self, tray, key):
        self.board.cell_key = design.split(self.plan, tray, key, self._side(tray, key)) or key

    def _empty(self, tray, key):
        self.board.cell_key = design.add_empty(self.plan, tray, key, self._side(tray, key))

    def _alone(self, tray, key):
        self.board.put(tray["id"], key, None, None, "right")

    def _remove(self, tray, key):
        design.remove(self.plan, tray, key)
        self.board.cell_key = ""
