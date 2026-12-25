"""A script's settings beside its live preview while its panel is open: a small bar with the few that matter most (QUICK)
and the sizes the script draws on the model (`ctx.dimension`). The panel's fields stay the source of truth."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QLineEdit, QMenu, QToolButton, QVBoxLayout

from omacad.ui import theme
from omacad.ui.context_bar import ContextBar
from omacad.ui.settings import get_settings

ABOVE_PX = 22                # between the bar and the top of what it belongs to
EDGE_PX = 8


def _number(value) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


class ValuePopup(QFrame):
    """One setting under its button: the same field as in the panel, with a slider for numbers. Enter, Esc or a click
    elsewhere closes it; the value counts at once, as in the panel."""

    def __init__(self, overlay, param, value):
        super().__init__(overlay.view)
        from omacad.ui.numeric_slider import add_numeric_sliders
        self.overlay, self.param = overlay, param
        self.setObjectName("ScriptValuePopup")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        theme.style(self, """
            QFrame#ScriptValuePopup { background-color: rgba(30, 34, 40, 240); border: 1px solid #4B5563; border-radius: 6px; }
            QLabel { color: #E0E3E7; background: transparent; }
        """, """
            QFrame#ScriptValuePopup { background-color: @surface; border: 1px solid @border; border-radius: 6px; }
            QLabel { color: @text; background: transparent; }
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.addWidget(QLabel(param.title.replace("&", "&&")))
        self.field = overlay.dlg._field(param, value)
        self.field.setToolTip(param.help)
        self.field.setMinimumWidth(200)
        if isinstance(self.field, QLineEdit):
            self.field.textChanged.connect(lambda text: overlay.edit(param.name, text))
        else:
            if param.unit:
                self.field.setSuffix(f" {param.unit}")
            self.field.valueChanged.connect(lambda number: overlay.edit(param.name, number))
        lay.addWidget(self.field)
        add_numeric_sliders(self)
        for w in (self, *self.findChildren(QFrame), self.field):
            w.installEventFilter(self)
        QApplication.instance().focusChanged.connect(self._focus_moved)
        self.adjustSize()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and event.key() in (
                Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()                      # before the window's Esc, which would close the whole script
            if event.type() == QEvent.Type.KeyPress:
                if hasattr(self.field, "interpretText"):
                    self.field.interpretText()
                self.overlay.close_popup()
                self.overlay.view.setFocus()
            return True
        return super().eventFilter(obj, event)

    def _focus_moved(self, _old, new) -> None:
        if new is not None and new is not self and not self.isAncestorOf(new):
            self.overlay.close_popup()

    def take_focus(self) -> None:
        self.field.setFocus()
        self.field.selectAll()


class ScriptOverlay(ContextBar):
    def __init__(self, view, dlg):
        super().__init__(view)
        self.dlg = dlg
        self.params = {p.name: p for p in dlg.info.params}
        self.popup = None
        self._result = None            # the last preview that worked
        self._sizes = []
        self._spot = None              # where follow_camera last put the bar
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

    def refresh(self) -> None:
        items = self.items()
        if self._result is None or not items or not get_settings().get("solid_context_bar", True):
            self.close_popup()
            self.hide()
            return
        kinds = tuple(q["param"] for q in items)
        if kinds != self.kinds:
            self.close_popup()
            self._rebuild(items)
            self.kinds = kinds
        values = self.dlg.values()
        for q in items:
            self._show_value(q, values)
        if self.popup is not None:
            name = self.popup.param.name
            field = self.popup.field
            now = field.text() if isinstance(field, QLineEdit) else field.value()
            if now != values[name]:
                self.dlg.show_value(field, values[name])
        if self.popup is not None:
            self.adjustSize()                   # a longer number; the place is kept
        self._spot = None
        self.follow_camera()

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
        self._clear()
        for q in items:
            name, p = q["param"], self.params[q["param"]]
            if q["step"]:
                self._text_button(f"{name}:previous", "◀", lambda q=q: self.step(q, -1), f"{q['label']}: previous")
            btn = self._text_button(name, "", lambda name=name: self.open_setting(name))
            if p.type == "bool":
                btn.setCheckable(True)
            if q["step"]:
                self._text_button(f"{name}:next", "▶", lambda q=q: self.step(q, 1), f"{q['label']}: next")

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
        """View pixels: above the point the script chose, else above the whole preview."""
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

    def follow_camera(self) -> None:
        """Called whenever the view is drawn: moves the bar along, once the drawing is done. It stays put while a value
        is being set, so that the slider doesn't slip away under the pointer as the model grows."""
        if self._result is None or self.popup is not None or not self.kinds:
            return
        anchor = self._anchor()
        spot = None if anchor is None else (*(round(v) for v in anchor), self.view.width(), self.view.height(), *self._room())
        if spot is None or spot != self._spot:
            self._spot = spot
            QTimer.singleShot(0, self, self._move_to_spot)

    def _move_to_spot(self) -> None:
        if self._spot is None or self.view.script_overlay is not self or not get_settings().get("solid_context_bar", True):
            self.hide()
            return
        self._fit()                             # the panels may have been moved or resized
        x, y, _w, height, left, right = self._spot
        w, h = self.width(), self.height()
        self.move(int(min(max(x - w / 2, left), max(left, right - w))),
                  int(min(max(y - h - ABOVE_PX, 48), height - h - EDGE_PX)))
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
        again = self.popup is not None and self.popup.param is p
        self.close_popup()
        if p.type == "bool":
            self.edit(name, not value)
        elif p.type == "choice":
            self._choices(p, value).popup(self._under(name, global_pos=True))
        elif not again:
            self.popup = popup = ValuePopup(self, p, value)
            at = self._under(name)
            left, right = self._room()
            y = at.y() if at.y() + popup.height() <= self.view.height() - EDGE_PX else self.y() - popup.height() - 4
            popup.move(int(min(max(at.x(), left), max(left, right - popup.width()))), int(y))
            popup.show()
            popup.raise_()
            popup.take_focus()

    def _under(self, name: str, global_pos: bool = False):
        btn = self.buttons()[name]
        at = btn.mapTo(self.view, btn.rect().bottomLeft())
        at.setY(self.geometry().bottom() + 4)
        return self.view.mapToGlobal(at) if global_pos else at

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

    def close_popup(self) -> None:
        popup, self.popup = self.popup, None
        if popup is not None:
            QApplication.instance().focusChanged.disconnect(popup._focus_moved)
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
