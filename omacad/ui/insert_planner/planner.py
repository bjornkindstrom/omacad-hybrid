"""The window of the game insert guide: questions to the left, the box in 3D and from above to the right."""
import json
import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QSlider, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from omacad import applog
from omacad.hybrid_paths import DATA_DIR
from omacad.model.game_insert import boards, design, heaps, pack, rescue, solids, tokens
from omacad.model.game_insert import plan as P
from omacad.model.game_insert.recipes import Games, Recipes, Shapes
from omacad.ui.expr_spin import ExprDoubleSpinBox
from omacad.ui.insert_planner import guide
from omacad.ui.insert_planner.board import DesignBoard
from omacad.ui.insert_planner.box_view import BoxView
from omacad.ui.insert_planner.design_page import DesignPage
from omacad.ui.insert_planner.map_view import MapView
from omacad.ui.insert_planner.start_page import StartPage
from omacad.ui.insert_planner.trays_page import TraysPage
from omacad.ui.settings import get_settings
from omacad.ui.viewport.build_plate_mixin import printer_bed

DRAFT = DATA_DIR / "game_insert_draft.json"
PAUSE, WRITING = 250, 1500  # ms before the box is drawn again: after a number or a choice, and while a text is written

SIZES = (("As small as they can be", 0), ("Fill the box", 1), ("Fill 1/2 of the height", 2), ("Fill 1/3 of the height", 3))     # trays on top of each other


def _begun(plan: dict) -> bool:
    """True when there is something in it to go on with, if only the size of the box."""
    return not _same(plan, P.single_plan() if plan.get("single") else P.default_plan())


def _told(plan: dict) -> str:
    return plan["name"] + (" (one tray)" if plan.get("single") else "")


def _same(a: dict, b: dict) -> bool:
    """True when two plans make the same insert. Where the trays stand counts only when that was chosen by hand."""
    def core(plan):
        skip = {"bed", "split", "version", "auto", "recipe"} | ({"places"} if plan.get("auto", True) else set())
        return json.dumps({k: v for k, v in plan.items() if k not in skip and v not in ([], "", None)}, sort_keys=True)
    return core(a) == core(b)


class InsertPlanner(QDialog):
    def __init__(self, doc, parent=None, group_id=None, draft=DRAFT):
        super().__init__(parent)
        self.doc, self.group_id = doc, group_id
        self.home = Path(draft or DRAFT)                    # the draft of a game; that of a single tray, and what is saved, lie beside it
        self.recipes = Recipes(self.home.with_name("game_insert_trays"))
        self.games = Games(self.home.with_name("game_insert_games"))
        self.shapes = Shapes(self.home.with_name("game_insert_shapes"))
        self._designed = False
        self.advanced = bool(get_settings().get("insert_advanced", False))
        self.auto = True                                    # arranged again after every change, until a tray is moved by hand
        self.plan = self._first_plan()
        self.use_printer()
        self.placed, self.parts, self.found, self.problem = [], [], [], None
        self.setWindowTitle("Game Insert")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1240, 860)
        split = QSplitter(Qt.Orientation.Horizontal)
        lay = QVBoxLayout(self)
        lay.addWidget(split)
        split.addWidget(self._build_guide())
        split.addWidget(self._build_box())
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([440, 800])
        self.show_edge = False                              # turn the view at the next drawing
        self._before_close_up = None                        # how the view was shown before the page with tokens
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)
        self._undo, self._redo, self._now = [], [], json.dumps(self.plan)
        for keys, slot in ((QKeySequence.StandardKey.Undo, self.undo), (QKeySequence.StandardKey.Redo, self.redo)):
            QShortcut(QKeySequence(keys), self, slot)
        if self.plan["places"]:
            self.set_auto(self.plan.get("auto", True))
        self.go(self.pages.index(self.contents_page) if self.group_id else 0)
        self.refresh()

    def _first_plan(self, single=False) -> dict:
        if self.group_id:
            return P.renew(self.doc.game_insert_plan(self.group_id))
        return self._drafted(single) or (P.single_plan() if single else P.default_plan())

    def _drafted(self, single: bool):
        """The game or the single tray that was being made, or None."""
        path = self._draft_of(single)
        try:
            if path.is_file():
                plan = {**P.default_plan(), "tokens": "own", "version": 1, **json.loads(path.read_text(encoding="utf-8"))}
                P.renew(plan)
                P.checks(plan)
                return plan
        except Exception as exc:                            # an unreadable draft must not stop the tool
            applog.log("ERROR", f"Game insert draft could not be read: {exc}")
        return None

    def _draft_of(self, single: bool) -> Path:
        """The file for a game or for a single tray: neither writes over the other."""
        return self.home.with_name(f"{self.home.stem}_tray.json") if single else self.home

    @property
    def single(self) -> bool:
        return bool(self.plan.get("single"))

    @property
    def saved(self) -> Recipes:
        """Where the insert is saved by name."""
        return self.recipes if self.single else self.games

    @property
    def contents_page(self):
        return self.single_page if self.single else self.trays_page

    # ---- go on with something, or start anew ------------------------------------------------------------------------
    def current(self) -> tuple:
        """(kind, key) of what is open now, as in `kept`."""
        return ("model", self.group_id) if self.group_id else ("draft", "tray" if self.single else "game")

    def kept(self) -> list:
        """[(kind, key, text)] of all that one can go on with: in this model, being made, and saved by name."""
        out, models = [], [(g["id"], self.doc.game_insert_plan(g["id"])) for g in self.doc.object_groups if self.doc.is_game_insert_group(g["id"])]
        out += [("model", gid, f"{_told(plan)}\nin this model") for gid, plan in models]
        for key in ("game", "tray"):
            plan = self._drafted(key == "tray")
            if plan and _begun(plan) and not any(_same(plan, other) for _gid, other in models):
                out.append(("draft", key, f"{_told(plan)}\nwhat you did last, not in this model"))
        for kind, where in (("saved game", self.games), ("saved tray", self.recipes)):
            out += [(kind, name, f"{name}\n{kind}") for name in where.names()]
        return out

    def go_on(self, which: tuple):
        """Opens one of `kept`, where its contents are changed."""
        kind, key = which
        if self.timer.isActive():
            self.refresh()
        if which == self.current():
            self.go(self.pages.index(self.contents_page))
            return
        where = {"saved game": self.games, "saved tray": self.recipes}.get(kind)
        try:
            plan = where.load(key) if where else P.renew(self.doc.game_insert_plan(key)) if kind == "model" else self._drafted(key == "tray")
        except Exception as exc:                            # a file that was changed or damaged must not stop the tool
            applog.log("ERROR", f"Game insert {key} could not be opened: {exc!r}")
            QMessageBox.warning(self, "Game Insert", f"“{key}” could not be opened: {exc}")
            return
        self._open(plan, key if kind == "model" else None, keep_draft=kind.startswith("saved"))
        self.go(self.pages.index(self.contents_page))

    def start(self, what: str):
        """A new game, a new tray, or the example."""
        if self.timer.isActive():
            self.refresh()
        self._open({"game": P.default_plan, "tray": P.single_plan, "example": P.el_dorado}[what](), None)
        self.go(self.pages.index(self.single_page if self.single else self.box_page))

    def _open(self, plan: dict, group_id, keep_draft=True):
        """Another insert in the window. What was there is saved first, when it would be lost."""
        lost = [self.plan] if self.group_id else []
        if keep_draft:                                      # the draft's file will be written over
            lost.append(self._drafted(bool(plan.get("single"))))
        names = [self._keep(p) for p in lost if p]
        self.group_id = group_id
        self.replace_plan(plan, plan.get("auto", True))
        self._undo.clear()                                  # those steps belong to the other one
        self._redo.clear()
        self._now = json.dumps(self.plan)
        if any(names):
            self.lbl_status.setText(f"What you were working on is saved as {' and '.join(f'“{n}”' for n in names if n)}, under Go on with.")

    def _keep(self, plan: dict) -> str:
        """Saves a plan under a free name, unless it is empty or lies somewhere already. Returns the name."""
        where = self.recipes if plan.get("single") else self.games
        there = [self.doc.game_insert_plan(g["id"]) for g in self.doc.object_groups if self.doc.is_game_insert_group(g["id"])]
        for name in where.names():
            try:
                there.append(where.load(name))
            except Exception as exc:                        # damaged: it is not the same
                applog.log("ERROR", f"Saved insert {name} could not be read: {exc!r}")
        if not _begun(plan) or any(_same(plan, other) for other in there):
            return ""
        name = where.free_name(plan.get("recipe") or plan["name"])
        try:
            where.save(name, {**plan, "recipe": name})
        except OSError as exc:
            QMessageBox.warning(self, "Game Insert", f"“{name}” could not be saved: {exc}")
            return ""
        return name

    def use_printer(self):
        """The plan is for the printer in the settings, also one made for another."""
        self.plan["bed"], self.plan["split"] = printer_bed(), bool(get_settings().get("split_to_printer", True))

    # ---- the window -------------------------------------------------------------------------------------------------
    def _build_guide(self) -> QWidget:
        self.start_page, self.finish, self.designer = StartPage(self), guide.FinishPage(self), DesignPage(self)
        self.box_page, self.trays_page, self.single_page = guide.BoxPage(self), TraysPage(self), guide.SinglePage(self)
        self.pages = [self.start_page, self.box_page, self.trays_page, self.single_page, self.designer, self.finish]
        side = QWidget()
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 0, 0, 0)
        self.cmb_step = QComboBox()
        self.cmb_step.setToolTip("Go to any step")
        self.stack = QStackedWidget()
        for page in self.pages:
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.Shape.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            area.setWidget(page)
            self.stack.addWidget(area)
            page.changed.connect(self.design_changed if page is self.designer else self.changed)
            if isinstance(page, guide.TokensPage):
                page.edge_chosen.connect(self._edge_chosen)
            if isinstance(page, guide.ContentsPage):
                page.entry_chosen.connect(self.show_tray)
        self.cmb_step.activated.connect(lambda i: self.go(self.cmb_step.itemData(i)))
        self.trays_page.turned.connect(lambda: self.go(self.stack.currentIndex()))
        self.start_page.start.connect(self.start)
        self.start_page.go_on.connect(self.go_on)
        self.start_page.remove.connect(self.remove_recipe)
        self.finish.save.connect(self.save_recipe)
        self.finish.chosen.connect(self.select)
        self.finish.put.connect(self.put_in_model)
        self.finish.export.connect(self.export)
        self.btn_back, self.btn_next = self._button("← Back", self.back), self._button("Next →", self.next)
        self.btn_next.setDefault(True)
        row = QHBoxLayout()
        self.btn_advanced = self._button("", lambda: self.show_advanced(not self.advanced))
        self.btn_advanced.setToolTip("Settings that Omacad otherwise chooses, and a step where you design the trays yourself. What you have "
                                     "changed is always shown")
        row.addWidget(self.btn_back)
        row.addStretch(1)
        row.addWidget(self.btn_advanced)
        row.addStretch(1)
        row.addWidget(self.btn_next)
        lay.addWidget(self.cmb_step)
        lay.addWidget(self.stack, 1)
        lay.addLayout(row)
        side.setMinimumWidth(435)
        return side

    def _build_box(self) -> QWidget:
        self.view, self.map = BoxView(), MapView()
        self.map.edited.connect(self.moved_by_hand)
        self.map.selected.connect(self.clicked)
        self.sld_lift = QSlider(Qt.Orientation.Horizontal)
        self.sld_lift.setRange(0, 100)
        self.sld_lift.setAccessibleName("Lift apart")
        self.sld_lift.valueChanged.connect(lambda _v: self.draw())
        self.chk_lids, self.chk_filled = QCheckBox("Lids"), QCheckBox("Contents")
        self.chk_boards = QCheckBox("Boards")
        self.chk_boards.setToolTip("Shows the boards, mats and rules: see-through on top of the trays, solid among them")
        self.chk_boards.setChecked(True)
        self.chk_boards.toggled.connect(lambda _on: self.draw())
        self.chk_only = QCheckBox("Only this tray")
        self.chk_only.setToolTip("Shows the chosen tray by itself, larger")
        self.chk_only.toggled.connect(lambda _on: self.draw())
        self.chk_plate = QCheckBox("Build plate")
        self.chk_plate.setToolTip("Shades the printer's plate under the chosen tray. Choose the printer in the last step")
        self.chk_plate.setChecked(bool(get_settings().get("build_plate", False)))
        self.chk_plate.toggled.connect(self.plate_chosen)
        for c in (self.chk_lids, self.chk_filled):
            c.setChecked(True)
            c.toggled.connect(lambda _on: self.draw())
        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        self.btn_ways = self._button("Ways to make it fit…", self.show_ways)
        self.btn_ways.setToolTip("Tries what can be left out or made simpler, and shows what does fit")
        self.btn_ways.hide()
        top = QWidget()
        lay = QVBoxLayout(top)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view, 1)
        lay.addLayout(self._line(QLabel("Lift apart:"), self.sld_lift, self.chk_lids, self.chk_filled, self.chk_boards, self.chk_only, self.chk_plate))
        lay.addWidget(self.lbl_status)
        self.lbl_size, self.cmb_size = QLabel("Trays:"), QComboBox()
        for text, share in SIZES:
            self.cmb_size.addItem(text, share)
        self.cmb_size.setAccessibleName("Size of the trays")
        self.cmb_size.setToolTip("Small trays leave room for more, and low piles lie on the floor. Trays that fill the box hold everything still "
                                 "when it stands on its side, with low piles on shelves up under the lid. Trays of 1/2 or 1/3 of the height leave room for more "
                                 "trays on top; one whose contents are too high takes two parts or more")
        self.cmb_size.activated.connect(lambda _i: self.size_chosen())
        lay.addLayout(self._line(self.btn_ways, None, self.lbl_size, self.cmb_size))

        self.cmb_level = QComboBox()
        self.cmb_level.activated.connect(self.map.set_level)
        self.chk_auto = QCheckBox("Arrange by itself")
        self.chk_auto.setToolTip("Finds the arrangement with the least plastic after every change. Turns off when you move a tray")
        self.chk_auto.setChecked(True)
        self.chk_auto.toggled.connect(self.auto_toggled)
        self.btn_turn = self._button("Turn", self.map.turn)
        self.btn_up = self._button("Layer up", lambda: self.change_level(1))
        self.btn_down = self._button("Layer down", lambda: self.change_level(-1))
        self.lbl_tray = QLabel("")
        self.spn = {}
        for key, name in (("w", "Length"), ("d", "Width"), ("h", "Height")):
            spin = ExprDoubleSpinBox()
            spin.setRange(5, 900)
            spin.setDecimals(1)
            spin.setSuffix(" mm")
            spin.setKeyboardTracking(False)
            spin.setAccessibleName(f"Tray {name.lower()}")
            spin.setToolTip(f"{name} of the chosen tray, outside" + (" and with its lid" if key == "h" else ""))
            spin.valueChanged.connect(lambda v, k=key: self.size_typed(k, v))
            self.spn[key] = spin
        bottom = QWidget()
        lay = QVBoxLayout(bottom)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lbl_level = QLabel("From above:")
        lay.addLayout(self._line(self.lbl_level, self.cmb_level, None, self.chk_auto))
        lay.addWidget(self.map, 1)
        lay.addLayout(self._line(self.lbl_tray, None, *self.spn.values()))
        lay.addLayout(self._line(self.btn_turn, self.btn_up, self.btn_down, None))
        both = QSplitter(Qt.Orientation.Vertical)
        both.addWidget(top)
        self.board = DesignBoard()
        self.board.edited.connect(self.design_edited)
        self.board.selected.connect(self.board_chosen)
        self.board.told.connect(self.designer.tell)
        self.below = QStackedWidget()                       # the plan of the box, or the board with all trays
        self.below.addWidget(bottom)
        self.below.addWidget(self.board)
        both.addWidget(self.below)
        both.setSizes([430, 400])
        return both

    def _button(self, text, slot) -> QPushButton:
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: slot())
        return b

    @staticmethod
    def _line(*widgets) -> QHBoxLayout:
        row = QHBoxLayout()
        for w in widgets:
            row.addStretch(1) if w is None else row.addWidget(w)
        return row

    # ---- steps ------------------------------------------------------------------------------------------------------
    def steps(self) -> list:
        """The pages to go through: designing the trays only with the advanced settings, or when that was done."""
        other = (self.box_page, self.trays_page) if self.single else (self.single_page,)
        mine = [p for p in self.pages if p not in other]
        return [i for i, p in enumerate(self.pages) if p is self.page or p in mine and (p is not self.designer or self.advanced or p.is_changed())]

    def _list_steps(self):
        steps = self.steps()
        if [self.cmb_step.itemData(n) for n in range(self.cmb_step.count())] != steps:      # else the list may be open
            self.cmb_step.clear()
            for n, i in enumerate(steps):
                self.cmb_step.addItem(f"{n + 1} of {len(steps)}:  {self.pages[i].title}", i)
        self.cmb_step.setCurrentIndex(steps.index(self.stack.currentIndex()))
        self.btn_back.setEnabled(self.stack.currentIndex() != steps[0])
        self.btn_next.setEnabled(self.stack.currentIndex() != steps[-1])

    def show_advanced(self, on: bool):
        self.advanced = on
        get_settings().set("insert_advanced", on)
        if not on and self.page is self.designer and not self.designer.is_changed():
            self.go(len(self.pages) - 1)
        self.page.tune()
        self._list_steps()
        self._tune()

    def _tune(self):
        """What is shown around the box: with the advanced settings all of it, otherwise what is needed or was changed."""
        more = self.advanced
        self.btn_advanced.setText("Hide advanced settings" if more else "Show advanced settings")
        one = self.single                                   # no box around it: nothing to arrange, and no layers
        self.below.setVisible(not one or self.page is self.designer)
        for w in (self.lbl_size, self.cmb_size):
            w.setVisible(not one)
        self.chk_boards.setVisible(not one and (more or not self.chk_boards.isChecked()))
        self.chk_only.setVisible(more or self.chk_only.isChecked() and self._before_close_up is None)
        self.chk_plate.setVisible(more or self.chk_plate.isChecked())
        self.chk_auto.setVisible(more or not self.auto)
        for w in (self.lbl_level, self.cmb_level):
            w.setVisible(more or self.cmb_level.count() > 1)
        for w in (self.btn_turn, self.btn_up, self.btn_down):
            w.setVisible(more)
        self._show_tray_fields()

    def go(self, index: int):
        index = max(0, min(index, len(self.pages) - 1))
        self.stack.setCurrentIndex(index)
        designing = self.pages[index] is self.designer
        self.below.setCurrentIndex(int(designing))
        if designing and self.board.tray() is None:
            place = self.map.place()
            tray = place["tray"] if place else next((s.tray["id"] for s in self.board.sheets), "")
            self.board.select(tray)
            self.show_tray(tray)
        self.pages[index].load()
        if self._close_up():
            self._show_tray_fields()
            self.draw()
        self._list_steps()
        self._tune()
        self._name_next()

    def _close_up(self) -> bool:
        """While tokens are measured, their tray is shown alone and open; after that the view is as it was. True: draw it."""
        entry = self.page.entry if isinstance(self.page, guide.TokensPage) else None
        boxes = (self.chk_only, self.chk_lids, self.chk_filled)
        if (entry is not None) == (self._before_close_up is not None):
            wish = None
        elif entry is not None:
            self._before_close_up, wish = tuple(c.isChecked() for c in boxes), (True, False, self.chk_filled.isChecked())
        else:
            wish, self._before_close_up = self._before_close_up, None
        for c, on in zip(boxes, wish or ()):
            c.blockSignals(True)
            c.setChecked(on)
            c.blockSignals(False)
        if entry is not None:                               # the places may be new
            self.map.set_current(next((a.index for a in self.placed if a.tray["id"] == entry[0]["id"]), -1))
            self.cmb_level.setCurrentIndex(self.map.level)
        return entry is not None or wish is not None

    def _name_next(self):
        self.btn_next.setText(self.page.next_text())

    def _step_by(self, by: int):
        steps = self.steps()
        self.go(steps[max(0, min(steps.index(self.stack.currentIndex()) + by, len(steps) - 1))])

    def next(self):
        if not self.page.leave():
            self._step_by(1)

    def back(self):
        if self.page is self.start_page or not self.page.leave():
            self._step_by(-1)

    @property
    def page(self):
        return self.pages[self.stack.currentIndex()]

    # ---- changes ----------------------------------------------------------------------------------------------------
    def changed(self):
        """Something was typed in the guide: the box follows after a short pause."""
        self._name_next()
        self._soon()

    def design_changed(self):
        self._designed = True
        self._soon()

    def _soon(self):
        """Draws the box again after a short pause. While a text is written it waits until that is done: Enter, another field, or
        a longer pause."""
        field = self.focusWidget()
        if not isinstance(field, QLineEdit) or not field.isModified():
            self.timer.start(PAUSE)
            return
        if not field.property("waits"):
            field.setProperty("waits", True)
            field.editingFinished.connect(self._written)
        self.timer.start(WRITING)

    def _written(self):
        if self.timer.isActive():
            self.timer.start(0)

    def design_edited(self):
        self._designed = True
        self.refresh()

    def board_chosen(self, tray_id: str, _key: str):
        self.show_tray(tray_id)
        self.designer.load()

    def set_auto(self, on: bool):
        self.auto = on
        self.chk_auto.blockSignals(True)
        self.chk_auto.setChecked(on)
        self.chk_auto.blockSignals(False)

    def size_chosen(self):
        share = self.cmb_size.currentData()
        self.plan["compact"] = share == 0
        self.plan["share"] = max(1, share)
        self.set_auto(True)
        self.refresh()

    def auto_toggled(self, on: bool):
        self.auto = on
        self.refresh()

    def moved_by_hand(self):
        self.set_auto(False)
        self.refresh()

    def refresh(self):
        """Arranges (when it does that by itself), checks and builds the plan as it is now, and remembers it."""
        self.timer.stop()
        if isinstance(self.focusWidget(), QLineEdit):
            self.focusWidget().setModified(False)           # what is written there is in the box now
        self.problem = None
        boards.measure(self.plan)                           # the box may have another size now
        if any(t["cells"] for t in self.plan["trays"]):
            tokens.lay_out(self.plan)
            if self.auto:
                self.problem = pack.arrange(self.plan)
            elif self._designed:                            # what was placed by hand stays there
                design.fit_places(self.plan)
        else:
            self.plan["trays"], self.plan["places"] = [], []
        if self.single and self.plan["trays"]:
            self.plan["name"] = self.plan["trays"][0]["name"]
        self._designed = False
        self.plan["auto"] = self.auto
        now = json.dumps(self.plan)
        if now != self._now:
            self._undo.append(self._now)
            self._redo.clear()
            self._now = now
            self._save_draft(now)
        self._show()

    def _save_draft(self, text):
        if self.group_id:                                   # an insert in the model keeps its own plan
            return
        draft = self._draft_of(self.single)
        try:
            draft.parent.mkdir(parents=True, exist_ok=True)
            draft.write_text(text, encoding="utf-8")
        except OSError as exc:
            applog.log("ERROR", f"Game insert draft could not be saved: {exc}")

    def _show(self):
        self.placed = P.settle(self.plan)
        self.found = P.checks(self.plan, self.placed)
        if self.problem:
            self.found.insert(0, P.Check("error", self.problem))
        self.parts = solids.build(self.plan, self.placed)
        weight = solids.grams(self.parts)
        bad = {i for c in self.found if c.level == "error" for i in c.places}
        self.map.show_plan(self.plan, self.placed, bad)
        self.cmb_level.clear()
        for i in range(self.map.levels()):
            self.cmb_level.addItem(f"Layer {i + 1}" + (" (bottom)" if i == 0 else ""))
        self.cmb_level.setCurrentIndex(self.map.level)
        self.finish.show_result(self.found, weight, len(self.parts), len(solids.on_plates(self.parts, P.bed(self.plan))))
        self.cmb_size.setCurrentIndex(max(0, self.cmb_size.findData(0 if self.plan.get("compact") else P.share(self.plan))))
        w, d, h = P.free_room(self.plan, self.placed)
        room = f"  Free: {w:.0f} × {d:.0f} × {h:.0f} mm." if self.parts and min(w, d) > 15 else ""
        wrong = [c for c in self.found if c.level != "note"]
        worst = wrong[0] if wrong else None
        if self.single:
            a = self.placed[0] if self.placed else None
            room = f"  {a.place['w']:.0f} × {a.place['d']:.0f} × {a.place['h']:.0f} mm outside." if a and len(self.placed) == 1 else ""
        flat = any(c.level == "note" and "flat" in c.text for c in self.found)                 # low trays, with air above them
        more = f"  (+{len(wrong) - 1} more in the last step)" if len(wrong) > 1 else ""
        self.lbl_status.setText((("⛔ " if worst.level == "error" else "⚠ ") + worst.text + more + room) if worst else
                                f"✅ Ready to print. About {weight:.0f} g.{room}" if self.parts and self.single else
                                f"✅ Everything fits{'. Store the box lying flat' if flat else ' and lies still'}. About {weight:.0f} g.{room}" if self.parts else
                                f"The tray{'s show' if not self.single else ' shows'} here as soon as you add contents.")
        self.btn_ways.setVisible(bool(self.problem))
        self._name_next()
        if self.page is self.box_page:
            self.page.boards.show_lying()
        if isinstance(self.page, guide.ContentsPage):
            self.page.show_marks()
            self.page.show_air()
        self.board.show_plan(self.plan)
        if self.page is self.designer:
            place = self.map.place()
            if self.board.tray_id and (place is None or place["tray"] != self.board.tray_id):   # the places are new
                self.map.current = next((a.index for a in self.placed if a.tray["id"] == self.board.tray_id), -1)
            self.designer.load()
        self._close_up()
        self._list_steps()
        self._tune()
        self.draw()
        if self.show_edge:
            self.show_edge = False
            self._turn_to_edge()

    def _edge_chosen(self):
        """What lies in the tray would hide the edge."""
        self.show_edge = True
        self.chk_filled.blockSignals(True)
        self.chk_filled.setChecked(False)
        self.chk_filled.blockSignals(False)

    def _turn_to_edge(self):
        """The view from the other side of the tray, over the wall there: the edge in the bottom of the heap that is chosen is seen."""
        entry = getattr(self.page, "entry", None)
        a = next((a for a in self.placed if entry and a.tray is entry[0]), None)
        part = next((p for p in self.parts if a and p.place == a.index and not p.is_lid), None)
        if part is None:
            return
        size = tuple(a.place[k] for k in "wdh")
        well = next((x for x in P.wells(self.plan, a.tray, *size) or () if a.tray["cells"][x.cell] is entry[1]), None)
        found = heaps.slopes(self.plan, a.tray, well, *size) if well else []
        if found:
            x, y = {"front": (0, -1), "back": (0, 1), "left": (-1, 0), "right": (1, 0)}[found[0].side]
            self.view.turn_to((y, -x) if part.turned else (-x, -y))        # a turned tray stands a quarter turn on

    def draw(self):
        self.view.show_insert(self.plan, self.placed, self.parts, self.sld_lift.value() / 100.0, self.chk_lids.isChecked(),
                              self.chk_filled.isChecked(), self.map.current, self.chk_only.isChecked(), self.chk_boards.isChecked())

    def plate_chosen(self, on: bool):
        get_settings().set("build_plate", on)               # the same as View > Build Plate
        self.view.fit()

    def replace_plan(self, plan, auto=True):
        self.plan = plan
        self.use_printer()
        self.set_auto(auto)
        self.map.current = -1
        self.page.load()
        self.refresh()

    # ---- kept by name -----------------------------------------------------------------------------------------------
    def save_recipe(self, name: str):
        self.refresh()
        name = name.strip()
        if not name or not self.plan["trays"]:
            return
        self.plan["recipe"] = name                          # saved again under the same name
        try:
            self.saved.save(name, self.plan)
        except OSError as exc:
            QMessageBox.warning(self, "Game Insert", f"It could not be saved: {exc}")
            return
        self.refresh()
        self.finish.name_save()
        self.lbl_status.setText(f"✅ Saved as “{name}”. Open it again under Go on with, in the first step.")

    def remove_recipe(self, which: tuple):
        kind, name = which
        if QMessageBox.question(self, "Game Insert", f"Remove the {kind} “{name}”? This cannot be undone.") != QMessageBox.StandardButton.Yes:
            return
        try:
            (self.games if kind == "saved game" else self.recipes).remove(name)
        except (OSError, KeyError) as exc:
            QMessageBox.warning(self, "Game Insert", f"“{name}” could not be removed: {exc}")
        self.start_page.load()

    # ---- the chosen tray --------------------------------------------------------------------------------------------
    def select(self, index: int):
        self.map.set_current(index)
        self.cmb_level.setCurrentIndex(self.map.level)
        self._show_tray_fields()
        self.draw()

    def clicked(self, index: int):
        """A tray in the picture of the box from above."""
        self.select(index)
        if self.page is self.trays_page and self.map.place():
            self.trays_page.point_at(self.map.place()["tray"])

    def show_tray(self, tray_id: str):
        """The contents chosen in the guide light up in the box."""
        self.select(next((a.index for a in self.placed if a.tray["id"] == tray_id), -1))

    def _show_tray_fields(self):
        place = self.map.place()
        me = next((a for a in self.placed if a.index == self.map.current), None)
        self.lbl_tray.setText(me.label if me else "Click a tray to change it" if self.advanced else "Drag a tray to move it")
        for w in (self.btn_turn, self.btn_up, *self.spn.values()):
            w.setEnabled(me is not None)
        self.btn_down.setEnabled(me is not None and place["level"] > 0)
        for key, spin in self.spn.items():
            spin.setVisible(me is not None and self.advanced)
            spin.blockSignals(True)
            spin.setValue(place[key] if me else spin.minimum())
            spin.blockSignals(False)

    def size_typed(self, key: str, value: float):
        place = self.map.place()
        if place is not None and abs(place[key] - value) > 0.04:
            place[key] = round(value, 2)
            self.moved_by_hand()

    def change_level(self, by: int):
        place = self.map.place()
        if place is None or place["level"] + by < 0:
            return
        place["level"] += by
        used = sorted({p["level"] for p in self.plan["places"]})        # no empty layers
        for p in self.plan["places"]:
            p["level"] = used.index(p["level"])
        self.map.level = place["level"]
        self.moved_by_hand()

    # ---- when it does not fit ---------------------------------------------------------------------------------------
    def ways_menu(self) -> QMenu:
        menu = QMenu(self)
        self.setCursor(Qt.CursorShape.WaitCursor)
        try:
            found = rescue.ways(self.plan)
        finally:
            self.unsetCursor()
        for way in found:
            menu.addAction(f"{way.text}  (about {way.grams:.0f} g)").triggered.connect(lambda _=False, w=way: self.replace_plan(w.plan))
        return menu

    def show_ways(self):
        if self.timer.isActive():
            self.refresh()
        menu = self.ways_menu()
        if menu.isEmpty():
            self.lbl_status.setText(f"⛔ {rescue.no_way(self.plan)}")
        else:
            menu.exec(self.btn_ways.mapToGlobal(self.btn_ways.rect().bottomLeft()))

    # ---- undo -------------------------------------------------------------------------------------------------------
    def _step(self, take, give):
        if self.timer.isActive():
            self.refresh()
        if not take:
            return
        give.append(self._now)
        self._now = take.pop()
        self.plan = json.loads(self._now)
        self.use_printer()
        self.set_auto(self.plan.get("auto", True))
        self.problem = None
        self._save_draft(self._now)
        self.page.load()
        self._show()

    def undo(self):
        self._step(self._undo, self._redo)

    def redo(self):
        self._step(self._redo, self._undo)

    # ---- out of the window ------------------------------------------------------------------------------------------
    def put_in_model(self, layout: str):
        self.refresh()
        drafted = not self.group_id
        try:
            self.group_id = self.doc.put_game_insert(self.plan, layout, self.group_id)
        except ValueError as exc:
            QMessageBox.warning(self, "Game Insert", str(exc))
            return
        if drafted and self.single:                         # it is in the model now, and is changed there: the next one starts empty
            self._draft_of(True).unlink(missing_ok=True)
        self.accept()

    def export(self):
        self.refresh()
        folder = QFileDialog.getExistingDirectory(self, "Folder for the build plates")
        if folder:
            self.export_to(folder)

    def export_to(self, folder) -> list:
        from omacad.model.game_insert.group import export_plates
        stem = re.sub(r'[<>:"/\\|?*\s]+', " ", self.plan["name"]).strip(" .") or "Game insert"      # Windows too
        try:
            files = export_plates(self.plan, folder, stem)
        except OSError as exc:
            QMessageBox.warning(self, "Game Insert", f"The plates could not be saved: {exc}")
            return []
        self.lbl_status.setText(f"✅ Saved {len(files)} build plate{'s' * (len(files) != 1)} in {folder}")
        return files

    def done(self, result):
        if self.timer.isActive():
            self.refresh()
        super().done(result)
