"""A token in its real size in the bottom corner of the screen: the real one is held there, against the frame on two sides, so that all
of a wrong size is seen on the other two. The screen says itself how large it is, but in whole
centimetres and not always truly, so it is measured once with a bank card."""
import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from omacad.model.game_insert import plan as P
from omacad.model.game_insert import tokens
from omacad.ui.settings import get_settings

CARD = (85.60, 53.98, 3.18)         # mm: every bank card, ISO/IEC 7810 ID-1, and the radius of its corners
STEP = 0.1                          # mm for each press of an arrow key
PANEL = 440                         # width of the text
LEAST, MOST = 1.0, 60.0             # pixels in a mm that can be true
TIP = "The token in its real size on the screen: put the real one in the corner to see that shape and size are right"


# ---- how large the screen is ----------------------------------------------------------------------------------------
def _key(screen) -> str:
    return "|".join((screen.name(), screen.manufacturer(), screen.model(), screen.serialNumber()))


def _across(screen) -> float:
    """The screen's diagonal in Qt's pixels: the same when it is turned, and the size is kept when its scaling is changed."""
    return math.hypot(screen.geometry().width(), screen.geometry().height())


def measured(screen) -> Optional[float]:
    """Pixels in a mm as measured with the card, or None."""
    mm = (get_settings().get("screen_diagonals") or {}).get(_key(screen))
    return _across(screen) / mm if mm else None


def per_mm(screen) -> float:
    """Pixels in a mm: measured, or what the screen says."""
    size = screen.physicalSize()
    said = _across(screen) / max(1e-6, math.hypot(size.width(), size.height()))
    return measured(screen) or (said if LEAST < said < MOST else 96 / 25.4)


def keep(screen, pixels: float) -> None:
    known = dict(get_settings().get("screen_diagonals") or {})
    known[_key(screen)] = _across(screen) / pixels
    get_settings().set("screen_diagonals", known)


# ---- the picture ----------------------------------------------------------------------------------------------------
class SizeView(QWidget):
    """The token, or the card that the screen is measured with, in a corner of the screen."""
    stepped = Signal(int, int)          # arrow keys: steps in width, and in length

    def __init__(self, cell, parent=None):
        super().__init__(parent)
        self.cell, self.card = cell, None           # card: pixels in a mm while the screen is measured
        self.right, self.top = False, False         # the corner
        self._from = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def scale(self) -> float:
        return self.card or per_mm(self.screen())

    def in_corner(self, w: float, h: float) -> QRectF:
        """Something of this size in mm, right in the corner."""
        w, h = w * self.scale(), h * self.scale()
        return QRectF(self.width() - w if self.right else 0.0, 0.0 if self.top else self.height() - h, w, h)

    def other_corner(self):
        """The other one at the bottom. Of a token higher than the screen also its top."""
        high = not self.card and P.content_size(self.cell)[1] * self.scale() > self.height()
        ways = [(False, False), (True, False), *([(False, True)] if high else [])]
        now = (self.right, self.top)
        self.right, self.top = ways[(ways.index(now) + 1) % len(ways)] if now in ways else ways[0]
        self.update()

    def card_rect(self) -> QRectF:
        return self.in_corner(*CARD[:2])

    def faces(self) -> tuple:
        """(outline of the token, outlines of its hole) in the view's pixels. The token itself lies in the corner."""
        k, play = self.scale(), P.play_of(self.cell)
        w, d = P.content_size(self.cell)[:2]
        middle = self.in_corner(w, d).center()
        to = lambda points: QPolygonF([middle + QPointF(x * k, -y * k) for x, y in points])
        form = tokens.form_of(self.cell)
        return to(tokens.outline(form, w, d)), [to(ring) for ring in tokens.hold(form, w + play, d + play, play).to_polygons()]

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("white"))                # a dark token's edge is seen best, and a pale one's against the green
        if self.card:
            path = QPainterPath()
            path.addRoundedRect(self.card_rect(), CARD[2] * self.card, CARD[2] * self.card)
            p.fillPath(path, QColor(70, 130, 200))
        else:
            token, hole = self.faces()
            p.setPen(Qt.PenStyle.NoPen)                         # a line around it would make it larger
            p.setBrush(QColor(40, 160, 80))
            p.drawPolygon(token)
            p.setPen(QPen(QColor(30, 30, 34), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for ring in hole:
                p.drawPolygon(ring)
        p.end()

    def _card_to(self, wide: float):
        """So many pixels wide."""
        self.card = min(MOST, max(LEAST, wide / CARD[0]))
        self.update()

    def mousePressEvent(self, event):
        self._from = event.position().x(), self.card_rect().width()     # dragged from anywhere: the card may cover its side

    def mouseMoveEvent(self, event):
        if self._from and self.card:
            by = event.position().x() - self._from[0]
            self._card_to(self._from[1] + (-by if self.right else by))

    def mouseReleaseEvent(self, _event):
        self._from = None

    def keyPressEvent(self, event):
        way = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Down: (0, -1), Qt.Key.Key_Up: (0, 1)}.get(event.key())
        if way is None:
            super().keyPressEvent(event)
        elif self.card:
            self._card_to(self.card_rect().width() + sum(way) * STEP * self.card)
        else:
            self.stepped.emit(*way)


# ---- the window -----------------------------------------------------------------------------------------------------
class TrueSizeDialog(QDialog):
    """`fixed`: the size is measured on a photo, and is only shown."""

    def __init__(self, cell, parent=None, fixed: bool = False):
        super().__init__(parent)
        self.setWindowTitle(f"{cell['name']} 1:1")
        self.cell = dict(P.bare(cell))
        self.setGeometry(self.screen().geometry())
        self.setWindowState(Qt.WindowState.WindowFullScreen)    # its corner is the screen's own
        self.view = SizeView(self.cell, self)
        self.view.stepped.connect(self.step)
        self.lbl = QLabel("")
        self.lbl.setWordWrap(True)
        self.spn_w, self.spn_h = self._spin("Width", "w"), self._spin("Length", "h")
        self.lbl_w, self.lbl_h = QLabel("Size:"), QLabel("Length:")
        self.has_length = tokens.shape_of(cell) == "rect"
        self.fixed = fixed
        self.btn_corner = self._button("Other corner", self.view.other_corner, "Left or right, and the top of what is higher than the screen")
        self.btn_measure = self._button("Measure the screen…", self.start_measuring, "With a bank card, once for each screen")
        self.btn_skip = self._button("Skip", self.stop_measuring, "Trust what the screen says about its size")
        self.btn_fits = self._button("The card fits", self.card_fits)
        self.btn_use = self._button("Close" if fixed else "Use this size", self.accept)
        self.btn_cancel = self._button("Cancel", self.reject)
        self.panel = QFrame(self)                               # in the corner across from the token
        self.panel.setAutoFillBackground(True)
        self.panel.setFrameShape(QFrame.Shape.StyledPanel)
        lay, sizes, row = QVBoxLayout(self.panel), QHBoxLayout(), QHBoxLayout()
        self.lbl.setMinimumWidth(PANEL)
        lay.addWidget(self.lbl)
        for w in (self.lbl_w, self.spn_w, self.lbl_h, self.spn_h):
            sizes.addWidget(w)
        sizes.addStretch(1)
        for w in (self.btn_corner, self.btn_measure, self.btn_skip, self.btn_cancel, self.btn_fits, self.btn_use):
            row.addWidget(w)
        lay.addLayout(sizes)
        lay.addLayout(row)
        if measured(self.screen()) is None:
            self.start_measuring()
        else:
            self.refresh()
        self.view.setFocus()

    def _spin(self, name, key) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(3, 200)                                   # as in the guide
        spin.setDecimals(1)
        spin.setSingleStep(STEP)
        spin.setSuffix(" mm")
        spin.setAccessibleName(name)
        spin.setValue(self.cell[key])
        spin.valueChanged.connect(lambda v: self._sized(key, v))
        return spin

    def _button(self, text, slot, tip="") -> QPushButton:
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setAutoDefault(False)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)               # the arrow keys still belong to the picture after a click
        b.clicked.connect(lambda _=False: slot())
        return b

    def showEvent(self, event):
        super().showEvent(event)
        self.windowHandle().screenChanged.connect(self.other_screen, Qt.ConnectionType.UniqueConnection)

    def other_screen(self, _screen=None):
        """Each has a size of its own."""
        if self.view.card or measured(self.screen()) is None:
            self.start_measuring()
        else:
            self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def _lay_out(self):
        self.view.setGeometry(self.rect())
        self.panel.setFixedHeight(self.panel.layout().totalHeightForWidth(self.panel.sizeHint().width()))
        self.panel.adjustSize()
        self.panel.move(self.width() - self.panel.width() - 24, 24)

    def refresh(self):
        measuring = bool(self.view.card)
        for w in (self.btn_skip, self.btn_fits):
            w.setVisible(measuring)
        for w in (self.lbl_w, self.spn_w, self.btn_measure, self.btn_use):
            w.setVisible(not measuring)
        for w in (self.lbl_h, self.spn_h):
            w.setVisible(not measuring and self.has_length)
        self.btn_cancel.setVisible(measuring or not self.fixed)
        for w in (self.spn_w, self.spn_h):
            w.setEnabled(not self.fixed)
        if measuring:
            self.lbl.setText("Put a bank card, lying down, in the bottom corner of the screen, against the frame on both sides. Drag, or "
                             "press the arrow keys, until the blue card is exactly as wide. This is asked once for each screen.")
        else:
            by_card = "" if measured(self.screen()) else " <b>The screen is not measured, so the size can be a little off.</b>"
            keys = "" if self.fixed else " The arrow keys change the size by 0.1 mm."
            self.lbl.setText("Put the token in the bottom corner of the screen, against the frame on both sides, and look straight at it. It "
                             f"should cover the green exactly. The line is the hole in the tray.{keys}{by_card}")
        if self.isVisible() and self.size() != self.screen().geometry().size():
            self.lbl.setText(self.lbl.text() + " <b>This window does not fill the screen: use its own corner, not the screen's.</b>")
        self.view.update()
        self._lay_out()

    # ---- the size ---------------------------------------------------------------------------------------------------
    def _sized(self, key, value):
        self.cell[key] = round(value, 2)
        self.refresh()

    def step(self, wide: int, long: int):
        if self.fixed:
            return
        if not self.has_length:                                 # it has only one size
            wide, long = wide + long, 0
        for spin, by in ((self.spn_w, wide), (self.spn_h, long)):
            if by:
                spin.setValue(spin.value() + by * STEP)

    # ---- the screen -------------------------------------------------------------------------------------------------
    def start_measuring(self):
        self.view.card = per_mm(self.screen())
        self.refresh()

    def stop_measuring(self):
        self.view.card = None
        self.refresh()

    def card_fits(self):
        keep(self.screen(), self.view.card)
        self.stop_measuring()


def show(parent, cell, fixed: bool = False) -> Optional[dict]:
    """{"w": , "h": } as they were set against the real token, or None when nothing is to be changed."""
    dlg = TrueSizeDialog(cell, parent, fixed)
    if not dlg.exec() or fixed:
        return None
    return {k: dlg.cell[k] for k in ("w", "h")}
