"""A small row of buttons beside the selected sketch elements: only the relations that fit them, plus dimension and
construction (SolidWorks' context toolbar, Shapr3D's adaptive menu). It stays where the selection was made, steps
aside while something is dragged or a tool is active, and never takes the keyboard from the view."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton

from omacad.ui import theme

SHORTCUTS = {"HORIZONTAL": "H", "VERTICAL": "V", "EQUAL": "=", "FIX": "K"}
ICON_PX = 20
MAX_SELECTED = 60          # a big box selection wants Move or Delete, not a relation between everything


class SketchContextBar(QFrame):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setObjectName("SketchContextBar")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        theme.style(self, """
            QFrame#SketchContextBar { background-color: rgba(30, 34, 40, 240); border: 1px solid #4B5563; border-radius: 6px; }
            QToolButton { border: none; border-radius: 4px; padding: 3px; color: #E0E3E7; background: transparent; }
            QToolButton:hover { background-color: #E26D28; }
        """, """
            QFrame#SketchContextBar { background-color: @surface; border: 1px solid @border; border-radius: 6px; }
            QToolButton { border: none; border-radius: 4px; padding: 3px; color: @text; background: transparent; }
            QToolButton:hover { background-color: @selection; }
        """)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(4, 3, 4, 3)
        self.row.setSpacing(2)
        self.kinds = None              # what the buttons show now
        self.anchor = None             # view pixels: where the selection was made
        self.hide()

    def _add(self, name: str, icon, tip: str, slot) -> None:
        btn = QToolButton(self)
        btn.setIcon(icon)
        btn.setIconSize(QSize(ICON_PX, ICON_PX))
        btn.setToolTip(tip)
        btn.setAccessibleName(name)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.clicked.connect(lambda _=False: slot())
        self.row.addWidget(btn)

    def buttons(self) -> dict:
        """{name: button} in the order they are shown."""
        return {w.accessibleName(): w for w in (self.row.itemAt(i).widget() for i in range(self.row.count())) if w}

    def _rebuild(self, kinds) -> None:
        from omacad.ui import commands
        from omacad.ui.ribbon import Ribbon
        while self.row.count():
            old = self.row.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        for ctype, label, icon, tip in Ribbon.CONSTRAINTS:
            if ctype in kinds:
                key = SHORTCUTS.get(ctype)
                self._add(label, theme.tool_icon(icon, ICON_PX), f"<b>{label}</b>{f' ({key})' if key else ''}<br>{tip}",
                          lambda c=ctype: self.view.apply_constraint(c))
        d = commands.get("dimension")
        self._add(d.label, theme.command_icon("dimension", d.icon, ICON_PX),
                  "<b>Dimension</b> (D)<br>Measure from what is selected: click where the value goes, or a second element",
                  self._dimension)
        c = commands.get("construction")
        self._add(c.label, theme.command_icon("construction", c.icon, ICON_PX),
                  "<b>Construction</b> (X)<br>Turn the selected curves into dashed helper lines, or back",
                  self.view.construction_command)
        self.kinds = tuple(kinds)

    def _dimension(self) -> None:
        view = self.view
        picked = [e for e in view.doc.active_sketch.entities if e.entity_id in view.selected_entities]
        view._start_guided_dimension([("ent", picked[0])] if len(picked) == 1 else [],
                                     "Dimension: click where the value goes, or a second element.")

    def refresh(self) -> None:
        """Show what fits the selection, or hide."""
        view = self.view
        sk = view.doc.active_sketch
        idle = (sk is not None and view.sketch_tool == "NONE" and view._constraint_guide is None and not view.is_busy()
                and view.measure is None and 0 < len(view.selected_entities) <= MAX_SELECTED)
        from omacad.ui.settings import get_settings
        kinds = view.fitting_constraints() if idle and get_settings().get("sketch_context_bar", True) else []
        if not kinds:
            self.hide()
            return
        if tuple(kinds) != self.kinds:
            self._rebuild(kinds)
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()

    def _place(self) -> None:
        """Beside the click, at the spot that hides the fewest dimension boxes (they are what one reads next)."""
        from PySide6.QtCore import QRectF
        if self.anchor is None:
            return
        view = self.view
        (ax, ay), w, h = self.anchor, self.width(), self.height()
        right = view.width() - 8
        panel = getattr(view.window(), "inspector", None)
        if panel is not None and panel.isVisible() and panel.parent() is view and ax < panel.x():
            right = panel.x() - 8
        top, bottom = 48, view.height() - 8                 # clear of the status chip at the top
        boxes = [b[0] for b in view.dim_badges.values()]
        best = None
        for order, (x, y) in enumerate(((ax + 18, ay - h - 18), (ax + 18, ay + 22), (ax - w - 18, ay - h - 18),
                                        (ax - w - 18, ay + 22), (ax + 18, ay - h - 60), (ax + 18, ay + 64))):
            x, y = min(max(x, 8), max(8, right - w)), min(max(y, top), max(top, bottom - h))
            rect = QRectF(x, y, w, h)
            score = (rect.adjusted(-6, -6, 6, 6).contains(ax, ay), sum(rect.intersects(b) for b in boxes), order)
            if best is None or score < best[0]:
                best = (score, x, y)
        self.move(int(best[1]), int(best[2]))
