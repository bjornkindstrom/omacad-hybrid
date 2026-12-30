"""The pages of the measuring guide. Each asks for one thing, shows how to measure it, and writes it into the plan."""
import hashlib
import threading

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from omacad.hybrid_paths import DATA_DIR
from omacad.model.game_insert import boards, lookup, rescue, tokens
from omacad.model.game_insert import plan as P
from omacad.ui import theme
from omacad.ui.expr_spin import ExprDoubleSpinBox
from omacad.ui.insert_planner.mark_fields import MarkFields
from omacad.ui.insert_planner import fit_menu, token_pictures, true_size
from omacad.ui.insert_planner.pictures import Picture
from omacad.ui.printer_choice import PrinterChoice, store_bed
from omacad.ui.settings import get_settings

TOOLS = [
    ("tape", "Tape measure", "The inside of the game's box.", "A long ruler works too."),
    ("ruler", "Ruler with mm", "Cards, figures and piles.", "Cards of a common size are in a list: nothing to measure."),
    ("caliper", "Caliper (nice to have)", "Thickness and size of tokens.",
     "Without one: measure 10 tokens in a pile and divide by 10. You can type 21/10."),
    ("jug", "Measuring jug (dl or ml)", "Cubes and tokens that lie loose in a heap.", "Or a square box and the ruler."),
    ("box", "Small square box", "Instead of the jug: pour the heap in, measure length, width and depth.", "A food box will do."),
    ("book", "A book", "Press lightly on a pile of sleeved cards while you measure it.", "Your hand works too."),
]
PICTURES_DIR = DATA_DIR / "game_insert_pictures"
MOST_COLORS = 8             # players whose colour can be chosen; more than that get the next ones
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
    air = ""                            # what Omacad adds to the sizes that are typed here

    def __init__(self, planner):
        super().__init__()
        self.planner, self.loading, self._keys, self._extras = planner, False, {}, []
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(4, 4, 8, 4)
        self.lay.addWidget(text_label(self.title, 4))
        self.lay.addWidget(text_label(self.intro))
        if self.needs:
            self.lbl_needs = text_label(f"📏 You need: {self.needs}")
            self.lay.addWidget(self.lbl_needs)
        if self.air:
            self.lbl_air_added = text_label(f"📐 <b>Type the exact size.</b> {self.air}")
            self.lay.addWidget(self.lbl_air_added)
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

    # ---- advanced settings ------------------------------------------------------------------------------------------
    def extra(self, changed, *widgets, form=None, when=lambda: True):
        """Widgets (with their labels, in a `form`) that are shown with the advanced settings, and always when `changed()` says that
        they make a difference to the insert. `when`: they have something to do here at all."""
        self._extras.append((changed, widgets, form, when))

    def tune(self, hide=True):
        """Shows what belongs here now. While something is typed nothing is taken away (`hide`)."""
        for changed, widgets, form, when in self._extras:
            on = bool(when() and (self.planner.advanced or changed()))
            for w in widgets if on or hide else ():
                form.setRowVisible(w, on) if form is not None else w.setVisible(on)

    def is_changed(self) -> bool:
        """For a step that is itself advanced: something was changed in it."""
        return False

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
            self.tune(hide=False)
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
        self.tune()
        self.show_picture(self.first_size())

    def fill(self):
        pass

    def is_empty(self) -> bool:
        """Nothing here for this game: the step can be skipped."""
        return False


class ToolsPage(Page):
    title = "What do you want to make?"
    new_game, example, single = Signal(), Signal(), Signal(bool)
    open_saved, remove_saved = Signal(str), Signal(str)
    GAME = ("The guide goes through the game one thing at a time, and the box to the right fills with trays.",
            "Say what the tray should hold, and print it. No box to measure, nothing else to go through.")

    def __init__(self, planner):
        super().__init__(planner)
        self.choice, both = QWidget(), QButtonGroup(self)
        row = QHBoxLayout(self.choice)
        row.setContentsMargins(0, 0, 0, 0)
        self.btn_game, self.btn_single = QPushButton("A whole game"), QPushButton("Just one tray")
        self.btn_game.setToolTip("An insert with trays for everything in the box")
        self.btn_single.setToolTip("Quick: one tray for some cards, tokens or figures. The game you were measuring is kept")
        hot = "rgb({:.0f}, {:.0f}, {:.0f})".format(*theme.palette().highlight[:3])
        for b, one in ((self.btn_game, False), (self.btn_single, True)):
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setMinimumHeight(44)
            b.setStyleSheet(f"QPushButton:checked {{ border: 2px solid {hot}; font-weight: bold; }}")
            b.clicked.connect(lambda _=False, one=one: self.single.emit(one))
            both.addButton(b)
            row.addWidget(b, 1)
        self.lay.addWidget(self.choice)
        self.lbl_choice = text_label("")
        self.lay.addWidget(self.lbl_choice)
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
        self.saved = QWidget()                                  # single trays kept by name
        row = QHBoxLayout(self.saved)
        row.setContentsMargins(0, 0, 0, 0)
        self.cmb_saved = QComboBox()
        self.cmb_saved.setAccessibleName("Saved trays")
        self.btn_open, self.btn_remove = QPushButton("Open"), QPushButton("Remove…")
        self.btn_open.setToolTip("Go on from the saved tray. The saved one stays as it is until you save again")
        self.btn_open.clicked.connect(lambda: self.open_saved.emit(self.cmb_saved.currentText()))
        self.btn_remove.clicked.connect(lambda: self.remove_saved.emit(self.cmb_saved.currentText()))
        row.addWidget(QLabel("Saved trays:"))
        row.addWidget(self.cmb_saved, 1)
        for b in (self.btn_open, self.btn_remove):
            b.setAutoDefault(False)
            row.addWidget(b)
        self.lay.addWidget(self.saved)
        self.lay.addWidget(text_label("📐 <b>Type exactly what you measure, in mm.</b> Omacad adds the air that makes things easy to take out, so do "
                                      "not add any yourself. Fields can calculate: 21/10 is fine."))
        self.lay.addWidget(text_label("Good to have at hand, beside the game and its sleeves:"))
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        for row, (key, name, use, instead) in enumerate(TOOLS):
            both = Picture(key, tool=True), text_label(f"<b>{name}</b><br>{use}<br><i>{instead}</i>")
            for column, w in enumerate(both):
                grid.addWidget(w, row, column)
            if key == "tape":
                self.for_box = both
        self.lay.addLayout(grid)
        self.lay.addStretch(1)

    def fill(self):
        one = bool(self.plan.get("single"))
        self.btn_single.setChecked(one)
        self.btn_game.setChecked(not one)
        self.choice.setVisible(not self.planner.group_id)       # an insert in the model stays what it is
        self.lbl_choice.setText(self.GAME[one])
        names, was = self.planner.recipes.names() if one else [], self.cmb_saved.currentText()
        self.cmb_saved.clear()
        self.cmb_saved.addItems(names)
        self.cmb_saved.setCurrentIndex(max(0, names.index(was) if was in names else 0))
        self.saved.setVisible(bool(names) and not self.planner.group_id)
        for w in (*self.for_box, self.btn_example):
            w.setVisible(not one)
        self.btn_new.setText("Empty tray" if one else "New game")
        self.btn_new.setToolTip(f"Start with an empty {'tray' if one else 'box'} (Ctrl+Z brings the old one back)")


class BoxPage(Page):
    title = "The box"
    intro = ("Measure inside the bottom half, down at the floor where it is narrowest. The height is from the floor to the "
             "edge; if the cover's own depth leaves room above that, add it.")
    needs, picture_name = "tape measure", "box"
    air = "Omacad leaves 1 mm between the trays and each side of the box."
    answered, pictured = Signal(int, object, str), Signal(int, object, str)      # from the threads that ask

    def __init__(self, planner):
        super().__init__(planner)
        form = QFormLayout()
        self.lay.addLayout(form)
        self.txt_name = QLineEdit()
        self.txt_name.textEdited.connect(lambda _t: self._store())
        self.txt_name.setToolTip("Enter looks the game up on the internet: Wikidata, and BoardGameGeek when you have a key. Only the "
                                 "name is sent")
        self.txt_name.installEventFilter(self)
        self.txt_name.editingFinished.connect(self._name_done)
        form.addRow("Game:", self.txt_name)
        self.cmb_found = QComboBox()
        self.cmb_found.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_found.setMinimumContentsLength(18)
        self.btn_use = self._small("Use it", "Fills in the players, the box and the picture as far as they are known", self.use_found)
        self.btn_find = self._small("Look it up", "Finds the players, the box and a picture on the internet", self.look_up)
        self.btn_picture = self._small("Picture…", "Choose a picture of the game from your computer", self.choose_picture)
        self.btn_key = self._small("BoardGameGeek key…", "Box sizes and pictures are there. The key is free: "
                                   "boardgamegeek.com/applications", lambda: self.txt_key.setVisible(self.txt_key.isHidden()))
        row = QHBoxLayout()
        for b in (self.btn_find, self.btn_picture, self.btn_key):
            row.addWidget(b)
        form.addRow(row)
        self.extra(lambda: False, self.btn_picture, self.btn_key)
        self.found_row = QWidget()
        row = QHBoxLayout(self.found_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.cmb_found, 1)
        row.addWidget(self.btn_use)
        form.addRow(self.found_row)
        self.found_row.hide()
        self.txt_key = QLineEdit(str(get_settings().get("bgg_token") or ""))
        self.txt_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_key.setPlaceholderText("Your key from boardgamegeek.com/applications")
        self.txt_key.editingFinished.connect(self._key_typed)
        self.txt_key.hide()
        form.addRow(self.txt_key)
        self.lbl_found, self.lbl_picture, self.lbl_credit = text_label(""), QLabel(), text_label("")
        for w in (self.lbl_found, self.lbl_picture, self.lbl_credit):
            form.addRow(w)
            w.hide()
        self.games, self._asked, self._turn = [], "", 0
        self.answered.connect(self._show_found)
        self.pictured.connect(self._show_fetched)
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
        self._asked = self.plan["name"]
        self._draw_picture()

    # ---- the game on the internet -----------------------------------------------------------------------------------
    def _small(self, text, tip, slot):
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: slot())
        return b

    def eventFilter(self, watched, event):
        if watched is getattr(self, "txt_name", None) and event.type() == QEvent.Type.KeyPress \
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.look_up()                                      # and not on to the next step
            return True
        return super().eventFilter(watched, event)

    def _name_done(self):
        name = self.txt_name.text().strip()
        if len(name) > 2 and name != self._asked:
            self.look_up()

    def _key_typed(self):
        key = self.txt_key.text().strip()
        if key != str(get_settings().get("bgg_token") or ""):
            get_settings().set("bgg_token", key)
            self.look_up()

    def _in_background(self, work, signal):
        self._turn += 1
        turn = self._turn

        def run():
            try:
                got = (work(), "")
            except lookup.LookupFailed as exc:
                got = (None, str(exc))
            try:
                signal.emit(turn, *got)
            except RuntimeError:                                # the window was closed meanwhile
                pass
        threading.Thread(target=run, name="omacad: game lookup", daemon=True).start()

    def _say(self, text):
        self.lbl_found.setText(text)
        self.lbl_found.setVisible(bool(text))

    def look_up(self):
        name = self._asked = self.txt_name.text().strip()
        if len(name) < 2:
            return
        self._say("Looking it up…")
        token = self.txt_key.text().strip()
        self._in_background(lambda: lookup.search(name, token), self.answered)

    def _show_found(self, turn, games, problem):
        if turn != self._turn:
            return                                              # an older question
        self.games = games or []
        self.cmb_found.clear()
        for g in self.games:
            box = f", box {g.box[0]:.0f} × {g.box[1]:.0f} × {g.box[2]:.0f} mm" if g.box else ""
            self.cmb_found.addItem(f"{g.name}: {g.about}{f', up to {g.players} players' if g.players else ''}{box}")
        self.found_row.setVisible(bool(self.games))
        self._say(problem or ("" if self.games else "No game with that name was found. Measure on as usual."))

    def use_found(self):
        if not 0 <= self.cmb_found.currentIndex() < len(self.games):
            return
        g = self.games[self.cmb_found.currentIndex()]
        self.plan["name"] = g.name
        if g.players:
            self.plan["players"] = max(1, min(12, g.players))
        if g.box:
            self.plan["box"] = lookup.inside(g.box)
            self.plan["note"] = (f"The box is {g.box[0]:.0f} × {g.box[1]:.0f} × {g.box[2]:.0f} mm outside according to {g.source}. The "
                                 "inside is a guess from that, and editions differ: measure it.")
        self.load()
        self._say((f"Filled in from {g.source}. " if g.players or g.box else "") + ("" if g.box else "The box size is not known "
                  "there: measure it."))
        self.changed.emit()
        if g.picture:
            self._in_background(lambda: lookup.picture(g), self.pictured)

    def _show_fetched(self, turn, got, problem):
        if turn != self._turn:
            return
        if problem or not self.keep_picture(*got):
            self._say(problem or "The picture could not be read.")

    def choose_picture(self):
        path, _ = QFileDialog.getOpenFileName(self, "Picture of the game", "", "Pictures (*.png *.jpg *.jpeg *.webp *.bmp)")
        if path:
            with open(path, "rb") as f:
                if not self.keep_picture(f.read(), ""):
                    self._say("The picture could not be read.")

    def keep_picture(self, data: bytes, credit: str) -> bool:
        """Saved small beside the draft; the plan only knows its name."""
        pix = QPixmap()
        if not data or not pix.loadFromData(data):
            return False
        name = hashlib.sha256(data).hexdigest()[:16] + ".png"
        try:
            PICTURES_DIR.mkdir(parents=True, exist_ok=True)
            small = pix.scaled(480, 480, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            if not small.save(str(PICTURES_DIR / name)):
                return False
        except OSError:
            return False
        self.plan["picture"], self.plan["credit"] = name, credit
        self._draw_picture()
        self.changed.emit()
        return True

    def _draw_picture(self):
        name = str(self.plan.get("picture") or "").replace("\\", "/").rsplit("/", 1)[-1]
        pix = QPixmap(str(PICTURES_DIR / name)) if name else QPixmap()
        if not pix.isNull():
            self.lbl_picture.setPixmap(pix.scaled(200, 130, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.lbl_picture.setVisible(not pix.isNull())
        credit = self.plan.get("credit", "") if not pix.isNull() else ""
        self.lbl_credit.setText(f"<small>Picture: {credit}</small>")
        self.lbl_credit.setVisible(bool(credit))


class BoardsPage(Page):
    title = "What lies on top"
    intro = ("Boards, mats and the rule book lie on the trays and keep them in place. Put them all in one pile and measure how high "
             "it is. If they lie better in several piles, add each one.")
    needs, picture_name = "ruler; tape measure for large boards", "boards"
    air = "Omacad leaves 0.5 mm under the pile."

    def __init__(self, planner):
        super().__init__(planner)
        self.one = QWidget()
        form = QFormLayout(self.one)
        form.setContentsMargins(0, 0, 0, 0)
        self.spn_top = self.number(form, "Height of the pile:", "top", 0, 500)
        self.lay.addWidget(self.one)
        self.lst = QListWidget()
        self.lst.setMaximumHeight(110)
        self.lst.currentRowChanged.connect(self._chosen)
        self.lay.addWidget(self.lst)
        row = QHBoxLayout()
        self.btn_add = self._button("＋ Pile", "Measure one more pile by itself", self.add)
        self.btn_tray = self._button("In a tray instead", "For a small pile that should not lie on top", self.to_tray)
        self.btn_remove = self._button("Remove", "", self.remove)
        for b in (self.btn_add, self.btn_tray, self.btn_remove):
            row.addWidget(b)
        self.lay.addLayout(row)
        self.many = QWidget()
        form = QFormLayout(self.many)
        form.setContentsMargins(0, 0, 0, 0)
        self.txt_name = QLineEdit()
        self.txt_name.textEdited.connect(lambda _t: self._store())
        form.addRow("Name:", self.txt_name)
        self.spn = {key: self.number(form, label, key, 0, 900, tip) for key, label, tip in (
            ("w", "Length:", "The longest board in this pile. 0 = as large as the box"),
            ("d", "Width:", "The widest board in this pile. 0 = as large as the box"),
            ("h", "Height of the pile:", "All of this pile, pressed lightly together"))}
        self.cmb_lies = QComboBox()
        for text, value in (("Omacad chooses", "auto"), ("On top of the trays", "top"), ("Down among the trays", "beside")):
            self.cmb_lies.addItem(text, value)
        self.cmb_lies.setToolTip("Among the trays needs a pile that is smaller than the box; trays may stand on it")
        self.cmb_lies.activated.connect(lambda _i: self._store())
        form.addRow("Lies:", self.cmb_lies)
        self.extra(lambda: bool(self.pile) and self.pile.get("lies", "auto") != "auto", self.cmb_lies, form=form)
        for key in "wd":
            self.spn[key].setSpecialValueText("as large as the box")
        self.lay.addWidget(self.many)
        self.lbl_sum = text_label("")
        self.lay.addWidget(self.lbl_sum)

    def _button(self, text, tip, slot):
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: slot())
        return b

    @property
    def piles(self) -> list:
        return self.plan.setdefault("boards", [])

    @property
    def pile(self):
        row = self.lst.currentRow()
        return self.piles[row] if 0 <= row < len(self.piles) else None

    def first_size(self):
        return "w" if self.piles else "top"

    def values(self):
        return dict(self.pile or {}, top=self.plan["top"])

    def is_empty(self):
        return not self.piles and self.plan["top"] <= 0

    def store(self):
        if self.pile is None:
            self.plan["top"] = self.spn_top.value()
            return
        self.pile["name"] = self.txt_name.text().strip() or "Boards"
        self.pile.update({k: s.value() for k, s in self.spn.items()}, lies=self.cmb_lies.currentData())
        self._summary()

    def fill(self):
        row, piles = self.lst.currentRow(), self.piles
        self.picture_name = "board_piles" if piles else "boards"
        self.lst.blockSignals(True)
        self.lst.clear()
        self.lst.addItems([p["name"] for p in piles])
        self.lst.setCurrentRow(max(0, min(row, len(piles) - 1)) if piles else -1)
        self.lst.blockSignals(False)
        self.one.setVisible(not piles)
        for w in (self.lst, self.many, self.btn_tray, self.btn_remove):
            w.setVisible(bool(piles))
        self.spn_top.setValue(self.plan["top"])
        if self.pile:
            self.txt_name.setText(self.pile["name"])
            for k, s in self.spn.items():
                s.setValue(self.pile[k])
            self.cmb_lies.setCurrentIndex(self.cmb_lies.findData(self.pile.get("lies", "auto")))
        self._summary()

    def _summary(self):
        """How the piles lie, in the list and in words."""
        boards.measure(self.plan)
        lying = {b.index: b for b in boards.lay_out(self.plan)}
        levels = sorted({b.z for b in lying.values()})
        for i, p in enumerate(self.piles):
            w, d, h = boards.size(self.plan, p)
            where = f", {self._lies(p)}" if i not in lying else f", layer {levels.index(lying[i].z) + 1}" if len(levels) > 1 else ""
            if self.lst.item(i):
                self.lst.item(i).setText(f"{p['name']}: {w:.0f} × {d:.0f} × {h:g} mm{where}")
        large = boards.too_large(self.plan)
        self.lbl_sum.setText("" if not self.piles else f"⛔ {', '.join(large)}: larger than the box." if large else
                             f"On top of the trays they take {self.plan['top']:g} mm" +
                             (f", in {len(levels)} layers." if len(levels) > 1 else ".") +
                             (" Type length and width: piles as large as the box cannot lie beside each other."
                              if sum(not p["w"] or not p["d"] for p in self.piles) > 1 else ""))

    def _lies(self, pile) -> str:
        """Where the packer put a pile that is not on top."""
        me = next((a for a in self.planner.placed if a.tray.get("pile") and a.tray["name"] == pile["name"]), None)
        if me is None:
            return "beside the trays"
        over = any(me.index in a.below for a in self.planner.placed if not a.tray["spacer"])
        return "under trays" if over else "between the trays" if me.below else "beside the trays"

    def _chosen(self, _row):
        was, self.loading = self.loading, True
        self.fill()
        self.loading = was
        self.tune()
        self.show_picture(self.first_size())

    def add(self):
        n, first, taken = len(self.piles) + 1, not self.piles, {p["name"] for p in self.piles}
        name = "Boards" if first else next(f"Boards {i}" for i in range(n, 2 * n + 2) if f"Boards {i}" not in taken)
        self.piles.append({"name": name, "w": 0.0, "d": 0.0,
                           "h": self.plan["top"] if first else 10.0})
        self._changed_piles(n - 1)
        self.txt_name.setFocus()
        self.txt_name.selectAll()

    def remove(self):
        if self.pile:
            row, top = self.lst.currentRow(), self.plan["top"]
            del self.piles[row]
            if not self.piles:
                self.plan["top"] = top                  # the height is typed again
            self._changed_piles(row)

    def to_tray(self):
        if self.pile:
            row = self.lst.currentRow()
            boards.to_tray(self.plan, row)
            self._changed_piles(row)

    def _changed_piles(self, row):
        self.load()
        if self.piles:
            self.lst.setCurrentRow(min(row, len(self.piles) - 1))
        self.changed.emit()


class PlayersPage(Page):
    title = "The players"
    intro = ("How many can play? What each player needs of their own, such as starting cards and figures, can lie in one tray per "
             "player. You choose what on the next pages.")
    picture_name = "players"

    def __init__(self, planner):
        super().__init__(planner)
        form = QFormLayout()
        self.lay.addLayout(form)
        self.spn_players = self.whole(form, "Players:", "players", 1, 12)
        self.chk_none = QCheckBox("Players have nothing of their own")
        self.chk_none.setToolTip("Everything is shared: no trays for each player")
        self.chk_none.toggled.connect(lambda _on: self._store())
        form.addRow(self.chk_none)
        self.color_box = QWidget()
        lay = QVBoxLayout(self.color_box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(text_label("Colours of their pieces. If another player has the one you choose, the two swap:"))
        grid = QGridLayout()
        lay.addLayout(grid)
        self.lay.addWidget(self.color_box)
        self.extra(lambda: "player_colors" in self.plan, self.color_box)
        self.colors = []
        for i in range(MOST_COLORS):
            label, w = QLabel(f"Player {i + 1}:"), QComboBox()
            w.setAccessibleName(f"Colour of player {i + 1}")
            for name, rgb in P.PLAYER_COLORS.items():
                pix = QPixmap(16, 16)
                pix.fill(QColor.fromRgbF(*rgb))
                w.addItem(QIcon(pix), name)
            w.activated.connect(lambda _i, n=i: self._color_chosen(n))
            grid.addWidget(label, i // 2, i % 2 * 2)
            grid.addWidget(w, i // 2, i % 2 * 2 + 1)
            grid.setColumnStretch(i % 2 * 2 + 1, 1)
            self.colors.append((label, w))

    def _color_chosen(self, player):
        P.set_player_color(self.plan, player, self.colors[player][1].currentText())
        self._show_colors()
        self._store()

    def _show_colors(self):
        for i, (name, (label, w)) in enumerate(zip(P.player_colors(self.plan), self.colors)):
            w.setCurrentText(name)
            for part in (label, w):
                part.setVisible(i < self.plan["players"])

    def values(self):
        return {"players": self.plan["players"], "colors": P.players_rgb(self.plan)}

    def store(self):
        self.plan["players"] = self.spn_players.value()
        own = not self.chk_none.isChecked()
        if self.plan.get("own", True) and not own:
            rescue.shared(self.plan)
        self.plan["own"] = own
        self.spn_players.setEnabled(own)
        self._show_colors()

    def fill(self):
        self.spn_players.setValue(self.plan["players"])
        self.chk_none.setChecked(not self.plan.get("own", True))
        self.spn_players.setEnabled(self.plan.get("own", True))
        self._show_colors()

    def is_empty(self):
        return not self.plan.get("own", True)


class ContentsPage(Page):
    """A list of contents of some kinds, with the form of the one that is chosen."""
    kinds = ()
    add_labels = {}
    entry_chosen = Signal(str)          # the id of the tray it lies in
    edge_chosen = Signal()              # for the bottom of a heap

    def __init__(self, planner):
        super().__init__(planner)
        self.lst = QListWidget()
        self.lst.setMaximumHeight(92)
        self.lst.currentRowChanged.connect(self._chosen)
        self.lay.insertWidget(self.lay.count() - 1, self.lst)
        rows, row = QVBoxLayout(), QHBoxLayout()
        rows.addLayout(row)
        self.btn_add = {}
        for kind in self.kinds:
            b = QPushButton(self.add_labels[kind])
            b.clicked.connect(lambda _=False, k=kind: self.add(k))
            self.btn_add[kind] = b
            row.addWidget(b)
        self.btn_remove = QPushButton("Remove")
        self.btn_remove.clicked.connect(self.remove)
        (rows if len(self.kinds) > 2 else row).addWidget(self.btn_remove)
        for b in (*self.btn_add.values(), self.btn_remove):
            b.setAutoDefault(False)
        self.lay.insertLayout(self.lay.count() - 1, rows)
        self.lbl_air = text_label("")
        self.lay.insertWidget(self.lay.count() - 1, self.lbl_air)
        self.forms, self.fields = {}, {}
        for kind in self.kinds:
            page = QWidget()
            form = QFormLayout(page)
            form.setContentsMargins(0, 0, 0, 0)
            name = QLineEdit()
            name.textEdited.connect(lambda _t: self._store())
            form.addRow("Name:", name)
            self.fields[kind] = {"name": name}
            getattr(self, f"build_{kind}")(form, self.fields[kind])
            self.forms[kind] = page
            self.lay.addWidget(page)
        self.tray_box = QWidget()
        form = QFormLayout(self.tray_box)
        form.setContentsMargins(0, 0, 0, 0)
        self.cmb_tray = QComboBox()
        self.cmb_tray.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)     # with many names in it
        self.cmb_tray.setMinimumContentsLength(18)
        self.cmb_tray.setToolTip("Put it in a tray of its own, or beside something else in the same tray")
        self.cmb_tray.activated.connect(lambda _i: self.move_to_tray())
        form.addRow("Lies in:", self.cmb_tray)
        self.lay.addWidget(self.tray_box)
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
        self.chk_marks = QCheckBox("Names in the bottom of all compartments")
        self.chk_marks.setToolTip("Sunk into the floor, so that the contents still lie flat. For other words, use the fields below")
        self.chk_marks.toggled.connect(self._marks_chosen)
        self.lay.addWidget(self.chk_marks)
        self.marks = MarkFields()
        self.marks.edited.connect(self._mark_typed)
        self.lbl_marks = QLabel("Text in the bottom of this one:")
        self.lay.addWidget(self.lbl_marks)
        self.lay.addWidget(self.marks)
        here = lambda: self.entry is not None
        self.extra(lambda: self.plan.get("marks"), self.chk_marks, when=here)
        self.extra(lambda: self.compartment.get("mark") or self.compartment.get("marks"), self.marks, self.lbl_marks, when=here)
        self.extra(lambda: False, self.lbl_air, when=lambda: bool(self.lbl_air.text()))
        self.lbl_skip = text_label("None of these in the game? Then skip this step.")
        self.lay.insertWidget(self.lay.indexOf(self.lst), self.lbl_skip)
        self.entry = None               # (tray, cell) being shown

    @property
    def cell(self) -> dict:
        return self.entry[1] if self.entry else {}

    @property
    def compartment(self) -> dict:
        """The one at the bottom of its pile, when several kinds lie on each other."""
        return tokens.lowest(*self.entry) if self.entry else {}

    # ---- the list ---------------------------------------------------------------------------------------------------
    def entries(self) -> list:
        return [(t, c) for t in self.plan["trays"] for c in P.contents(t) if c["kind"] in self.kinds]

    def _mark_typed(self):
        if self.entry:
            self.marks.store(self.compartment)
            self.planner.chk_filled.setChecked(False)       # they lie under the contents
            self.changed.emit()

    def show_marks(self):
        """A field for each pile there is now."""
        if self.entry:
            tray, cell = self.entry[0], self.compartment
            self.marks.show_cell(self.plan, tray, next(i for i, c in enumerate(tray["cells"]) if c is cell))

    def show_air(self):
        """What the piles get too much, in a tray they share with a heap."""
        self.lbl_air.setText(tokens.air_told(self.plan, self.planner.placed, self.entry[0]) if self.entry else "")
        self.lbl_air.setVisible(self.planner.advanced and bool(self.lbl_air.text()))

    def _marks_chosen(self, on):
        if self.loading:
            return
        self.plan["marks"] = on
        if on:
            self.planner.chk_filled.setChecked(False)       # they lie under the contents
        self.changed.emit()

    def fill(self):
        self.chk_marks.setChecked(bool(self.plan.get("marks")))
        row = self.lst.currentRow()
        self.lst.blockSignals(True)
        self.lst.clear()
        found = self.entries()
        for tray, cell in found:
            self.lst.addItem(QListWidgetItem(self._line(tray, cell)))
        self.lst.setCurrentRow(max(0, min(row, len(found) - 1)) if found else -1)
        self.lst.blockSignals(False)
        self._show_entry()

    def is_empty(self):
        return not self.entries()

    def _line(self, tray, cell) -> str:
        many = f"{cell['count']} × " if "count" in cell else ""
        each = " for each player" if tray["per_player"] else ""
        pile = tokens.pile_of(tray, cell)
        under = next((a["name"] for a, b in zip(pile, pile[1:]) if b is cell), "")
        return f"{many}{cell['name']}{each}{f', on top of {under}' if under else ''}"

    def _chosen(self, _row):
        was, self.loading = self.loading, True
        self._show_entry()
        self.loading = was
        self.tune()
        self.show_picture(self.first_size())
        if self.entry:
            self.entry_chosen.emit(self.entry[0]["id"])

    def _show_entry(self):
        found, row = self.entries(), self.lst.currentRow()
        self.entry = found[row] if 0 <= row < len(found) else None
        for w in (self.lst, self.tray_box, self.chk_lid, self.btn_remove):
            w.setVisible(self.entry is not None)
        for kind, w in self.forms.items():
            w.setVisible(kind == self.cell.get("kind"))
        self.chk_each.setVisible(self.entry is not None and self.plan.get("own", True))
        self.lbl_skip.setVisible(not found)
        self.show_air()
        if self.entry is None:
            return
        tray, cell = self.entry
        self.picture_name = self.picture_of(cell)
        fields = self.fields[cell["kind"]]
        fields["name"].setText(cell["name"])
        self.show_marks()
        getattr(self, f"fill_{cell['kind']}")(cell, fields)
        self.chk_each.setChecked(tray["per_player"])
        self.chk_lid.setChecked(tray["lid"])
        self.cmb_tray.clear()
        alone = len(tray["cells"]) == 1
        self.cmb_tray.addItem("A tray of its own", tray["id"] if alone else None)
        for t in self.plan["trays"]:
            if not t["spacer"] and not (alone and t is tray):
                self.cmb_tray.addItem(f"With {', '.join(P.title(c) for c in t['cells'] if c is not self.compartment)}", t["id"])
        self.cmb_tray.setCurrentIndex(max(0, self.cmb_tray.findData(tray["id"])))

    def picture_of(self, cell) -> str:
        return cell["kind"]

    def new_cell(self, kind) -> dict:
        return P.new_cell(kind)

    def settle(self):
        """A new kind of contents has got a tray of its own: where it should be instead."""

    def values(self):
        if not self.entry:
            return {}
        cell = self.entry[1]
        out = {k: v for k, v in cell.items() if isinstance(v, (int, float))}
        out.update({f"heap{i}": v for i, v in enumerate(cell.get("heap", ()))}, colors=P.players_rgb(self.plan))
        return out

    def add(self, kind):
        cell = self.new_cell(kind)
        taken = {c["name"] for t in self.plan["trays"] for c in P.contents(t)}
        base, n = cell["name"], 2
        while cell["name"] in taken:
            cell["name"], n = f"{base} {n}", n + 1
        P.new_tray(self.plan, cell["name"], [cell])
        self.settle()
        self.load()
        self.lst.setCurrentRow(next(i for i, (_t, c) in enumerate(self.entries()) if c is cell))
        self.fields[kind]["name"].setFocus()
        self.fields[kind]["name"].selectAll()
        self.changed.emit()

    def remove(self):
        if self.entry:
            tray, cell = self.entry
            if len(tokens.pile_of(tray, cell)) > 1:         # those under and over it stay
                tokens.take_off(tray, cell)
            else:
                self._take_out(tray, cell)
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
        (tray, chosen), cell = self.entry, self.compartment         # all of its pile goes with it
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
        self.lst.setCurrentRow(next(i for i, (_t, c) in enumerate(self.entries()) if c is chosen))
        self.changed.emit()

    def store(self):
        if not self.entry:
            return
        tray, cell = self.entry
        fields = self.fields[cell["kind"]]
        old, new = cell["name"], fields["name"].text().strip() or P.KINDS[cell["kind"]]
        if tray["name"] == old and len(tray["cells"]) == 1:
            tray["name"] = new
        cell["name"] = new
        getattr(self, f"store_{cell['kind']}")(cell, fields)
        tray["per_player"], tray["lid"] = self.chk_each.isChecked() and self.plan.get("own", True), self.chk_lid.isChecked()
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
    air = f"The card without its sleeve: Omacad adds the sleeve, {P.CARD_PLAY / 2:g} mm of air on each side and {P.HEAD:g} mm above."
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
        self.extra(lambda: f["size"].currentData() is None, f["w"], f["h"], form=form)
        for key in ("pile50", "piles", "standing"):
            self.extra(lambda k=key: self.cell.get(k), f[key], form=form)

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
    intro = ("Add one kind at a time. Flat tokens of one size lie in piles, in holes of their own shape. Cubes and mixed bits lie in "
             "a loose heap, easy to scoop from.")
    needs, picture_name = "caliper or ruler for piles; measuring jug or a square box for heaps", "stack_round"
    air = (f"Omacad adds {P.CARD_PLAY / 2:g} mm of air on each side of a token and {P.HEAD:g} mm above the pile. A loose heap gets "
           f"{(P.AIR - 1) * 100:.0f} % more room.")
    kinds, add_labels = ("stack", "loose"), {"stack": "＋ In piles", "loose": "＋ Loose heap"}

    ACROSS = {"round": "Diameter:", "hex": "Flat to flat:", "square": "Side:", "rect": "Width:", "own": "Width:"}

    def __init__(self, planner):
        super().__init__(planner)
        self.last_shape = "round"
        self.cmb_together = QComboBox()
        for text, value in (("One tray for all tokens", "one"), ("A tray for each kind", "each"), ("As chosen for each below", "own")):
            self.cmb_together.addItem(text, value)
        self.cmb_together.setToolTip("Trays that tokens share with cards or figures stay as they are")
        self.cmb_together.activated.connect(lambda _i: self.together_chosen())
        self.make_box = QWidget()
        form = QFormLayout(self.make_box)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Make:", self.cmb_together)
        self.lay.insertWidget(self.lay.indexOf(self.lbl_skip), self.make_box)
        self.extra(lambda: self.plan.get("tokens", "own") != "one", self.make_box, self.tray_box,
                   when=lambda: self.entry is not None and not self.plan.get("single"))

    def fill(self):
        self.cmb_together.setCurrentIndex(self.cmb_together.findData(self.plan.get("tokens", "own")))
        super().fill()

    def together_chosen(self):
        if self.loading:
            return
        cell = self.entry[1] if self.entry else None
        self.plan["tokens"] = self.cmb_together.currentData()
        {"one": tokens.gather, "each": tokens.apart}.get(self.plan["tokens"], lambda _plan: None)(self.plan)
        self.load()
        if cell is not None:
            self.lst.setCurrentRow(next(i for i, (_t, c) in enumerate(self.entries()) if c is cell))
        self.changed.emit()

    def move_to_tray(self):
        if not self.loading and self.entry and self.cmb_tray.currentData() != self.entry[0]["id"]:
            self.plan["tokens"] = "own"
        super().move_to_tray()

    def new_cell(self, kind):
        return P.new_cell(kind, shape="round" if self.last_shape == "own" else self.last_shape) if kind == "stack" else P.new_cell(kind)

    def settle(self):
        if self.plan.get("tokens") == "one":
            tokens.gather(self.plan)

    def picture_of(self, cell):
        return f"stack_{tokens.shape_of(cell)}" if cell["kind"] == "stack" else cell["kind"]

    def build_stack(self, form, f):
        row, f["shape"] = QHBoxLayout(), QButtonGroup(self)
        row.setSpacing(4)
        for i, (shape, name) in enumerate(tokens.SHAPES.items()):
            b = QToolButton()
            b.setText(name)
            b.setIcon(token_pictures.icon(shape))
            b.setIconSize(QSize(30, 30))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            b.setToolTip("From a photo, or drawn by hand" if shape == "own" else f"{name} tokens, in holes of that shape")
            f["shape"].addButton(b, i)
            row.addWidget(b, 1)
        hot = "rgb({:.0f}, {:.0f}, {:.0f})".format(*theme.palette().highlight[:3])
        for b in f["shape"].buttons():
            b.setStyleSheet(f"QToolButton:checked {{ border: 2px solid {hot}; }}")
        f["shape"].idClicked.connect(lambda _i: self._shape_chosen())
        form.addRow(row)
        f["w"] = self.number(form, "Diameter:", "w", 3, 200, "As in the picture")
        f["h"] = self.number(form, "Length:", "h", 3, 200, "The other way")
        f["t"] = self.number(form, "Height of one:", "t", 0.2, 60, "How thick one token is. Measure 10 in a pile and type for "
                             "example 21/10", 2)
        f["count"] = self.whole(form, "Number:", "count", 1, 2000)
        f["under"] = QComboBox()
        f["under"].setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)       # with long names in it
        f["under"].setMinimumContentsLength(14)
        f["under"].setAccessibleName("On top of")
        f["under"].setToolTip("Lets these tokens lie in the same pile as another kind, on top of it. A small token under a larger one gets a "
                              "hole of its own size; on top of a larger one it lies more loosely")
        f["under"].activated.connect(self._under_chosen)
        form.addRow("On top of:", f["under"])
        self.btn_lowest = QPushButton("Put at the bottom")
        self.btn_lowest.setToolTip("These tokens get lowest in the pile, and the others lie on them")
        self.btn_lowest.setAutoDefault(False)
        self.btn_lowest.clicked.connect(lambda _=False: self._restack(lambda tray, cell: tokens.put_lowest(tray, cell)))
        form.addRow(self.btn_lowest)
        self.extra(lambda: True, f["under"], form=form, when=lambda: bool(self._others()))
        self.extra(lambda: True, self.btn_lowest, form=form, when=lambda: self.compartment is not self.cell)
        f["piles"] = self.whole(form, "Piles:", "piles", 0, 40, "How many piles side by side", "as few as fit")
        f["standing"] = QComboBox()
        for text, value in (("Omacad chooses", None), ("Flat, in piles", False), ("On edge, in a row", True)):
            f["standing"].addItem(text, value)
        f["standing"].setToolTip("Small tokens stand on edge by themselves: a pile of them has no room for a notch as wide as a "
                                 "finger. In a row they are taken from the long side")
        f["standing"].setAccessibleName("They lie")
        f["standing"].activated.connect(lambda _i: self._store())
        form.addRow("They lie:", f["standing"])
        f["play"] = self.number(form, "Play around:", "play", 0, 5, "Air between the token and its hole on every side. More when it "
                                "is hard to take out, or the outline was drawn roughly", 2)
        self.btn_outline = QPushButton("Photo or drawing…")
        self.btn_outline.setToolTip("Trace the token in a photo, move the points of its outline, draw it by hand, or open a saved shape")
        self.btn_outline.setAutoDefault(False)
        self.btn_outline.clicked.connect(lambda _=False: self.edit_outline())
        form.addRow(self.btn_outline)
        self.btn_test = QPushButton("Test print…")
        self.btn_test.setToolTip(fit_menu.TIP)
        self.btn_test.setAutoDefault(False)
        self.btn_test.clicked.connect(lambda _=False: self.entry and fit_menu.offer(self.btn_test, self.entry[1]))
        self.btn_true = QPushButton("Show 1:1…")
        self.btn_true.setToolTip(true_size.TIP)
        self.btn_true.setAutoDefault(False)
        self.btn_true.clicked.connect(lambda _=False: self.show_true_size())
        both = QHBoxLayout()
        both.addWidget(self.btn_true)
        both.addWidget(self.btn_test)
        form.addRow(both)
        self.stack_form = form
        self.extra(lambda: self.cell.get("piles"), f["piles"], form=form, when=lambda: self.compartment is self.cell)
        self.extra(lambda: self.cell.get("standing") is not None, f["standing"], form=form,
                   when=lambda: self.entry is None or len(tokens.pile_of(*self.entry)) == 1)
        self.extra(lambda: "play" in self.cell and self.cell.get("shape") != "own", f["play"], form=form)

    def _others(self) -> list:
        """The other flat tokens, which these can lie on: counted for all or for each player as these are."""
        if not self.entry or self.cell["kind"] != "stack":
            return []
        return [c for t in self.plan["trays"] if t["per_player"] == self.entry[0]["per_player"] and not t["spacer"]
                for c in P.contents(t) if c["kind"] == "stack" and c is not self.cell]

    def _restack(self, change):
        """`change`(tray, cell) moves the chosen tokens in or between piles; they stay chosen."""
        if self.loading or not self.entry:
            return
        tray, cell = self.entry
        change(tray, cell)
        self.load()
        self.lst.setCurrentRow(next(i for i, (_t, c) in enumerate(self.entries()) if c is cell))
        self.changed.emit()

    def _under_chosen(self, index: int):
        if index:
            under = self._others()[index - 1]
            self._restack(lambda _tray, cell: tokens.put_on(self.plan, cell, under))
        elif self.compartment is not self.cell:
            self._restack(lambda tray, cell: tokens.put_down(self.plan, tray, cell))

    def show_true_size(self):
        """The token in its real size on the screen; what is changed there is typed into the fields."""
        got = true_size.show(self, self.cell) if self.entry else None
        for key, value in (got or {}).items():
            if abs(value - self.cell[key]) > 0.004:
                self.fields["stack"][key].setValue(value)

    def edit_outline(self) -> bool:
        """The window where the outline is traced or drawn. True when there is a new one."""
        from omacad.ui.insert_planner.outline_dialog import OutlineDialog
        if not self.entry:
            return False
        cell = self.entry[1]
        dlg = OutlineDialog(cell.get("outline"), cell["w"], P.play_of({**P.bare(cell), "shape": "own"}) / 2, self,
                            handles=cell.get("handles"), name=cell["name"], shapes=self.planner.shapes)
        if not dlg.exec() or not dlg.outline():
            return False
        cell.update(shape="own", outline=[list(p) for p in dlg.outline()], handles=dlg.handles(), w=dlg.width_mm(), play=dlg.play())
        self.load()
        self.show_picture("w")
        self.changed.emit()
        return True

    def _shape_chosen(self):
        if self.entry and not self.loading and list(tokens.SHAPES)[self.fields["stack"]["shape"].checkedId()] == "own" and not self.entry[1].get("outline"):
            if not self.edit_outline():                     # nothing drawn: as it was
                self.load()
                return
        self._store()
        if self.entry:
            self.last_shape = self.entry[1]["shape"]
            self.picture_name = self.picture_of(self.entry[1])
            self._label_sizes(self.last_shape)
            self.show_picture("w")

    def _label_sizes(self, shape):
        f = self.fields["stack"]
        self.stack_form.labelForField(f["w"]).setText(self.ACROSS[shape])
        f["w"].setAccessibleName(self.ACROSS[shape])
        self.stack_form.setRowVisible(f["h"], shape == "rect")
        self.stack_form.setRowVisible(self.btn_outline, shape == "own")

    _sizes = _spins(("count", "w", "h", "t", "piles"))

    def fill_stack(self, cell, f):
        shape = tokens.shape_of(cell)
        f["shape"].button(list(tokens.SHAPES).index(shape)).setChecked(True)
        self._label_sizes(shape)
        self._sizes[0](self, cell, f)
        f["play"].setValue(P.play_of(P.bare(cell)) / 2)
        others, pile = self._others(), tokens.pile_of(*self.entry)
        f["under"].clear()
        f["under"].addItems(["Nothing", *(c["name"] for c in others)])
        under = next((a for a, b in zip(pile, pile[1:]) if b is cell), None)
        f["under"].setCurrentIndex(next((i for i, c in enumerate(others, 1) if c is under), 0))
        f["standing"].setCurrentIndex(f["standing"].findData(cell.get("standing")))

    def store_stack(self, cell, f):
        was = P.play_of(P.bare(cell)) / 2
        cell["shape"] = list(tokens.SHAPES)[f["shape"].checkedId()]
        self._sizes[1](self, cell, f)
        cell.pop("standing", None)
        if f["standing"].currentData() is not None:
            cell["standing"] = f["standing"].currentData()
        if abs(f["play"].value() - was) > 0.004:            # else the usual play, which differs from shape to shape
            cell["play"] = round(f["play"].value(), 2)

    def build_loose(self, form, f):
        f["dl"] = self.number(form, "In the jug:", "dl", 0, 5000, "Pour them in, shake level, read the mark", 2, "")
        f["unit"] = QComboBox()
        f["unit"].addItems(list(UNITS))
        f["unit"].setAccessibleName("Unit of the jug")
        f["unit"].activated.connect(lambda _i: self._unit_chosen())
        form.addRow("The jug shows:", f["unit"])
        f["no_jug"] = QCheckBox("No jug: measure the heap in a square box")
        f["no_jug"].toggled.connect(self._jug_or_box)
        form.addRow("", f["no_jug"])
        for i, label in enumerate(("Box length:", "Box width:", "Depth of heap:")):
            f[f"heap{i}"] = self.number(form, label, f"heap{i}", 0, 500, "Pour the heap in, shake it level, and fill in all three")
        f["bottom"] = QComboBox()
        for text, value in (("Omacad chooses", None), ("Rounded", "round"), ("Chamfer", "chamfer"), ("Straight", "plain")):
            f["bottom"].addItem(text, value)
        f["bottom"].setToolTip("The edge between floor and walls in this heap's compartment: small parts slide up it to the finger. "
                               "It lies at the end where a sliding lid opens, clear of the lid's rails; Reach in from, when you design a tray, moves it. "
                               "The slope above a tray's foot is always there")
        f["bottom"].setAccessibleName("Bottom edge")
        f["bottom"].activated.connect(lambda _i: self._edge_chosen())
        form.addRow("Bottom edge:", f["bottom"])
        f["slope"] = self.number(form, "Edge size:", "slope", 1, 40, "How far in over the floor, and up the wall. It gets smaller "
                                 "where there is no room. Large edges take more plastic")
        f["around"] = QCheckBox("On all sides")
        f["around"].toggled.connect(lambda _on: self._edge_chosen())
        form.addRow("", f["around"])
        self.loose_form = form
        self.extra(lambda: self.cell.get("bottom"), f["bottom"], f["slope"], f["around"], form=form)

    def _jug_or_box(self, box: bool):
        """The heap is measured in one of them. Back at the jug, what the box said is forgotten."""
        f = self.fields["loose"]
        for key in ("dl", "unit"):
            self.loose_form.setRowVisible(f[key], not box)
        for i in range(3):
            self.loose_form.setRowVisible(f[f"heap{i}"], box)
        if not self.loading and not box:
            for i in range(3):
                f[f"heap{i}"].setValue(0.0)
        if not self.loading:
            self.show_picture("heap0" if box else "dl")

    def _edge_chosen(self):
        """What was chosen, and a picture of it."""
        if not self.loading:
            self.edge_chosen.emit()
            self._store()
            self.show_picture("slope")

    def values(self) -> dict:
        got = super().values()
        if self.entry and self.entry[1]["kind"] == "loose":
            cell = self.entry[1]
            got.update(bottom=cell.get("bottom"), around=bool(cell.get("around")), slope=cell.get("slope", P.SLOPE),
                       reach=cell.get("reach", "auto"), slides=P.slides(self.plan, self.entry[0]))
        return got

    def _unit_chosen(self):
        if self.entry:
            was, self.loading = self.loading, True
            self.fill_loose(self.entry[1], self.fields["loose"])
            self.loading = was

    def fill_loose(self, cell, f):
        f["dl"].setValue(cell["dl"] * UNITS[f["unit"].currentText()])
        for i in range(3):
            f[f"heap{i}"].setValue(cell["heap"][i])
        f["no_jug"].setChecked(any(cell["heap"]))
        self._jug_or_box(f["no_jug"].isChecked())
        f["bottom"].setCurrentIndex(f["bottom"].findData(cell.get("bottom")))
        f["slope"].setValue(cell.get("slope", P.SLOPE))
        f["around"].setChecked(bool(cell.get("around")))
        self._enable_edge(f)

    def store_loose(self, cell, f):
        cell["dl"] = f["dl"].value() / UNITS[f["unit"].currentText()]
        cell["heap"] = [f[f"heap{i}"].value() for i in range(3)]
        for key in ("bottom", "slope", "around"):
            cell.pop(key, None)
        if f["bottom"].currentData():
            cell.update(bottom=f["bottom"].currentData(), slope=f["slope"].value(), around=f["around"].isChecked())
        self._enable_edge(f)

    @staticmethod
    def _enable_edge(f):
        for key in ("slope", "around"):
            f[key].setEnabled(f["bottom"].currentData() in ("round", "chamfer"))


class PiecesPage(ContentsPage):
    title = "Figures and odd pieces"
    intro = "Meeples, figures, markers, dice: measure the largest of each kind at its widest, and count them."
    needs, picture_name = "ruler", "pieces"
    air = f"Omacad adds {P.PIECE_EDGE / 2:g} mm of air around them and {P.HEAD:g} mm above. More than {P.LAID} are poured in, with more room."
    kinds, add_labels = ("pieces",), {"pieces": "＋ Pieces"}

    def build_pieces(self, form, f):
        f["count"] = self.whole(form, "Number:", "count", 1, 1000)
        f["w"] = self.number(form, "Width:", "w", 1, 300)
        f["h"] = self.number(form, "Depth:", "h", 1, 300)
        f["l"] = self.number(form, "Height:", "l", 1, 300)

    fill_pieces, store_pieces = _spins(("count", "w", "h", "l"))


class SinglePage(TokensPage, CardsPage, PiecesPage):
    """Everything a tray by itself needs, on one page."""
    title = "Your tray"
    intro = "Add what should lie in it, one kind at a time. The tray gets as small as it can be."
    needs, picture_name = "", "cards"
    air = (f"Omacad adds the air: {P.CARD_PLAY / 2:g} mm on each side of cards and tokens, {P.PIECE_EDGE / 2:g} mm around figures, "
           f"{P.HEAD:g} mm above, and {(P.AIR - 1) * 100:.0f} % for a loose heap.")
    kinds = ("cards", "stack", "loose", "pieces")
    add_labels = {"cards": "＋ Cards", "stack": "＋ Tokens", "loose": "＋ Heap", "pieces": "＋ Figures"}

    def __init__(self, planner):
        super().__init__(planner)
        self.lbl_skip.setText("Choose what to put in it:")
        self.btn_add["stack"].setToolTip("Flat tokens of one size, in piles")
        self.btn_add["loose"].setToolTip("Cubes and mixed bits that lie loose")
        self.limits = QWidget()
        form = QFormLayout(self.limits)
        form.setContentsMargins(0, 0, 0, 0)
        self.most = [self.number(form, label, key, 10, 900, tip) for label, key, tip in (
            ("Not longer than:", "most0", "Outside"), ("Not wider than:", "most1", "Outside"),
            ("Not higher than:", "most2", "The whole tray with its lid. Lower gives more piles beside each other"))]
        self.lay.addWidget(self.limits)
        for i in (0, 1):
            self.extra(lambda i=i: self.plan["box"][i] != P.single_plan()["box"][i], self.most[i], form=form)

    def fill(self):
        for i, spin in enumerate(self.most):
            spin.setValue(self.plan["box"][i] - self._around(i))
        super().fill()

    def _around(self, i) -> float:
        """What the plan's "box" has more than the tray may take."""
        return 0.5 if i == 2 else 0.0

    def store(self):
        self.plan["box"] = [s.value() + self._around(i) for i, s in enumerate(self.most)]
        super().store()

    def _show_entry(self):
        super()._show_entry()
        self.limits.setVisible(self.entry is not None)
        self.tray_box.hide()

    def is_empty(self):
        return False                    # there is nothing else to go on to

    def settle(self):
        """All of it in one tray."""
        first, new = self.plan["trays"][0], self.plan["trays"][-1]
        if first is not new:
            first["cells"] += new["cells"]
            first["lid"] = first["lid"] or new["lid"]
            self.plan["trays"].pop()


class FinishPage(Page):
    title = "Ready to print"
    intro = "Everything prints without supports, as it lies. Print one small tray with its lid first and try the fit."
    chosen = Signal(int)
    put, export, save = Signal(str), Signal(), Signal(str)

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
        usual = P.default_plan()
        self.spn = {key: self.number(form, label, key, lo, hi, tip, 2) for label, key, lo, hi, tip in (
            ("Walls:", "wall", 0.4, 3, "1.6 mm is four lines from a 0.4 nozzle, 1.2 is three, and 0.8 is two and bends easily"),
            ("Floor:", "floor", 0.2, 3, "0.8 mm is four layers of 0.2"),
            ("Between trays:", "gap", 0.1, 5, "Play from tray to tray"),
            ("To the box:", "side", 0, 10, "Play from the trays to the sides of the box"))}
        self.cmb_lids = QComboBox()
        self.cmb_lids.addItem("Slide in and click", "slide")
        self.cmb_lids.addItem("Press on", "press")
        self.cmb_lids.setToolTip("Sliding lids lie flush in the tray, snap shut, and hold the tray stacked on top. A lid pressed on "
                                 "goes over an open tray too, but takes more height")
        self.cmb_lids.activated.connect(lambda _i: self._store())
        form.addRow("Lids:", self.cmb_lids)
        self.cmb_bottom = QComboBox()
        self.cmb_bottom.addItem("Foot that clicks", True)
        self.cmb_bottom.addItem("Chamfer", False)
        self.cmb_bottom.setToolTip("Trays with sliding lids: the foot goes down into the lid below and holds the stack together, but "
                                   "slopes a lot. With a chamfer you choose the slope, and the trays get lower")
        self.cmb_bottom.activated.connect(lambda _i: self._store())
        form.addRow("Bottom:", self.cmb_bottom)
        self.spn_chamfer = self.number(form, "Chamfer:", "chamfer", 0, 2.5, "Around the bottom of trays without the foot. "
                                       "0 = straight down")
        self.spn_open = self.number(form, "Floor holes:", "open", 0, 100, "Size of the holes under cards and piles. 100 % leaves a "
                                    "7 mm edge", 0, " %")
        self.chk_light = QCheckBox("Holes in the floor under cards (saves filament)")
        self.chk_light.toggled.connect(lambda _on: self._store())
        self.lay.addWidget(self.chk_light)
        for key, spin in self.spn.items():
            self.extra(lambda k=key: self.plan[k] != usual[k], spin, form=form,
                       when=lambda k=key: k in ("wall", "floor") or not self.plan.get("single"))
        self.extra(lambda: self.plan.get("lids") != "slide", self.cmb_lids, form=form)
        self.extra(lambda: self.plan.get("chamfer") is not None, self.cmb_bottom, self.spn_chamfer, form=form)
        self.extra(lambda: self.plan.get("open", 100.0) != 100.0, self.spn_open, form=form)
        self.extra(lambda: not self.plan["light"], self.chk_light)
        form = QFormLayout()
        self.printer = PrinterChoice(P.bed(self.plan))
        self.printer.changed.connect(self._printer_chosen)
        form.addRow("Printer:", self.printer)
        self.lay.addLayout(form)
        self.chk_split = QCheckBox("Split trays and lids that are too large for it")
        self.chk_split.setToolTip("They are made in pieces with a dovetail, to glue together. Trays are kept small enough when they can be")
        self.chk_split.toggled.connect(lambda _on: self._printer_chosen())
        self.lay.addWidget(self.chk_split)
        self.extra(lambda: not P.splits(self.plan), self.chk_split)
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
        self.recipe = QWidget()
        row = QHBoxLayout(self.recipe)
        row.setContentsMargins(0, 0, 0, 0)
        self.txt_recipe, self.btn_save = QLineEdit(), QPushButton("Save tray")
        self.txt_recipe.setAccessibleName("Name of the saved tray")
        self.txt_recipe.setPlaceholderText("Name")
        self.txt_recipe.textChanged.connect(lambda _t: self.name_save())
        self.btn_save.setToolTip("Keeps the tray with all its sizes and shapes. It is opened again under Saved trays in the first step")
        self.btn_save.setAutoDefault(False)
        self.btn_save.clicked.connect(lambda: self.save.emit(self.txt_recipe.text()))
        row.addWidget(QLabel("Save for later:"))
        row.addWidget(self.txt_recipe, 1)
        row.addWidget(self.btn_save)
        self.lay.addWidget(self.recipe)

    def name_save(self):
        """The button says when a saved tray would be written over."""
        name = self.txt_recipe.text().strip()
        self.btn_save.setText("Replace" if name and self.planner.recipes.match(name) else "Save tray")
        self.btn_save.setEnabled(bool(name) and any(t["cells"] for t in self.plan["trays"]))

    def store(self):
        for key, spin in self.spn.items():
            self.plan[key] = spin.value()
        self.plan["light"] = self.chk_light.isChecked()
        self.plan["lids"] = self.cmb_lids.currentData()
        self.plan["chamfer"] = None if self.cmb_bottom.currentData() else self.spn_chamfer.value()
        self.plan["open"] = self.spn_open.value()
        self._enable()

    def fill(self):
        for key, spin in self.spn.items():
            spin.setValue(self.plan[key])
        self.recipe.setVisible(bool(self.plan.get("single")))
        if self.plan.get("single"):
            self.txt_recipe.setText(self.plan.get("recipe") or self.plan["name"])
            self.name_save()
        self.cmb_layout.setItemText(0, "Standing, with its lid on" if self.plan.get("single") else "Standing in the box")
        self.printer.set_bed(P.bed(self.plan))
        self.chk_split.setChecked(P.splits(self.plan))
        self.chk_light.setChecked(self.plan["light"])
        self.cmb_lids.setCurrentIndex(0 if self.plan.get("lids") == "slide" else 1)
        chamfer = self.plan.get("chamfer")
        self.cmb_bottom.setCurrentIndex(0 if chamfer is None else 1)
        self.spn_chamfer.setValue(1.0 if chamfer is None else chamfer)
        self.spn_open.setValue(self.plan.get("open", 100.0))
        self._enable()

    def _printer_chosen(self):
        """The printer is the same everywhere in Omacad, so it is kept in the settings."""
        if not self.loading:
            store_bed(self.printer.bed(), self.printer.printer())
            get_settings().set("split_to_printer", self.chk_split.isChecked())
            self.planner.use_printer()
            self.changed.emit()

    def _enable(self):
        """Only what makes a difference now can be changed."""
        sliding = self.cmb_lids.currentData() == "slide"
        self.cmb_bottom.setEnabled(sliding)
        self.spn_chamfer.setEnabled(sliding and not self.cmb_bottom.currentData())
        self.spn_open.setEnabled(self.chk_light.isChecked() or any(c.get("hole") for t in self.plan["trays"] for c in t["cells"]))

    def show_result(self, found, weight, parts, plates):
        bags = [t["name"] for t in self.plan["trays"] if t.get("bag")]
        self.lbl_weight.setText(f"<b>{parts} parts, about {weight:.0f} g of PLA</b> on {plates} build plate{'s' * (plates != 1)}."
                                + (f"<br>In flat bags on top of the trays: {', '.join(bags)}." if bags else "")
                                if parts else "No trays yet.")
        self.lst_checks.blockSignals(True)
        self.lst_checks.clear()
        for c in found:
            item = QListWidgetItem({"error": "⛔ ", "warning": "⚠ ", "note": "ℹ "}[c.level] + c.text)
            item.setData(Qt.ItemDataRole.UserRole, c.places[0] if c.places else -1)
            self.lst_checks.addItem(item)
        if not any(c.level != "note" for c in found) and parts:
            item = QListWidgetItem("✅ Everything fits.")
            item.setData(Qt.ItemDataRole.UserRole, -1)
            self.lst_checks.addItem(item)
        self.lst_checks.blockSignals(False)
        ok = bool(parts) and not any(c.level == "error" for c in found)
        self.btn_export.setEnabled(ok)
        self.btn_put.setEnabled(bool(parts))
