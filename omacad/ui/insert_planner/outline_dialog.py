"""A token's own outline: traced in a photo, or drawn as points, with the hole it gets shown beside it."""
import copy
from typing import List, Optional

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QImageReader, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton,
                               QSlider, QVBoxLayout, QWidget)

from omacad.model.game_insert import tokens, trace
from omacad.ui import theme
from omacad.ui.expr_spin import ExprDoubleSpinBox

SHOWN, TRACED = 1000, 360           # largest side of the photo on screen, and where the outline is looked for
BLANK = 400.0                       # the empty paper to draw on
NEAR = 9.0                          # pixels from a point or a line that take hold of it
KINDS = ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp")


def ink(alpha=255) -> QColor:
    return QColor(*(int(v) for v in theme.palette().foreground[:3]), alpha)


def hot(alpha=255) -> QColor:
    return QColor(*(int(v) for v in theme.palette().highlight[:3]), alpha)


def read_photo(source) -> Optional[QImage]:
    """A picture from a path or from bytes, the right way up and not larger than needed."""
    if isinstance(source, bytes):
        buffer = QBuffer()
        buffer.setData(QByteArray(source))
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(buffer)
    else:
        reader = QImageReader(str(source))
        reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > SHOWN:
        reader.setScaledSize(size.scaled(QSize(SHOWN, SHOWN), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    return None if image.isNull() else image


def pixels(image: QImage) -> np.ndarray:
    """height x width x 3. See-through parts of a cut-out picture count as white."""
    flat = QImage(image.size(), QImage.Format.Format_RGB888)
    flat.fill(Qt.GlobalColor.white)
    p = QPainter(flat)
    p.drawImage(0, 0, image)
    p.end()
    rows = np.frombuffer(flat.constBits(), np.uint8).reshape(flat.height(), flat.bytesPerLine())
    return rows[:, :flat.width() * 3].reshape(flat.height(), flat.width(), 3).copy()


class Canvas(QWidget):
    """The photo with the outline on it. Points are in the photo's pixels, or on a blank paper of 400 x 400."""
    changed = Signal()
    dropped = Signal(object)

    def __init__(self):
        super().__init__()
        self.image: Optional[QImage] = None
        self.points: List[QPointF] = []
        self.drawing = False                    # clicks add points until the first one is clicked again
        self.past: list = []
        self._held = -1
        self._mouse = QPointF()
        self.setMinimumSize(420, 380)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName("Outline of the token")

    def room(self) -> QRectF:
        return QRectF(0, 0, self.image.width(), self.image.height()) if self.image else QRectF(0, 0, BLANK, BLANK)

    def _view(self):
        room = self.room()
        k = min((self.width() - 16) / room.width(), (self.height() - 16) / room.height())
        return k, QPointF((self.width() - room.width() * k) / 2, (self.height() - room.height() * k) / 2)

    def to_px(self, q: QPointF) -> QPointF:
        k, at = self._view()
        return q * k + at

    def from_px(self, q: QPointF) -> QPointF:
        k, at = self._view()
        q, room = (q - at) / k, self.room()
        return QPointF(min(max(q.x(), 0.0), room.right()), min(max(q.y(), 0.0), room.bottom()))

    # ---- changes ----------------------------------------------------------------------------------------------------
    def remember(self):
        self.past.append((self.image, [QPointF(q) for q in self.points], self.drawing))
        del self.past[:-100]

    def undo(self):
        if self.past:
            self.image, self.points, self.drawing = self.past.pop()
            self._held = -1
            self._done()

    def put(self, points, image="same", drawing=False):
        self.remember()
        if not isinstance(image, str):
            self.image = image
        self.points, self.drawing = [QPointF(*p) for p in points], drawing
        self._done()

    def _done(self):
        self.update()
        self.changed.emit()

    # ---- the mouse --------------------------------------------------------------------------------------------------
    def _point_at(self, pos) -> int:
        far = [((self.to_px(q) - pos).manhattanLength(), i) for i, q in enumerate(self.points)]
        near = min(far, default=(1e9, -1))
        return near[1] if near[0] <= NEAR * 1.4 else -1

    def _line_at(self, pos) -> int:
        """The line under the mouse, as the index of the point after it; -1 for none."""
        best = (NEAR, -1)
        for i, b in enumerate(self.points):
            a, b = self.to_px(self.points[i - 1]), self.to_px(b)
            way = b - a
            long = QPointF.dotProduct(way, way)
            t = min(1.0, max(0.0, QPointF.dotProduct(pos - a, way) / long)) if long else 0.0
            off = pos - (a + way * t)
            best = min(best, (QPointF.dotProduct(off, off) ** 0.5, i))
        return best[1]

    def mousePressEvent(self, event):
        pos = event.position()
        at = self._point_at(pos)
        if event.button() == Qt.MouseButton.RightButton:
            if at >= 0 and (self.drawing or len(self.points) > 3):
                self.remember()
                del self.points[at]
                self._done()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.drawing:
            if at == 0 and len(self.points) >= 3:
                self.remember()
                self.drawing = False
            elif at < 0:
                self.remember()
                self.points.append(self.from_px(pos))
            self._done()
            return
        if at < 0 and (line := self._line_at(pos)) >= 0:
            self.remember()
            self.points.insert(line, self.from_px(pos))
            self._held = line
            self._done()
        elif at >= 0:
            self.remember()
            self._held = at

    def mouseMoveEvent(self, event):
        self._mouse = event.position()
        if self._held >= 0:
            self.points[self._held] = self.from_px(self._mouse)
            self.changed.emit()
        else:
            over = self._point_at(self._mouse) >= 0 or not self.drawing and self._line_at(self._mouse) >= 0
            self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.CrossCursor if self.drawing
                           else Qt.CursorShape.ArrowCursor)
        self.update()

    def mouseReleaseEvent(self, _event):
        self._held = -1

    def mouseDoubleClickEvent(self, event):
        if self.drawing and len(self.points) >= 3:              # the first of the two clicks has set the last point
            self.remember()
            self.drawing = False
            self._done()

    # ---- a photo from outside ---------------------------------------------------------------------------------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasImage() or any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        self.dropped.emit(files[0] if files else QImage(event.mimeData().imageData()))
        event.acceptProposedAction()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        k, at = self._view()
        room = QRectF(at, self.room().size() * k)
        if self.image:
            p.drawImage(room, self.image)
        else:
            p.setPen(QPen(ink(35), 1))
            for i in range(21):
                x, y = room.left() + room.width() * i / 20, room.top() + room.height() * i / 20
                p.drawLine(QPointF(x, room.top()), QPointF(x, room.bottom()))
                p.drawLine(QPointF(room.left(), y), QPointF(room.right(), y))
        shape = QPolygonF([self.to_px(q) for q in self.points])
        if not self.points and not self.drawing:
            p.setPen(ink())
            p.drawText(room.adjusted(30, 30, -30, -30), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       "Lay the token on a plain surface of another colour and take a photo straight from above.\n\n"
                       "Drop the photo here, paste it, or choose it below. You can also draw the outline by hand.")
        for pen in (QPen(QColor(255, 255, 255, 220), 4), QPen(hot(), 2)):          # seen on any photo
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush if self.drawing else hot(40))
            if self.drawing:
                p.drawPolyline(shape + QPolygonF([self._mouse]) if self.points else shape)
            else:
                p.drawPolygon(shape)
            p.setBrush(Qt.BrushStyle.NoBrush)
        for i, q in enumerate(shape):
            p.setPen(QPen(QColor(255, 255, 255), 1.5))
            p.setBrush(hot())
            r = 6.0 if self.drawing and i == 0 else 4.0
            p.drawEllipse(q, r, r)
        p.end()


class HoleView(QWidget):
    """The token and its hole as they get in the tray, with the side to measure."""

    def __init__(self):
        super().__init__()
        self.shape, self.wide, self.play = None, 25.0, 0.7
        self.setMinimumSize(220, 230)

    def paintEvent(self, _event):
        if not self.shape:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        form = tuple(self.shape)
        tall = self.wide * (max(y for _, y in form) - min(y for _, y in form))
        k = min((self.width() - 40) / (self.wide + 2 * self.play), (self.height() - 80) / (tall + 2 * self.play))
        middle = QPointF(self.width() / 2, (self.height() - 40) / 2)
        to = lambda x, y: middle + QPointF(x * k, -y * k)
        hole = tokens.hold(form, self.wide + 2 * self.play, tall + 2 * self.play, 2 * self.play)
        p.setPen(QPen(ink(), 1.5))
        p.setBrush(ink(30))
        for ring in hole.to_polygons():
            p.drawPolygon(QPolygonF([to(*q) for q in ring]))
        p.setPen(QPen(QColor(60, 108, 70), 1))
        p.setBrush(QColor(110, 185, 125))
        p.drawPolygon(QPolygonF([to(*q) for q in tokens.outline(form, self.wide, tall)]))
        y, x0, x1 = middle.y() + (tall / 2 + self.play) * k + 14, middle.x() - self.wide / 2 * k, middle.x() + self.wide / 2 * k
        p.setPen(QPen(hot(), 2))
        p.drawLine(QPointF(x0, y), QPointF(x1, y))
        for x in (x0, x1):
            p.drawLine(QPointF(x, y - 5), QPointF(x, y + 5))
        p.setPen(ink())
        text = f"Width {self.wide:g} mm   Height {tall:.1f} mm"
        p.drawText(QPointF((self.width() - QFontMetricsF(p.font()).horizontalAdvance(text)) / 2, y + 22), text)
        p.end()


class OutlineDialog(QDialog):
    def __init__(self, outline=None, width: float = 25.0, play: float = 0.7, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Shape of the token")
        self.quarter = 0
        self._outline = None
        self.canvas, self.hole = Canvas(), HoleView()
        self.canvas.changed.connect(self.refresh)
        self.canvas.dropped.connect(self.take)
        self.lbl = QLabel("")
        self.lbl.setWordWrap(True)
        self.sld_more, self.sld_smooth = self._slider(-100, 100, 0, "Less or more of the picture"), self._slider(0, 100, 30, "Smooth")
        for s in (self.sld_more, self.sld_smooth):
            s.valueChanged.connect(lambda _v: self.trace_again())
        self.spn_width, self.spn_play = self._spin(3, 200, width, 1), self._spin(0, 5, play, 2)
        self.spn_width.setToolTip("Measure the token between the two marks in the picture above. The height follows")
        self.spn_play.setToolTip("Air between the token and its hole on every side")
        self.btn_photo = self._button("Choose photo…", self.choose)
        self.btn_paste = self._button("Paste photo", self.paste)
        self.btn_draw = self._button("Draw by hand", self.draw)
        self.btn_undo = self._button("Undo", self.canvas.undo)
        self.btn_turn = self._button("Turn 90°", self.turn)
        row = QHBoxLayout()
        for b in (self.btn_photo, self.btn_paste, self.btn_draw, self.btn_undo):
            row.addWidget(b)
        row.addStretch(1)
        left = QVBoxLayout()
        left.addWidget(self.canvas, 1)
        left.addLayout(row)
        left.addWidget(self.lbl)
        form = QFormLayout()
        form.addRow("Width:", self.spn_width)
        form.addRow("Play around:", self.spn_play)
        form.addRow("Find more:", self.sld_more)
        form.addRow("Smoother:", self.sld_smooth)
        right = QVBoxLayout()
        right.addWidget(QLabel("The hole in the tray:"))
        right.addWidget(self.hole, 1)
        right.addWidget(self.btn_turn)
        right.addLayout(form)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        both = QHBoxLayout()
        both.addLayout(left, 1)
        both.addLayout(right)
        lay = QVBoxLayout(self)
        lay.addLayout(both, 1)
        lay.addWidget(self.buttons)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), self, self.canvas.undo)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Paste), self, self.paste)
        self._straight = True
        if outline:                                             # as it is in the tray: not straightened again
            k = 0.8 * BLANK / max(max(abs(v) for q in outline for v in q) * 2, 1e-6)
            self.canvas.points = [QPointF(BLANK / 2 + x * k, BLANK / 2 - y * k) for x, y in outline]
            self._straight = False
        self.resize(860, 600)
        self.refresh()

    def _slider(self, low, high, value, name) -> QSlider:
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(low, high)
        s.setValue(value)
        s.setAccessibleName(name)
        s.setTracking(False)
        return s

    def _spin(self, low, high, value, decimals) -> ExprDoubleSpinBox:
        s = ExprDoubleSpinBox()
        s.setRange(low, high)
        s.setDecimals(decimals)
        s.setSuffix(" mm")
        s.setValue(value)
        s.valueChanged.connect(lambda _v: self.refresh())
        return s

    def _button(self, text, slot) -> QPushButton:
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: slot())
        return b

    # ---- the result -------------------------------------------------------------------------------------------------
    def outline(self) -> Optional[list]:
        return self._outline

    def width_mm(self) -> float:
        return round(self.spn_width.value(), 2)

    def play(self) -> float:
        return round(self.spn_play.value(), 2)

    def refresh(self):
        points, canvas = [(q.x(), q.y()) for q in self.canvas.points], self.canvas
        self._outline = None
        if not canvas.drawing and len(points) >= 3 and (whole := trace.clean([(x, -y) for x, y in points])):
            lean = trace.lean(whole) if self._straight else 0.0
            self._outline = trace.outline(whole, lean + 90.0 * self.quarter, down=False)
        self.hole.shape, self.hole.wide, self.hole.play = copy.copy(self._outline), self.spn_width.value(), self.spn_play.value()
        self.hole.update()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self._outline is not None)
        self.btn_undo.setEnabled(bool(canvas.past))
        self.btn_turn.setEnabled(self._outline is not None)
        for s in (self.sld_more, self.sld_smooth):
            s.setEnabled(canvas.image is not None)
        self.lbl.setText("Click to set points around the token. Click the first point, or double-click, to finish." if canvas.drawing else
                         "Drag points to move them. Click on the line for a new point, right-click a point to remove it." if points else "")

    def turn(self):
        self.quarter = (self.quarter + 1) % 4
        self.refresh()

    # ---- where it comes from ----------------------------------------------------------------------------------------
    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Photo of the token", "", f"Pictures ({' '.join(KINDS)})")
        if path:
            self.take(path)

    def paste(self):
        data = QApplication.clipboard().mimeData()
        files = [u.toLocalFile() for u in data.urls() if u.isLocalFile()]
        if files or data.hasImage():
            self.take(files[0] if files else QApplication.clipboard().image())
        else:
            self.lbl.setText("There is no picture to paste.")

    def take(self, source):
        """A photo from a path or a picture: its outline is looked for at once."""
        image = source if isinstance(source, QImage) else read_photo(source)
        if image is None or image.isNull():
            self.lbl.setText("The picture could not be read. Save it as JPG or PNG and try again.")
            return
        if max(image.width(), image.height()) > SHOWN:
            image = image.scaled(SHOWN, SHOWN, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._straight, self.quarter = True, 0
        self._find(image)

    def trace_again(self):
        if self.canvas.image is not None:
            self._find(self.canvas.image)

    def _find(self, image):
        small = image.scaled(TRACED, TRACED, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        k = image.width() / small.width()
        got = trace.trace(pixels(small), self.sld_more.value() / 100.0, self.sld_smooth.value() / 100.0)
        self.canvas.put([(x * k, y * k) for x, y in got or ()], image, drawing=not got)
        if not got:
            self.lbl.setText("No token stands out from the surface. Try Find more, or click around the token yourself.")

    def draw(self):
        """By hand, on the photo if there is one."""
        self._straight, self.quarter = True, 0
        self.canvas.put([], drawing=True)
