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


def place(screen) -> QPointF:
    """How far in from the corner things were put, in Qt's pixels: the frame can cover the outermost of the picture."""
    mm = (get_settings().get("screen_places") or {}).get(_key(screen)) or (0.0, 0.0)
    return QPointF(*mm) * per_mm(screen)


def keep_place(screen, inward: QPointF) -> None:
    known = dict(get_settings().get("screen_places") or {})
    known[_key(screen)] = [inward.x() / per_mm(screen), inward.y() / per_mm(screen)]
    get_settings().set("screen_places", known)


# ---- the picture ----------------------------------------------------------------------------------------------------
class SizeView(QWidget):
    """The token, or the card that the screen is measured with, in a corner of the screen."""
    stepped = Signal(int, int)          # arrow keys: steps in width, and in length

    def __init__(self, cell, parent=None):
        super().__init__(parent)
        self.cell, self.card = cell, None           # card: pixels in a mm while the screen is measured
        self.right, self.top = False, False         # the corner
        self.inward = QPointF()                     # how far in from the corner it was dragged
        self._from = None                           # while dragging: (where it began, the card's width or None when it is moved, `inward`)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def scale(self) -> float:
        return self.card or per_mm(self.screen())

    def in_corner(self, w: float, h: float) -> QRectF:
        """Something of this size in mm, in the corner or as far from it as it was dragged."""
        w, h, x, y = w * self.scale(), h * self.scale(), self.inward.x(), self.inward.y()
        return QRectF(self.width() - w - x if self.right else x, y if self.top else self.height() - h - y, w, h)

    def shown(self) -> QRectF:
        return self.card_rect() if self.card else self.in_corner(*P.content_size(self.cell)[:2])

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
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(240, 140, 30))
            p.drawRoundedRect(self.handle(), 4, 4)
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

    def handle(self) -> QRectF:
        """Beside the card's free side, where its width is dragged: the real card does not cover it."""
        r = self.card_rect()
        return QRectF(r.left() - 16 if self.right else r.right() + 8, r.center().y() - 30, 8, 60)

    def _on_side(self, pos) -> bool:
        return bool(self.card) and self.handle().adjusted(-14, -40, 14, 40).contains(pos)

    def move_to(self, x: float, y: float):
        """So far in from the corner, but not out of the view."""
        r = self.shown()
        self.inward = QPointF(min(max(0.0, x), max(0.0, self.width() - r.width())), min(max(0.0, y), max(0.0, self.height() - r.height())))
        self.update()

    def mousePressEvent(self, event):
        self._from = event.position(), self.card_rect().width() if self._on_side(event.position()) else None, QPointF(self.inward)

    def mouseMoveEvent(self, event):
        if self._from is None:
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._on_side(event.position()) else Qt.CursorShape.OpenHandCursor)
            return
        start, wide, was = self._from
        by = event.position() - start
        x, y = -by.x() if self.right else by.x(), by.y() if self.top else -by.y()
        if wide is None:
            self.move_to(was.x() + x, was.y() + y)
        else:
            self._card_to(wide + x)

    def mouseReleaseEvent(self, _event):
        if self._from and self._from[2] != self.inward:
            keep_place(self.screen(), self.inward)
        self._from = None

    def mouseDoubleClickEvent(self, _event):
        self.move_to(0.0, 0.0)
        keep_place(self.screen(), self.inward)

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
        self.panel.setFixedHeight(self.panel.layout().totalHeightForWidth(self.panel.sizeHint().width()))
        self.panel.adjustSize()
        self.panel.move(self.width() - self.panel.width() - 24, 24)

    def refresh(self):
        self.view.setGeometry(self.rect())                      # before the place, which is kept inside it
        self.view.move_to(*place(self.screen()).toTuple())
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
            self.lbl.setText("Put a bank card, lying down, on the blue one in the corner. If the frame hides some of the blue, drag it to where "
                             "all of it is seen. Then drag the orange handle, or press the arrow keys, until it is exactly as wide as the card. "
                             "This is asked once for each screen.")
        else:
            by_card = "" if measured(self.screen()) else " <b>The screen is not measured, so the size can be a little off.</b>"
            keys = "" if self.fixed else " The arrow keys change the size by 0.1 mm."
            self.lbl.setText("Put the token on the green one in the corner, and look straight at it. It can be dragged to another place. The token "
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
