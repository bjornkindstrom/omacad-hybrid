"""A small row of buttons floating beside what was just picked in the 3D view (SolidWorks' context toolbar, Shapr3D's
adaptive menu). `SketchContextBar` and `SolidContextBar` decide what the buttons are; this is the look and the place."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton

from omacad.ui import theme

ICON_PX = 20


class ContextBar(QFrame):
    """Never takes the keyboard from the view."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setObjectName("ContextBar")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        theme.style(self, """
            QFrame#ContextBar { background-color: rgba(30, 34, 40, 240); border: 1px solid #4B5563; border-radius: 6px; }
            QToolButton { border: none; border-radius: 4px; padding: 3px; color: #E0E3E7; background: transparent; }
            QToolButton:hover { background-color: #E26D28; }
            QToolButton:checked { background-color: #4B5563; }
        """, """
            QFrame#ContextBar { background-color: @surface; border: 1px solid @border; border-radius: 6px; }
            QToolButton { border: none; border-radius: 4px; padding: 3px; color: @text; background: transparent; }
            QToolButton:hover, QToolButton:checked { background-color: @selection; }
        """)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(4, 3, 4, 3)
        self.row.setSpacing(2)
        self.kinds = None              # what the buttons show now
        self.anchor = None             # view pixels: where the selection was made
        self.hide()

    def _add(self, name: str, icon, tip: str, slot, text: str = "") -> None:
        btn = QToolButton(self)
        btn.setIcon(icon)
        btn.setIconSize(QSize(ICON_PX, ICON_PX))
        if text:
            btn.setText(text)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        btn.setToolTip(tip)
        btn.setAccessibleName(name)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.clicked.connect(lambda _=False: slot())
        self.row.addWidget(btn)

    def buttons(self) -> dict:
        """{name: button} in the order they are shown."""
        return {w.accessibleName(): w for w in (self.row.itemAt(i).widget() for i in range(self.row.count())) if w}

    def _clear(self) -> None:
        while self.row.count():
            old = self.row.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()

    def _boxes(self) -> list:
        """Rectangles in the view that the bar should rather not cover."""
        return self.view._dimension_boxes()

    def _show_beside_anchor(self) -> None:
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()

    def _place(self) -> None:
        """Beside the click, at the spot that hides the fewest dimension boxes (they are what one reads next)."""
        if self.anchor is None:
            return
        view = self.view
        (ax, ay), w, h = self.anchor, self.width(), self.height()
        right = view.width() - 8
        panel = getattr(view.window(), "inspector", None)
        if panel is not None and panel.isVisible() and panel.parent() is view and ax < panel.x():
            right = panel.x() - 8
        top, bottom = 48, view.height() - 8                 # clear of the status chip at the top
        boxes = self._boxes()
        best = None
        for order, (x, y) in enumerate(((ax + 18, ay - h - 18), (ax + 18, ay + 22), (ax - w - 18, ay - h - 18),
                                        (ax - w - 18, ay + 22), (ax + 18, ay - h - 60), (ax + 18, ay + 64))):
            x, y = min(max(x, 8), max(8, right - w)), min(max(y, top), max(top, bottom - h))
            rect = QRectF(x, y, w, h)
            score = (rect.adjusted(-6, -6, 6, 6).contains(ax, ay), sum(rect.intersects(b) for b in boxes), order)
            if best is None or score < best[0]:
                best = (score, x, y)
        self.move(int(best[1]), int(best[2]))
