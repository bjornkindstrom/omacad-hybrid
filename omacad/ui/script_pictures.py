"""The small pictures of a script's parts and choices (`PICTURES`): line drawings in the text colour, or a colour sample."""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from omacad.ui import theme
from omacad.ui.theme_icons import _svg_pixmap

WIDTH_PX = 336               # of a row of pictures
TILE_PX, SAMPLE_PX = 46, 30  # a drawing's button and a colour's


def picture_icon(picture: str, px: int) -> QIcon:
    """`picture`: SVG path data in a 24 x 24 box, or a colour as #rrggbb."""
    line = theme.qcolor(224, 227, 231).name() if theme.palette().mode != "light" else "#1D2939"
    if theme.palette().studio:
        line = theme._hex(theme.palette().foreground)
    if picture.startswith("#"):
        body = f'<circle cx="12" cy="12" r="10" fill="{picture}" stroke="{line}" stroke-width="1"/>'
    else:
        body = (f'<path d="{picture}" fill="none" stroke="{line}" stroke-width="1.4" stroke-linecap="round" '
                'stroke-linejoin="round"/>')
    return QIcon(_svg_pixmap(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>', px))


class PictureChoice(QWidget):
    """A choice as a row of pictures; the name of the chosen one, or the one under the pointer, stands above."""
    changed = Signal()

    def __init__(self, title: str, choices, pictures: dict, value, parent=None):
        super().__init__(parent)
        self.title = title
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        self.caption = QLabel(self)
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setWordWrap(True)
        lay.addWidget(self.caption)
        grid = QGridLayout()
        grid.setSpacing(2)
        lay.addLayout(grid)
        self.group = QButtonGroup(self)
        self.tiles = {}
        samples = all(p.startswith("#") for p in pictures.values())
        size = SAMPLE_PX if samples else TILE_PX
        per_row, col, row = WIDTH_PX // (size + 2), 0, 0
        for choice in choices:
            btn = self.tiles[choice] = QToolButton(self)
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.setAccessibleName(str(choice))
            btn.setToolTip(str(choice))
            span = 1
            if choice in pictures:
                btn.setIcon(picture_icon(pictures[choice], size - 10))
                btn.setIconSize(QSize(size - 10, size - 10))
                btn.setFixedSize(size, size)
            else:                                           # no picture: its name, as wide as it needs
                btn.setText(str(choice).replace("&", "&&"))
                btn.setFixedHeight(size)
                span = min(per_row, -(-(btn.sizeHint().width() + 12) // (size + 2)))
            if col + span > per_row:
                col, row = 0, row + 1
            grid.addWidget(btn, row, col, 1, span)
            col += span
            self.group.addButton(btn)
            btn.installEventFilter(self)
        grid.setColumnStretch(per_row, 1)
        self.setMinimumWidth(WIDTH_PX)                      # room for the longest name: the pictures never move or get cut
        self.caption.ensurePolished()
        lines = []
        for choice in self.tiles:
            self._name(choice)
            lines.append(self.caption.heightForWidth(WIDTH_PX))
        self.caption.setMinimumHeight(max(lines, default=0))
        self.set_value(value)
        self.group.buttonClicked.connect(self._picked)

    def value(self):
        return next((c for c, b in self.tiles.items() if b.isChecked()), None)

    def set_value(self, value) -> None:
        if value in self.tiles:
            self.tiles[value].setChecked(True)
        self._name(self.value())

    def _picked(self, _btn) -> None:
        self._name(self.value())
        self.changed.emit()

    def _name(self, choice) -> None:
        self.caption.setText(f"{self.title}: {choice}")

    def eventFilter(self, obj, event):
        if event.type() == event.Type.Enter:
            self._name(obj.accessibleName())
        elif event.type() == event.Type.Leave:
            self._name(self.value())
        return super().eventFilter(obj, event)

    def take_focus(self) -> None:
        self.tiles.get(self.value(), next(iter(self.tiles.values()))).setFocus()
