"""A script's settings in the 3D view while its panel is open: a small bar at the bottom with the few that matter most (QUICK)
and a button for each part of the model (`ctx.part`), and the sizes the script draws on the model (`ctx.dimension`).
The panel's fields stay the source of truth."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QLabel, QLineEdit, QMenu, QToolButton, QVBoxLayout,
                               QWidget)

from omacad.ui import theme
from omacad.ui.context_bar import ContextBar
from omacad.ui.script_pictures import PictureChoice, picture_icon
from omacad.ui.settings import get_settings

BOTTOM_PX = 78               # below the bar: the navigation bar and a line for the status text
EDGE_PX = 8
PART_PX = 30                 # a part's picture in the bar
SAME_SIDE = 0.98             # cosine: a side that moves less than this as the values change is the same one
PART = "part/"               # its button's name: this and its label


def _plain(text: str) -> str:
    return text.replace("&", "&&")


def _short_titles(params) -> list:
    """The titles without what they all begin with ("House: Roof", "House: Tiles")."""
    titles = [p.title for p in params]
    starts = {t.split(": ", 1)[0] if ": " in t else None for t in titles}
    if len(starts) == 1 and None not in starts:
        titles = [t.split(": ", 1)[1] for t in titles]
    return titles


def _unit(side) -> np.ndarray:
    side = np.asarray(side, dtype=float)
    return side / np.linalg.norm(side)


def _number(value) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


class ValuePopup(QFrame):
    """One or more settings where they belong, above a button of the bar or at the side of the view: the same fields as
    in the panel, but with pictures for the choices that have them and sliders for numbers. Enter, Esc or a click elsewhere closes it; a value counts at once."""

    def __init__(self, overlay, title: str, params, values, without=None):
        super().__init__(overlay.view)
        from omacad.ui.numeric_slider import add_numeric_sliders
        self.overlay, self.names, self.without = overlay, [p.name for p in params], without or {}
        self.setObjectName("ScriptValuePopup")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        theme.style(self, """
            QFrame#ScriptValuePopup { background-color: rgba(30, 34, 40, 240); border: 1px solid #4B5563; border-radius: 6px; }
            QLabel, QCheckBox { color: #E0E3E7; background: transparent; }
            QToolButton { border: 1px solid transparent; border-radius: 4px; padding: 3px; color: #E0E3E7; background: transparent; }
            QToolButton:hover, QToolButton:focus { border-color: #E26D28; }
            QToolButton:checked { background-color: #4B5563; border-color: #E26D28; }
        """, """
            QFrame#ScriptValuePopup { background-color: @surface; border: 1px solid @border; border-radius: 6px; }
            QLabel, QCheckBox { color: @text; background: transparent; }
            QToolButton { border: 1px solid transparent; border-radius: 4px; padding: 3px; color: @text; background: transparent; }
            QToolButton:hover, QToolButton:focus { border-color: @accent; }
            QToolButton:checked { background-color: @selection; border-color: @accent; }
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        heading = QLabel(_plain(title))
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        lay.addWidget(heading)
        self.fields = {}
        pictures = overlay.dlg.info.pictures
        for p, name in zip(params, _short_titles(params)):
            if p.type == "choice" and p.name in pictures:
                field = self.fields[p.name] = PictureChoice(name, self._choices(p, values[p.name]), pictures[p.name], values[p.name], self)
                field.caption.setToolTip(p.help)
                field.changed.connect(lambda name=p.name: overlay.edit(name, self.value(name)))
                lay.addWidget(field)
                continue
            field = self.fields[p.name] = overlay.dlg._field(
                replace(p, choices=self._choices(p, values[p.name])) if p.type == "choice" else p, values[p.name])
            field.setToolTip(p.help)
            if isinstance(field, QCheckBox):
                field.setText(_plain(name))
                if p.name in pictures:
                    field.setIcon(picture_icon(pictures[p.name], PART_PX))
                    field.setIconSize(QSize(PART_PX, PART_PX))
                changed = field.toggled
            else:
                if len(params) > 1:
                    lay.addWidget(QLabel(_plain(name)))
                field.setMinimumWidth(200)
                if p.unit and hasattr(field, "setSuffix"):
                    field.setSuffix(f" {p.unit}")
                changed = (field.textChanged if isinstance(field, QLineEdit) else
                           field.currentIndexChanged if isinstance(field, QComboBox) else field.valueChanged)
            changed.connect(lambda *_, name=p.name: overlay.edit(name, self.value(name)))
            lay.addWidget(field)
        add_numeric_sliders(self)
        QApplication.instance().installEventFilter(self)
        self.adjustSize()

    def _choices(self, p, value) -> list:
        """Those that make a difference, and the one made."""
        return [c for c in p.choices if c == value or c not in self.without.get(p.name, ())]

    def value(self, name: str):
        w = self.fields[name]
        return (w.value() if isinstance(w, PictureChoice) else w.isChecked() if isinstance(w, QCheckBox) else w.currentData() if isinstance(w, QComboBox) else
                w.text() if isinstance(w, QLineEdit) else w.value())

    def follow(self, values) -> None:
        """The panel or the script itself changed something."""
        for name, w in self.fields.items():
            if self.value(name) != values[name]:
                if isinstance(w, PictureChoice):
                    w.set_value(values[name])
                else:
                    self.overlay.dlg.show_value(w, values[name])

    def mousePressEvent(self, event):
        event.accept()                          # a click on the frame or a label must not pass through to the 3D view

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget):
            if not self._inside(obj) and obj is not self.overlay._open_button():
                self.overlay.close_popup()
            return False
        if event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and event.key() in (
                Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                obj is self or isinstance(obj, QWidget) and self.isAncestorOf(obj)):    # not a choice's open list
            event.accept()                      # before the window's Esc, which would close the whole script
            if event.type() == QEvent.Type.KeyPress:
                for w in self.fields.values():
                    if hasattr(w, "interpretText"):
                        w.interpretText()
                self.overlay.close_popup()
                self.overlay.view.setFocus()
            return True
        return super().eventFilter(obj, event)

    def _inside(self, obj) -> bool:
        w = obj if isinstance(obj, QWidget) else None
        while w is not None and w is not self:      # also inside a choice's open list, a window of its own
            w = w.parentWidget()
        return w is self

    def take_focus(self) -> None:
        first = next(iter(self.fields.values()))
        if isinstance(first, PictureChoice):
            first.take_focus()
            return
        first.setFocus()
        if hasattr(first, "selectAll"):
            first.selectAll()


class ScriptOverlay(ContextBar):
    def __init__(self, view, dlg):
        super().__init__(view)
        self.dlg = dlg
        self.params = {p.name: p for p in dlg.info.params}
        self.popup = None
        self._result = None            # the last preview that worked
        self._sizes = []
        self._parts = {}               # what parts() gave last
        self._open_part = None         # the part whose settings are open
        self._side = None              # the script's view_from the view was last turned to
        self._spot = None              # what keep_in_place last placed the bar by
        view.script_overlay = self
        dlg.changed.connect(self.refresh)

    def close_overlay(self) -> None:
        self.close_popup()
        if self.view.script_overlay is self:
            self.view.script_overlay = None
            self.view.model_badges = []
        self.hide()
        self.deleteLater()

    # ---- what is shown --------------------------------------------------------------------------------------
    def show_result(self, result) -> None:
        """A new live preview (None: the script stopped; the bar stays so that the value can be changed back)."""
        self._sizes = result.dimensions if result is not None else []
        if result is not None and result.bounds is not None:
            self._result = result
            if result.view_from is not None and (self._side is None or np.dot(_unit(result.view_from), self._side) < SAME_SIDE):
                self._side = _unit(result.view_from)
                self.view.turn_to(result.view_from)     # another house, say: changes there would be out of sight
        self.refresh()

    def dimensions(self) -> list:
        """The script's sizes with the values the panel has now."""
        if not get_settings().get("model_dimensions", True):
            return []
        values = self.dlg.values()
        return [replace(d, value=float(values[d.key])) for d in self._sizes if d.centre is not None]

    def items(self) -> list:
        """The QUICK settings to show: those the script asked for in this run, without the ones hidden in the panel."""
        hidden = set(self.dlg.layout_data["hidden"])
        wanted = self._result.toolbar if self._result is not None else None
        by_name = {q["param"]: q for q in self.dlg.info.quick if q["param"] not in hidden}
        return [by_name[n] for n in (by_name if wanted is None else dict.fromkeys(wanted)) if n in by_name]

    def parts(self) -> dict:
        """{part: (its settings, choices to leave out)}, without the settings hidden in the panel."""
        hidden = set(self.dlg.layout_data["hidden"])
        parts = self._result.parts if self._result is not None else []
        left = {part.label: ([n for n in part.names if n not in hidden], part.without) for part in parts}
        return {label: part for label, part in left.items() if part[0]}

    def refresh(self) -> None:
        items, self._parts = self.items(), self.parts()
        if self._open_part in self._parts and self._parts[self._open_part] != (self.popup.names, self.popup.without):
            self._refill_part()                 # e.g. a tower was chosen, and now it can have stairs
        if self.popup is not None:
            self.popup.follow(self.dlg.values())
        if self._result is None or not (items or self._parts) or not get_settings().get("solid_context_bar", True):
            self.close_popup()
            self.hide()
            return
        kinds = (*(q["param"] for q in items), *(PART + label for label in self._parts))
        if kinds != self.kinds:
            if self._open_part not in self._parts:
                self.close_popup()              # its button goes away
            self._rebuild(items)
            self.kinds = kinds
        values = self.dlg.values()
        for q in items:
            self._show_value(q, values)
        if self.popup is not None:
            self.adjustSize()                   # a longer number; the place is kept
        self._spot = None
        self.keep_in_place()

    def _show_value(self, q, values) -> None:
        p, value = self.params[q["param"]], values[q["param"]]
        btn = self.buttons()[p.name]
        label = q["label"].replace("&", "&&")
        tip = f"<b>{p.title}</b>" + (f": {value}" if p.type in ("choice", "str") else "") + (f"<br>{p.help}" if p.help else "")
        if q["step"]:
            label = f"{label} {value}" + (f" / {values[q['of']]}" if q["of"] else "")
        elif p.type == "bool":
            btn.setChecked(bool(value))
        elif p.type in ("float", "int"):
            label = f"{label} {_number(value)}"
        btn.setText(label if p.type == "bool" else f"{label} ▾")
        btn.setToolTip(tip)

    def _rebuild(self, items) -> None:
        """The setting with arrows (which house, say) first, then the parts, then the rest, which gives way first."""
        self._clear()
        items = sorted(items, key=lambda q: not q["step"]) if self._parts else items
        steps = sum(q["step"] for q in items)
        for i, q in enumerate(items):
            if i == steps:
                self._add_parts()
            name, p = q["param"], self.params[q["param"]]
            if q["step"]:
                self._text_button(f"{name}:previous", "◀", lambda q=q: self.step(q, -1), f"{q['label']}: previous")
            btn = self._text_button(name, "", lambda name=name: self.open_setting(name))
            if p.type == "bool":
                btn.setCheckable(True)
            if q["step"]:
                self._text_button(f"{name}:next", "▶", lambda q=q: self.step(q, 1), f"{q['label']}: next")

        if steps == len(items):
            self._add_parts()

    def _add_parts(self) -> None:
        for label, (names, _without) in self._parts.items():
            btn = self._text_button(PART + label, _plain(label), lambda label=label: self.open_part(label),
                                    ", ".join(_short_titles([self.params[n] for n in names])))
            btn.setCheckable(True)
            btn.setChecked(label == self._open_part)
            picture = self.dlg.info.pictures.get(label)
            if isinstance(picture, str):
                btn.setIcon(picture_icon(picture, PART_PX))
                btn.setIconSize(QSize(PART_PX, PART_PX))
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

    def _text_button(self, name, text, slot, tip="") -> QToolButton:
        self._add(name, QIcon(), tip, slot)
        btn = self.row.itemAt(self.row.count() - 1).widget()
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        btn.setText(text)
        return btn

    def _room(self) -> tuple:
        """(left, right) of the view between the browser and the side panel."""
        view = self.view
        left, right = EDGE_PX, view.width() - EDGE_PX
        browser, panel = getattr(view, "left_panel", None), getattr(view.window(), "inspector", None)
        if browser is not None and browser.isVisible():
            left = browser.geometry().right() + EDGE_PX
        if panel is not None and panel.isVisible() and panel.parent() is view:
            right = panel.x() - EDGE_PX
        return left, right

    def _fit(self) -> None:
        """Buttons that don't fit between the panels are left out from the end (they are in the side panel too)."""
        left, right = self._room()
        settings = {}                           # an int with arrows is one setting of three buttons
        for name, btn in self.buttons().items():
            settings.setdefault(name.split(":")[0], []).append(btn)
        for btn in self.buttons().values():
            btn.setVisible(True)
        self.row.invalidate()
        for name in reversed(list(settings)[1:]):
            if self.row.sizeHint().width() <= right - left:
                break
            for btn in settings[name]:
                btn.setVisible(False)
            self.row.invalidate()
        self.adjustSize()

    # ---- where it is ----------------------------------------------------------------------------------------
    def _anchor(self):
        """View pixels: the point the script chose, else the top of the whole preview. The settings open away from it."""
        view, result = self.view, self._result
        if result.toolbar_at is not None:
            at = view.world_to_screen(np.asarray(result.toolbar_at, dtype=float))
            return None if at is None else (float(at[0]), float(at[1]))
        lo, hi = result.bounds
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        spots = [s for s in (view.world_to_screen(c) for c in corners) if s is not None]
        if not spots:
            return None
        spots = np.asarray(spots, dtype=float)[:, :2]
        return float((spots[:, 0].min() + spots[:, 0].max()) / 2), float(spots[:, 1].min())

    def keep_in_place(self) -> None:
        """Called whenever the view is drawn: the bar is at the bottom of the view, clear of the model, and moves only
        when the view or the panels change size, once the drawing is done. It stays put while a value is being set."""
        if self._result is None or self.popup is not None or not self.kinds:
            return
        spot = (self.view.width(), self.view.height(), *self._room())
        if spot != self._spot:
            self._spot = spot
            QTimer.singleShot(0, self, self._move_to_spot)

    def _move_to_spot(self) -> None:
        if self._spot is None or self.view.script_overlay is not self or not get_settings().get("solid_context_bar", True):
            self.hide()
            return
        self._fit()                             # the panels may have been moved or resized
        width, height, left, right = self._spot
        w = self.width()
        self.move(int(min(max((width - w) / 2, left), max(left, right - w))),
                  int(max(height - BOTTOM_PX - self.height(), EDGE_PX)))
        self.show()
        self.raise_()

    # ---- changing values ------------------------------------------------------------------------------------
    def edit(self, name: str, value) -> None:
        if self.dlg.values()[name] != value:
            self.dlg.edit_value(name, value)

    def step(self, q, by: int) -> None:
        """Previous or next, round from the last to the first."""
        self.close_popup()
        p, values = self.params[q["param"]], self.dlg.values()
        low = int(p.min) if p.min is not None else 1
        high = int(values[q["of"]]) if q["of"] else int(p.max) if p.max is not None else None
        value = int(values[p.name]) + by
        if high is not None:
            value = low if value > high else high if value < low else value
        self.edit(p.name, max(low, value))

    def open_setting(self, name: str) -> None:
        """A yes/no setting changes at once, a choice opens its list and anything else its field."""
        p, value = self.params[name], self.dlg.values()[name]
        again = self.popup is not None and self._open_part is None and self.popup.names == [name]
        self.close_popup()
        if p.type == "bool":
            self.edit(name, not value)
        elif p.type == "choice" and name not in self.dlg.info.pictures:
            menu, at = self._choices(p, value), self._above(name)
            at.setY(at.y() - menu.sizeHint().height())
            menu.popup(self.view.mapToGlobal(at))
        elif not again:
            at = self._above(name)
            self._open_popup(ValuePopup(self, p.title, [p], {name: value}), at.x(), at.y())

    def open_part(self, label: str) -> None:
        """The settings of a part, at the side of the view with the most room beside the model, so that what changes
        stays in sight; a second click closes them."""
        again = self._open_part == label
        self.close_popup()
        if again:
            self.buttons()[PART + label].setChecked(False)
            return
        side = next((p.view_from for p in self._result.parts if p.label == label), None) or self._result.view_from
        if side is not None:
            self.view.turn_to(side)
        popup = self._part_popup(label)
        left, right = self._room()
        anchor = self._anchor()
        middle = anchor[0] if anchor is not None else self.geometry().center().x()
        x = self._far_left(popup) if middle - left > right - middle else right - popup.width()
        bar = self.geometry()
        beside = x + popup.width() < bar.left() or x > bar.right()
        self._open_popup(popup, x, bar.bottom() + 1 if beside else bar.top() - 4)       # as low as it can be
        self._open_part = label
        self.buttons()[PART + label].setChecked(True)

    def _far_left(self, popup) -> int:
        """The left edge for a popup: of the view itself when there is room below the browser."""
        browser = getattr(self.view, "left_panel", None)
        top = self.y() - 4 - popup.height()
        if browser is not None and browser.isVisible() and browser.geometry().bottom() + EDGE_PX < top:
            return EDGE_PX
        return self._room()[0]

    def _part_popup(self, label: str) -> ValuePopup:
        names, without = self._parts[label]
        return ValuePopup(self, label, [self.params[n] for n in names], self.dlg.values(), without)

    def _refill_part(self) -> None:
        """Other settings in the open part: a new popup in the same place."""
        label, old = self._open_part, self.popup.geometry()
        self.close_popup()
        popup = self._part_popup(label)
        x = max(old.x(), self._far_left(popup)) if old.x() <= self._room()[0] else old.right() + 1 - popup.width()
        self._open_popup(popup, x, old.bottom() + 1)
        self._open_part = label
        if PART + label in self.buttons():
            self.buttons()[PART + label].setChecked(True)

    def _open_popup(self, popup, x: float, bottom: float) -> None:
        """Shows it from `x`, ending at `bottom`."""
        self.popup = popup
        left, right = self._far_left(popup), self._room()[1]
        popup.move(int(min(max(x, left), max(left, right - popup.width()))), int(max(bottom - popup.height(), EDGE_PX)))
        popup.show()
        popup.raise_()
        popup.take_focus()

    def _above(self, name: str):
        """View pixels: where something that belongs to a button ends."""
        btn = self.buttons()[name]
        at = btn.mapTo(self.view, btn.rect().topLeft())
        at.setY(self.y() - 4)
        return at

    def _choices(self, p, value) -> QMenu:
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        for choice in p.choices:
            act = QAction(str(choice).replace("&", "&&"), menu)
            act.setCheckable(True)
            act.setChecked(choice == value)
            act.triggered.connect(lambda _=False, c=choice: self.edit(p.name, c))
            menu.addAction(act)
        return menu

    def _open_button(self):
        """The button in the bar that opened the popup, if any (clicking it again closes the popup there)."""
        if self._open_part is not None:
            return self.buttons().get(PART + self._open_part)
        if self.popup is not None and len(self.popup.names) == 1:
            return self.buttons().get(self.popup.names[0])
        return None

    def close_popup(self) -> None:
        popup, self.popup = self.popup, None
        label, self._open_part = self._open_part, None
        if popup is not None:
            btn = self.buttons().get(PART + label) if label is not None else None
            if btn is not None:
                btn.setChecked(False)
            QApplication.instance().removeEventFilter(popup)
            popup.hide()
            popup.deleteLater()
            self._spot = None
            self.view.update()

    def type_dimension(self, name: str) -> None:
        """A click on a size on the model: type a new one."""
        p = self.params[name]
        dim = next((d for d in self.dimensions() if d.key == name), None)
        if dim is None:
            return
        self.close_popup()
        typed = self.view.prompt_dimension_value(
            "Size", p.title, dim.value, float(p.min) if p.min is not None else -1e6,
            float(p.max) if p.max is not None else 1e6, f" {p.unit}" if p.unit else "", inline=True)
        if typed is not None and self.view.script_overlay is self and dim.new_text(typed[0], None) is not None:
            self.edit(name, p.coerce(typed[0]))
