"""How to take the photo of a token: four steps with pictures, and the square to print for it."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from omacad.model.game_insert import photo_square as sq
from omacad.ui import theme
from omacad.ui.insert_planner import fit_menu

W, H = 340.0, 170.0
CLOTH, TOKEN, GOOD, BAD = QColor(74, 112, 92), QColor(214, 92, 72), QColor(70, 175, 95), QColor(215, 70, 70)
PAPER, INK = QColor(240, 240, 235), QColor(30, 30, 34)


def _square(p: QPainter, x, y, k, token=True):
    """The square from above with its corner at x, y; `k` pixels for each mm."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(PAPER)
    arms = QPainterPath()
    arms.setFillRule(Qt.FillRule.WindingFill)
    arms.addRect(QRectF(x, y, sq.ARM * k, sq.WIDE * k))
    arms.addRect(QRectF(x, y, sq.WIDE * k, sq.ARM * k))
    p.drawPath(arms.simplified())
    p.setBrush(INK)
    for a, b in sq.spots():
        p.drawEllipse(QPointF(x + a * k, y + b * k), sq.DOT / 2 * k, sq.DOT / 2 * k)
    if token:
        _token(p, x + 52 * k, y + 52 * k, 17 * k)


def _token(p: QPainter, x, y, r):
    p.setPen(QPen(TOKEN.darker(150), 1.5))
    p.setBrush(TOKEN)
    p.drawPolygon(QPolygonF([QPointF(x + a * r, y + b * r) for a, b in ((-1, -0.7), (0, -1.1), (1, -0.7), (1, 0.9), (-1, 0.9))]))


def _phone(p: QPainter, x, y, angle, color):
    """From the side, with what it sees."""
    p.save()
    p.translate(x, y)
    p.rotate(angle)
    p.setPen(QPen(color, 1.4, Qt.PenStyle.DashLine))
    p.drawLine(QPointF(0, 4), QPointF(-34, 82))
    p.drawLine(QPointF(0, 4), QPointF(34, 82))
    p.setPen(QPen(color, 2))
    p.setBrush(QColor(52, 56, 66))
    p.drawRoundedRect(QRectF(-30, -5, 60, 9), 3, 3)
    p.restore()


def _mark(p: QPainter, x, y, good):
    p.setPen(QPen(GOOD if good else BAD, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if good:
        p.drawPolyline(QPolygonF([QPointF(x - 8, y), QPointF(x - 2, y + 7), QPointF(x + 9, y - 8)]))
    else:
        p.drawLine(QPointF(x - 7, y - 7), QPointF(x + 7, y + 7))
        p.drawLine(QPointF(x - 7, y + 7), QPointF(x + 7, y - 7))


def _print(p):
    p.fillRect(QRectF(0, 0, W, H), QColor(60, 64, 74))
    _square(p, 100, 15, 1.48, token=False)


def _lay(p):
    p.fillRect(QRectF(0, 0, W, H), CLOTH)
    _square(p, 100, 15, 1.48)


def _above(p):
    p.fillRect(QRectF(0, H - 26, W, 26), CLOTH)
    for x in (88, 252):
        p.fillRect(QRectF(x - 34, H - 30, 68, 4), PAPER)
        p.fillRect(QRectF(x - 2, H - 32, 20, 6), TOKEN)
    _phone(p, 88, 52, 0, GOOD)
    _phone(p, 204, 66, -34, BAD)
    _mark(p, 24, 40, True)
    _mark(p, 312, 40, False)


def _light(p):
    for x, good in ((0, True), (W / 2 + 3, False)):
        p.fillRect(QRectF(x, 0, W / 2 - 3, H), CLOTH)
        if not good:                                            # a hard shadow that hides the edge
            p.save()
            p.translate(22, 16)
            shadow = QPainterPath()
            shadow.addPolygon(QPolygonF([QPointF(x + 84 + a * 24, 84 + b * 24) for a, b in ((-1, -0.7), (0, -1.1), (1, -0.7), (1, 0.9), (-1, 0.9))]))
            p.fillPath(shadow, QColor(10, 20, 14, 170))
            p.restore()
        _square(p, x + 22, 22, 1.2)
        _mark(p, x + 146, 152, good)


STEPS = (
    (_print, "1. Print the square, once", f"{sq.ARM:g} × {sq.ARM:g} mm, about 6 g. Pale with dark dots: change the colour for the last two layers, at {sq.THICK:g} mm. "
             "Matt plastic is best, and do not scale it."),
    (_lay, "2. Lay the token in it", "On something plain in another colour than the token and the square. Lay both flat, the token about in the middle and not touching "
           f"the square. There is room for {sq.ARM - sq.WIDE - 10:.0f} mm."),
    (_above, "3. Hold the phone straight above", "30 to 40 cm up, and zoom in to 2× if the picture gets small. A little askew does not matter, that is taken away. "
             "Too close, or far askew, the side of the token is seen as well, and then it looks larger than it is."),
    (_light, "4. Even light, all the dots", "Daylight or a lamp from above, no flash and no hard shadows. All 11 dots must be seen, sharp and without glare. "
             "Then drop the photo in the window, paste it, or choose it."),
)


class _Picture(QWidget):
    def __init__(self, draw, name):
        super().__init__()
        self.draw = draw
        self.setAccessibleName(name)
        self.setMinimumSize(QSize(int(W), int(H)))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = min(self.width() / W, self.height() / H)
        p.translate((self.width() - W * k) / 2, (self.height() - H * k) / 2)
        p.scale(k, k)
        p.setClipRect(QRectF(0, 0, W, H))
        self.draw(p)
        p.end()


class PhotoGuide(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Photo of a token")
        lay, grid = QVBoxLayout(self), QGridLayout()
        intro = QLabel("With the printed square in the photo Omacad sees how the phone was held and how large the token is: nothing to measure.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        for i, (draw, title, text) in enumerate(STEPS):
            head, body = QLabel(f"<b>{title}</b>"), QLabel(text)
            body.setWordWrap(True)
            body.setAlignment(Qt.AlignmentFlag.AlignTop)
            row, column = i // 2 * 3, i % 2
            for k, w in enumerate((head, _Picture(draw, title), body)):
                grid.addWidget(w, row + k, column)
            grid.setRowStretch(row + 1, 1)
        lay.addLayout(grid, 1)
        without = QLabel("Without the square: take the photo in the same way, and type the width that you measure on the token.")
        without.setWordWrap(True)
        without.setStyleSheet("color: rgb({:.0f}, {:.0f}, {:.0f});".format(*theme.palette().muted[:3]))
        lay.addWidget(without)
        self.btn_print = QPushButton("Print the square…")
        self.btn_print.setAutoDefault(False)
        self.btn_print.clicked.connect(lambda _=False: fit_menu.offer_square(self.btn_print))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.addButton(self.btn_print, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(800, 740)
