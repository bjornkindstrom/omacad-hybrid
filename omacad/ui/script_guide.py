"""A script's own window (`GUIDE`): one step at a time beside the model, like the guide of Game Insert."""
import json
from pathlib import Path

import numpy as np
from PySide6.QtCore import QByteArray, QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QScrollArea, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from omacad import applog
from omacad.hybrid_paths import DATA_DIR
from omacad.model import print_estimate
from omacad.model.game_insert.recipes import Kept
from omacad.scripting.guide import applies, steps_of
from omacad.scripting.loader import resolve_values
from omacad.scripting.runner import ScriptRunError, preview_run, run_script
from omacad.ui.insert_planner import fit_menu
from omacad.ui.insert_planner.guide import text_label
from omacad.ui.insert_planner.pictures import H, W, Pen
from omacad.ui.script_pictures import PictureChoice
from omacad.ui.scripts_ui import ScriptParamsDialog, _plain
from omacad.ui.settings import get_settings
from omacad.ui.turn_view import TurnView

KEPT = DATA_DIR / "script_setups"
USUAL = (-60.0, 42.0)       # where the finished thing is seen from: azimuth, elevation
PLAIN = (0.52, 0.66, 0.84)      # a body without a colour of its own
PAUSE, WRITING, SLOW = 200, 1200, 1200      # ms before the model is made again: after a number, while a text is written, at most


class Setups(Kept):
    """What a script was filled in with: {"values", "name"}."""
    NAME, WHAT = "setup", "script"


class StepPicture(QWidget):
    """A step's drawing: its shapes, and an arrow for each size; the one being typed is lit up."""

    def __init__(self, picture: dict):
        super().__init__()
        self.picture, self.active, self.values = picture, "", {}
        self.setMinimumSize(330, 182)

    def show_sizes(self, active: str, values: dict):
        self.active, self.values = active, values
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = min(self.width() / W, self.height() / H)
        p.translate((self.width() - W * k) / 2, (self.height() - H * k) / 2)
        p.scale(k, k)
        pen = Pen(p, self.active, self.values)
        line = pen.fg.name()
        body = "".join(f'<path d="{path}" fill="{fill or "none"}" stroke="{line}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>'
                       for path, fill in self.picture["shapes"])
        QSvgRenderer(QByteArray(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {H:g}">{body}</svg>'.encode())).render(p, QRectF(0, 0, W, H))
        for size in sorted(self.picture["sizes"], key=lambda s: s["param"] == self.active):      # the lit one on top
            pen.size(QPointF(*size["from"]), QPointF(*size["to"]), size["param"], size["label"])
        p.end()


class ScriptView(TurnView):
    """What the script makes, with the sizes of the step (`ctx.dimension`) on it."""

    def __init__(self, guide):
        super().__init__("Script preview")
        self.script_overlay, self._fitted = guide, None     # the guide says which sizes to draw

    def show_result(self, parts: list):
        self.clear()
        for i, (solid, color) in enumerate(parts):
            self.add(f"Part {i + 1}", solid, color or PLAIN)
        self.doc.notify_changed()
        if parts:
            boxes = np.array([s.bounding_box() for s, _ in parts])
            low, high = boxes[:, :3].min(axis=0), boxes[:, 3:].max(axis=0)
            size = float(np.linalg.norm(high - low)) or 1.0
            was = self._fitted                              # the view stays while the change is small
            if was is None or not 0.8 < size / was[0] < 1.25 or np.linalg.norm((low + high) / 2 - was[1]) > 0.2 * size:
                self._fitted = size, (low + high) / 2
                self.fit()
        self.update()

    def look_from(self, side):
        """Turns to the side a step is about, seen a little from above."""
        x, y, z = np.asarray(side, dtype=float) / np.linalg.norm(side)
        if np.hypot(x, y) > 0.01:
            self.azimuth = float(np.degrees(np.arctan2(x, -y)))
        self.elevation = float(np.clip(np.degrees(np.arcsin(z)), 20.0, 89.0)) if z >= 0 else float(np.degrees(np.arcsin(z)))
        self.update()

    def paintGL(self):
        super().paintGL()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._label_rects = []
        self.draw_model_dimensions(painter)
        painter.end()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        hit = self.model_dimension_at(event.position().x(), event.position().y())
        if hit is not None:
            self.script_overlay.type_dimension(hit[1])


class StepPage(QWidget):
    """One step of the script: its text, picture and settings."""

    def __init__(self, guide, step: dict):
        super().__init__()
        self.guide, self.step, self.title = guide, step, step["title"]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 8, 4)
        lay.addWidget(text_label(_escaped(self.title), 4))
        if step["text"]:
            lay.addWidget(text_label(_escaped(step["text"])))
        self.picture = None
        if step["picture"]:
            self.picture = StepPicture(step["picture"])
            lay.addWidget(self.picture, 1)
        self.form = QFormLayout()
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        lay.addLayout(self.form)
        self.shown = []                                     # the parameters that can be seen now
        for name in step["params"] + step["more"]:
            self._add(name)
        lay.addStretch(1)

    def _add(self, name: str):
        guide = self.guide
        p = guide.params[name]
        pictures = guide.info.pictures.get(name)
        if p.type == "choice" and isinstance(pictures, dict) and pictures:
            w = PictureChoice(p.title, p.choices, pictures, guide.values[name])
            w.changed.connect(lambda: guide.typed(name))
            self.form.addRow(w)
        else:
            w = ScriptParamsDialog._field(p, guide.values[name])
            if p.type == "float" and p.decimals is None and all(abs(v * 100 - round(v * 100)) < 1e-6 for v in (p.default, p.step or 1.0, guide.values[name])):
                w.setDecimals(2)
            label = QLabel(_plain(p.title + (f" ({p.unit})" if p.unit and p.type in ("float", "int") else "")))
            label.setToolTip(p.help)
            label.setBuddy(w)
            self.form.addRow(label, w)
            sig = (w.toggled if isinstance(w, QCheckBox) else w.currentIndexChanged if isinstance(w, QComboBox)
                   else w.textChanged if isinstance(w, QLineEdit) else w.valueChanged)
            sig.connect(lambda *_: guide.typed(name))
            w.installEventFilter(guide)
        w.setProperty("param", name)
        w.setToolTip(p.help)
        w.setAccessibleName(p.title)
        guide.fields[name] = w

    def tune(self, values: dict, more: bool):
        """Shows what matters with these values. A setting for advanced users is also shown when it was changed."""
        self.shown = []
        for name in self.step["params"] + self.step["more"]:
            p = self.guide.params[name]
            wanted = name in self.step["params"] or more or values[name] != p.coerce(p.default) or name in self.guide.kept_open
            on = wanted and applies(self.step["only"].get(name, {}), values)
            if on:
                self.shown.append(name)
                if name in self.step["more"]:
                    self.guide.kept_open.add(name)          # it does not vanish under the pointer when it is set back
            self.form.setRowVisible(self.guide.fields[name], on)


class StartPage(QWidget):
    title = "What do you want to make?"

    def __init__(self, guide):
        super().__init__()
        self.guide = guide
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 8, 4)
        lay.addWidget(text_label(_escaped(guide.info.name), 4))
        if guide.info.description:
            lay.addWidget(text_label(_escaped(guide.info.description)))
        image = QPixmap(str(guide.info.image_path)) if guide.info.image_path else QPixmap()
        if not image.isNull():
            label = QLabel()
            label.setPixmap(image.scaled(390, 200, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(label)
        self.going_on = QWidget()
        box = QVBoxLayout(self.going_on)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(QLabel("Go on with:"))
        self.lst = QListWidget()
        self.lst.setMaximumHeight(170)
        self.lst.setAccessibleName("Go on with")
        self.lst.itemDoubleClicked.connect(lambda _item: guide.go_on())
        self.lst.currentRowChanged.connect(lambda _row: self._enable())
        box.addWidget(self.lst)
        row = QHBoxLayout()
        self.btn_go_on = _button("Go on", "Opens it with all its settings, to change them (or double-click it)", guide.go_on)
        self.btn_remove = _button("Remove", "Only for those you have saved", guide.remove_setup)
        row.addWidget(self.btn_go_on, 1)
        row.addWidget(self.btn_remove)
        box.addLayout(row)
        lay.addWidget(self.going_on)
        lay.addWidget(QLabel("Start a new one:"))
        grid = QGridLayout()
        self.new_buttons = [_button("＋ With the usual settings", "", lambda: guide.start({}))]
        self.new_buttons += [_button(f"＋ {_plain(p['label'])}", p.get("help", ""), lambda v=p["values"]: guide.start(v)) for p in guide.info.presets]
        ScriptParamsDialog._pack_buttons(grid, self.new_buttons)
        lay.addLayout(grid)
        lay.addStretch(1)
        self.btn_panel = _button("All settings in one panel…", "Without steps, beside the model you have open", guide.to_panel)
        lay.addWidget(self.btn_panel, 0, Qt.AlignmentFlag.AlignLeft)

    def chosen(self):
        item = self.lst.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _enable(self):
        self.btn_remove.setEnabled(bool(self.chosen()) and self.chosen()[0] == "saved")

    def fill(self):
        self.lst.clear()
        for one in self.guide.kept():
            item = QListWidgetItem(one[2])
            item.setData(Qt.ItemDataRole.UserRole, one)
            self.lst.addItem(item)
        self.lst.setCurrentRow(0 if self.lst.count() else -1)
        self.going_on.setVisible(self.lst.count() > 0)
        self._enable()


class FinishPage(QWidget):
    title = "Finish"
    renamed = Signal()

    def __init__(self, guide, name: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 8, 4)
        lay.addWidget(text_label(self.title, 4))
        self.edt_name = QLineEdit(name)
        self.edt_name.setPlaceholderText(guide.info.default_name)
        self.edt_name.textEdited.connect(lambda _t: self.renamed.emit())
        form = QFormLayout()
        form.addRow("Name", self.edt_name)
        lay.addLayout(form)
        self.lbl_made = text_label("")
        lay.addWidget(self.lbl_made)
        self.btn_put = _button("Put in the model", "One step that Ctrl+Z takes back", guide.put)
        self.btn_put.setMinimumHeight(44)
        lay.addWidget(self.btn_put)
        self.btn_new = _button("Put in as a new one", "The one that is there already stays as it is", lambda: guide.put(new=True))
        lay.addWidget(self.btn_new)
        self.btn_print = _button("Print or save as 3MF…", "Without putting it in the model", guide.show_print_menu)
        lay.addWidget(self.btn_print)
        self.btn_save = _button("", "Keeps the settings under this name, to go on with or to use again", guide.save_setup)
        lay.addWidget(self.btn_save)
        self.lbl_saved = text_label("")
        lay.addWidget(self.lbl_saved)
        lay.addStretch(1)


def _escaped(text: str) -> str:
    """Plain text for a label that also shows rich text."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")


def _button(text, tip, slot) -> QPushButton:
    b = QPushButton(text)
    b.setToolTip(tip)
    b.setAutoDefault(False)
    b.clicked.connect(lambda _=False: slot())
    return b


class ScriptGuide(QDialog):
    """exec() is 1 when it should be put in the model: then `values`, `name()`, `last_changed` and `group_id` (the one to change, or
    None) say how. `wants_panel`: all the settings were asked for in the ordinary panel instead."""

    def __init__(self, info, values: dict, name: str = "", parent=None, doc=None, folder=KEPT, last=None):
        super().__init__(parent)
        self.info, self.doc, self.last = info, doc, last    # `last`: what the script made the last time, or None
        self.params = {p.name: p for p in info.params}
        self.values = resolve_values(info.params, values)
        self.fields, self.kept_open = {}, set()
        self.group_id, self.last_changed, self.wants_panel, self.problem = None, None, False, ""
        self.more = bool(get_settings().get("script_guide_more", False))
        self.active, self.result_, self.parts, self._loading, self._begun = "", None, [], False, False
        self.setups = Setups(Path(folder) / info.path.stem)
        self.draft = Path(folder) / f"{info.path.stem}.draft.json"
        self.setWindowTitle(info.name)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1180, 800)
        split = QSplitter(Qt.Orientation.Horizontal)
        QVBoxLayout(self).addWidget(split)
        split.addWidget(self._build_steps(name))
        split.addWidget(self._build_view())
        split.setStretchFactor(1, 1)
        split.setSizes([440, 740])
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)
        self._undo, self._redo, self._now = [], [], dict(self.values)
        for keys, slot in ((QKeySequence.StandardKey.Undo, self.undo), (QKeySequence.StandardKey.Redo, self.redo)):
            QShortcut(QKeySequence(keys), self, slot)
        self.start_page.fill()
        self.go(0)
        self.refresh()

    # ---- the window -------------------------------------------------------------------------------------------------
    def _build_steps(self, name: str) -> QWidget:
        self.start_page, self.finish = StartPage(self), FinishPage(self, name or self.info.default_name)
        self.pages = [self.start_page, *(StepPage(self, s) for s in steps_of(self.info)), self.finish]
        self.finish.renamed.connect(self._renamed)
        side = QWidget()
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 0, 0, 0)
        self.cmb_step = QComboBox()
        self.cmb_step.setToolTip("Go to any step")
        self.cmb_step.setAccessibleName("Step")
        self.cmb_step.activated.connect(lambda i: self.go(self.cmb_step.itemData(i)))
        self.stack = QStackedWidget()
        for page in self.pages:
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.Shape.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            area.setWidget(page)
            self.stack.addWidget(area)
        self.btn_back, self.btn_next = _button("← Back", "", lambda: self._step_by(-1)), _button("Next →", "", self.next)
        self.btn_next.setDefault(True)
        self.btn_more = _button("", "Settings that seldom need to be changed. What you have changed is always shown", lambda: self.show_more(not self.more))
        row = QHBoxLayout()
        for w in (self.btn_back, None, self.btn_more, None, self.btn_next):
            row.addStretch(1) if w is None else row.addWidget(w)
        lay.addWidget(self.cmb_step)
        lay.addWidget(self.stack, 1)
        lay.addLayout(row)
        side.setMinimumWidth(435)
        return side

    def _build_view(self) -> QWidget:
        self.view = ScriptView(self)
        self.lbl_status = text_label("")
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view, 1)
        self.lbl_status.setContentsMargins(8, 2, 8, 2)
        lay.addWidget(self.lbl_status)
        return box

    @property
    def page(self):
        return self.pages[self.stack.currentIndex()]

    def steps(self) -> list:
        """The numbers of the pages that matter with the values as they are."""
        return [i for i, p in enumerate(self.pages) if not isinstance(p, StepPage) or p is self.page
                or p.shown and applies(p.step["when"], self.values)]

    def _tune(self):
        for page in self.pages[1:-1]:
            page.tune(self.values, self.more)
        self.btn_more.setVisible(isinstance(self.page, StepPage) and bool(self.page.step["more"]))
        self.btn_more.setText("Hide advanced settings" if self.more else "Show advanced settings")
        steps, here = self.steps(), self.stack.currentIndex()
        if [self.cmb_step.itemData(n) for n in range(self.cmb_step.count())] != steps:
            self.cmb_step.clear()
            for n, i in enumerate(steps):
                self.cmb_step.addItem(f"{n + 1} of {len(steps)}:  {self.pages[i].title}", i)
        self.cmb_step.setCurrentIndex(steps.index(here))
        self.btn_back.setEnabled(here != steps[0])
        self.btn_next.setVisible(here != steps[-1])
        self.btn_next.setText("Go on →" if here == 0 and self.start_page.chosen() else "Start →" if here == 0 else "Next →")
        self._light()

    def _light(self):
        """The size being typed is lit up in the picture and on the model."""
        page = self.page
        if isinstance(page, StepPage) and page.picture is not None:
            page.picture.show_sizes(self.active, self.values)
        self.view._hover_model_dim = ("script", self.active) if self.active else None
        self.view.update()

    def show_more(self, on: bool):
        self.more = on
        get_settings().set("script_guide_more", on)
        self.kept_open.clear()
        self._tune()

    def go(self, index: int):
        self.stack.setCurrentIndex(index)
        self.active = ""
        self._tune()
        page = self.page
        if isinstance(page, StepPage):
            if page.step["view_from"]:
                self.view.look_from(page.step["view_from"])
            if page.shown and not isinstance(self.fields[page.shown[0]], PictureChoice):
                self.fields[page.shown[0]].setFocus()       # type straight away
        elif page is self.finish:
            self.view.azimuth, self.view.elevation = USUAL      # not from the side the last step was about
            self._tell()

    def _step_by(self, by: int):
        steps = self.steps()
        self.go(steps[max(0, min(steps.index(self.stack.currentIndex()) + by, len(steps) - 1))])

    def next(self):
        if self.page is self.start_page and not self._begun:
            self.go_on() if self.start_page.chosen() else self.start({})
        else:
            self._step_by(1)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.FocusIn and obj.property("param"):
            self.active = obj.property("param")
            self._light()
        return super().eventFilter(obj, event)

    # ---- sizes on the model: what `Viewport3D.script_overlay` is asked ------------------------------------------------
    def dimensions(self) -> list:
        if self.result_ is None or self.problem:
            return []
        shown = self.page.shown if isinstance(self.page, StepPage) else None if self.page is self.finish else []
        return [d for d in self.result_.dimensions if d.centre is not None and (shown is None or d.key in shown)]

    def keep_in_place(self):
        pass

    def type_dimension(self, name: str):
        """A size on the model was clicked: its field."""
        i = next((i for i, p in enumerate(self.pages) if isinstance(p, StepPage) and name in p.shown), None)
        if i is not None:
            if self.pages[i] is not self.page:
                self.go(i)
            self.fields[name].setFocus()
            if hasattr(self.fields[name], "selectAll"):
                self.fields[name].selectAll()

    # ---- what to go on with -------------------------------------------------------------------------------------------
    def _read_draft(self):
        try:
            if self.draft.is_file():
                got = json.loads(self.draft.read_text(encoding="utf-8"))
                return {"values": dict(got["values"]), "name": str(got["name"])}
        except (OSError, ValueError, KeyError, TypeError) as exc:   # an unreadable draft must not stop the tool
            applog.log("ERROR", f"Script draft {self.draft.name} could not be read: {exc!r}")
        return None

    def kept(self) -> list:
        """[(kind, key, what the list says)]"""
        out, draft = [], self._read_draft()
        if draft:
            out.append(("draft", "", f"{draft['name']}: where you were"))
        if self.last and (not draft or resolve_values(self.info.params, self.last["values"]) != resolve_values(self.info.params, draft["values"])):
            out.append(("last", "", f"{self.last['name']}: made last time"))
        for group in self.doc.object_groups if self.doc is not None else ():
            path = group.get("script_path")
            if group.get("kind") == "script" and path and Path(path).resolve() == self.info.path.resolve():
                out.append(("model", group["id"], f"{group.get('script_name') or group['name']}: in the model, to change it there"))
        return out + [("saved", name, f"{name}: saved") for name in self.setups.names()]

    def go_on(self):
        one = self.start_page.chosen()
        if not one:
            return
        kind, key, _text = one
        try:
            if kind == "model":
                group = next(g for g in self.doc.object_groups if g["id"] == key)
                got = {"values": group.get("params") or {}, "name": group.get("script_name") or group["name"]}
            else:
                got = self._read_draft() if kind == "draft" else self.last if kind == "last" else self.setups.load(key)
            values, name = dict(got["values"]), str(got["name"])
        except Exception as exc:
            applog.log("ERROR", f"Script setup {key or kind} could not be opened: {exc!r}")
            self.lbl_status.setText(f"⚠ It could not be opened: {exc}")
            return
        self._open(values, name, key if kind == "model" else None)

    def start(self, values: dict):
        """A new one, with a preset's values."""
        self._open(values, self.info.default_name, None)

    def _open(self, values: dict, name: str, group_id):
        self.group_id, self._begun = group_id, True
        self.finish.edt_name.setText(name)
        self.last_changed = None
        self.kept_open.clear()
        self.set_values(resolve_values(self.info.params, values))
        self.refresh()
        steps = self.steps()
        self.go(steps[min(1, len(steps) - 1)])

    def remove_setup(self):
        one = self.start_page.chosen()
        if one and one[0] == "saved":
            self.setups.remove(one[1])
            self.start_page.fill()
            self._tune()

    def save_setup(self):
        name = self.name()
        try:
            self.setups.save(name, {"values": self.values, "name": name})
        except OSError as exc:
            self.finish.lbl_saved.setText(f"⚠ It could not be saved: {exc}")
            return
        self.start_page.fill()
        self._renamed()
        self.finish.lbl_saved.setText(f"“{_escaped(name)}” is saved. It is in the first step the next time you open this.")

    # ---- changes --------------------------------------------------------------------------------------------------------
    def read(self, name: str):
        w = self.fields[name]
        return (w.isChecked() if isinstance(w, QCheckBox) else w.currentData() if isinstance(w, QComboBox)
                else w.text() if isinstance(w, QLineEdit) else w.value())

    def set_values(self, values: dict):
        """Puts values in the fields without starting a preview."""
        self._loading = True
        for name, value in values.items():
            if name in self.fields:
                self.values[name] = value = self.params[name].coerce(value)
                w = self.fields[name]
                w.set_value(value) if isinstance(w, PictureChoice) else ScriptParamsDialog.show_value(w, value)
        self._loading = False

    def typed(self, name: str):
        if self._loading:
            return
        self.values[name], self.last_changed = self.read(name), name
        self._begun = True
        self._tune()
        took = self.result_.seconds * 1000 if self.result_ is not None else 0
        self.timer.start(WRITING if self.params[name].type == "str" else int(min(max(PAUSE, took), SLOW)))

    def refresh(self):
        """Makes the model again on a document of its own; the last one that worked stays in the view after an error."""
        self.timer.stop()
        self.problem = ""
        try:
            solid, res = preview_run(self.info.path, self.values, self.name(), changed=self.last_changed)
            if res.adjusted:
                self.set_values(res.adjusted)
            self.result_ = res
            self.parts = res.colored or ([(solid, None)] if solid is not None else [])
            if not self.parts:
                self.problem = "The script makes nothing with these values."
        except ScriptRunError as exc:
            self.problem = exc.result.error
        except Exception as exc:                            # never let a preview close the window
            applog.log("ERROR", f"Script preview: {exc!r}")
            self.problem = str(exc)
        if self.values != self._now:
            self._undo.append(self._now)
            del self._undo[:-200]
            self._redo.clear()
            self._now = dict(self.values)
        if self._begun:
            self._save_draft()
        if not self.problem:
            self.view.show_result(self.parts)
        self._tell()
        self._tune()

    def _tell(self):
        lines = []
        if self.problem:
            lines.append(f"⚠ {_escaped(self.problem)}")
        elif self.result_ is not None and self.result_.bounds is not None:
            low, high = self.result_.bounds
            size = " × ".join(f"{v:.1f}" for v in high - low)
            lines.append(f"{size} mm, {print_estimate.describe([s for s, _ in self.parts])}")
            lines += [f"⚠ {_escaped(n)}" for n in self.result_.notes] + [_escaped(m) for m in self.result_.messages[-4:]]
        self.lbl_status.setText("<br>".join(lines))
        ok = not self.problem
        self.finish.lbl_made.setText("" if ok else "⚠ Go back and correct what is said under the picture first.")
        for b in (self.finish.btn_put, self.finish.btn_new, self.finish.btn_print):
            b.setEnabled(ok)
        self.finish.btn_put.setText("Change it in the model" if self.group_id else "Put in the model")
        self.finish.btn_new.setVisible(self.group_id is not None)
        self._renamed()

    def _renamed(self):
        self.finish.btn_save.setText("Replace the saved one with this name" if self.setups.match(self.name()) else "Save the settings under this name")
        self.finish.lbl_saved.setText("")

    def _save_draft(self):
        try:
            self.draft.parent.mkdir(parents=True, exist_ok=True)
            new = self.draft.with_suffix(".new")            # never half a file
            new.write_text(json.dumps({"values": self.values, "name": self.name()}), encoding="utf-8")
            new.replace(self.draft)
        except (OSError, TypeError) as exc:
            applog.log("ERROR", f"Script draft could not be saved: {exc!r}")

    def _settle(self):
        """What was typed last is in the model and the draft."""
        if self.timer.isActive():
            self.refresh()

    def undo(self):
        self._settle()
        self._take(self._undo, self._redo)

    def redo(self):
        self._settle()
        self._take(self._redo, self._undo)

    def _take(self, take: list, give: list):
        if not take:
            return
        give.append(self._now)
        self._now = take.pop()
        self.last_changed = None
        self.set_values(self._now)
        self.values, kept = dict(self._now), (list(self._undo), list(self._redo))
        self.refresh()
        self._undo, self._redo = kept                       # also when the script adjusted something again

    # ---- the end --------------------------------------------------------------------------------------------------------
    def name(self) -> str:
        return self.finish.edt_name.text().strip() or self.info.default_name

    def put(self, new=False):
        self._settle()
        if self.problem:
            return
        if new:
            self.group_id = None
        self._save_draft()
        self.accept()

    def to_panel(self):
        self._settle()
        self.wants_panel = True
        self.reject()

    def done(self, result):
        self._settle()                                      # also when it is closed right after a change
        super().done(result)

    def save_3mf(self, path, slots=False):
        """The finished parts, not the coarser ones of the preview, in a file."""
        from omacad.io.exporter import Exporter
        from omacad.model.document import Document
        path, doc = Path(path), Document()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            run_script(doc, self.info.path, self.values, name=self.name(), changed=self.last_changed)
        except ScriptRunError as exc:
            raise OSError(exc.result.error) from exc
        if not Exporter.export_all_to_3mf(doc, str(path), slots=slots):
            raise OSError("the 3MF file could not be written")
        return path

    def print_menu(self):
        return fit_menu.menu_for(self, (self.info.name, self.name(), self.save_3mf))

    def show_print_menu(self):
        self._settle()
        if not self.problem:
            fit_menu.show_below(self.print_menu(), self.finish.btn_print)
