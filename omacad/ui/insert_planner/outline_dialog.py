"""A token's own outline: traced in a photo, or drawn as points, with the hole it gets shown beside it."""
import copy
from typing import List, Optional

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QImageReader, QKeySequence, QPainter, QPainterPath, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton,
                               QSlider, QVBoxLayout, QWidget)

from omacad.model.game_insert import tokens, trace
from omacad.ui import theme
from omacad.ui.expr_spin import ExprDoubleSpinBox

SHOWN, TRACED = 1000, 360           # largest side of the photo on screen, and where the outline is looked for
BLANK = 400.0                       # the empty paper to draw on
NEAR = 9.0                          # pixels from a point or a line that take hold of it
LOUPE, LARGER = 62.0, 3.0          # radius of the loupe beside the mouse, and how much it enlarges
SMALLEST = 20                       # pixels, a smaller frame is a slip of the hand
CLOSEST = 12.0                      # how far one can zoom in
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
    cropped = Signal()

    def __init__(self):
        super().__init__()
        self.image: Optional[QImage] = None
        self.points: List[QPointF] = []
        self.drawing = False                    # clicks add points until the first one is clicked again
        self.past: list = []
        self.cropping = False                   # the next drag is a frame around what to keep
        self.zoom, self.moved = 1.0, QPointF()  # 1 shows all of it; how far it is moved from the middle
        self._held = -1
        self._mouse, self._over = QPointF(), False
        self._from: Optional[QPointF] = None    # where the middle button took hold
        self._corner: Optional[QPointF] = None  # first corner of the frame, in the photo's pixels
        self.setMinimumSize(420, 380)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName("Outline of the token")

    def room(self) -> QRectF:
        return QRectF(0, 0, self.image.width(), self.image.height()) if self.image else QRectF(0, 0, BLANK, BLANK)

    def _view(self):
        room = self.room()
        k = min((self.width() - 16) / room.width(), (self.height() - 16) / room.height()) * self.zoom
        return k, QPointF((self.width() - room.width() * k) / 2, (self.height() - room.height() * k) / 2) + self.moved

    def to_px(self, q: QPointF) -> QPointF:
        k, at = self._view()
        return q * k + at

    def from_px(self, q: QPointF) -> QPointF:
        k, at = self._view()
        q, room = (q - at) / k, self.room()
        return QPointF(min(max(q.x(), 0.0), room.right()), min(max(q.y(), 0.0), room.bottom()))

    def show_all(self):
        self.zoom, self.moved = 1.0, QPointF()
        self.update()

    def zoom_at(self, pos: QPointF, by: float):
        """What is under the mouse stays there."""
        k, at = self._view()
        there = (pos - at) / k
        self.zoom = min(CLOSEST, max(1.0, self.zoom * by))
        if self.zoom == 1.0:
            self.moved = QPointF()
        else:
            k, at = self._view()
            self.moved += pos - (there * k + at)
            self._keep_in_sight()
        self.update()

    def _keep_in_sight(self):
        """The photo cannot be moved out of the view."""
        k, _ = self._view()
        most = [max(0.0, (size * k - view) / 2 + 8) for size, view in ((self.room().width(), self.width()), (self.room().height(), self.height()))]
        self.moved = QPointF(min(most[0], max(-most[0], self.moved.x())), min(most[1], max(-most[1], self.moved.y())))

    # ---- changes ----------------------------------------------------------------------------------------------------
    def remember(self):
        self.past.append((self.image, [QPointF(q) for q in self.points], self.drawing))
        del self.past[:-100]

    def undo(self):
        if self.past:
            image = self.image
            self.image, self.points, self.drawing = self.past.pop()
            self._held, self.cropping = -1, False
            if self.image is not image:
                self.show_all()
            self._done()

    def put(self, points, image="same", drawing=False):
        self.remember()
        self.cropping = False
        if not isinstance(image, str):
            if image is not self.image:
                self.show_all()
            self.image = image
        self.points, self.drawing = [QPointF(*p) for p in points], drawing
        self._done()

    def crop(self, frame: QRectF) -> bool:
        """Only this part of the photo is left. The points follow; False when it is too small to be meant."""
        part = frame.normalized().intersected(self.room()).toAlignedRect().intersected(QRect(0, 0, self.image.width(), self.image.height()))
        if min(part.width(), part.height()) < SMALLEST:
            return False
        room, corner = QRectF(0, 0, part.width(), part.height()), QPointF(part.topLeft())
        points = [q - corner for q in self.points]
        points = [(min(max(q.x(), 0.0), room.right()), min(max(q.y(), 0.0), room.bottom())) for q in points]
        self.put(points, self.image.copy(part), self.drawing)
        return True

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
        pos = self._mouse = event.position()
        self._over = True
        if event.button() == Qt.MouseButton.MiddleButton:
            self._from = pos
            return
        if self.cropping:
            if event.button() == Qt.MouseButton.LeftButton:
                self._corner = self.from_px(pos)
            return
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
        before, self._mouse, self._over = self._mouse, event.position(), True
        if self._from is not None:
            self.moved += self._mouse - before
            self._keep_in_sight()
        elif self.cropping:
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif self._held >= 0:
            self.points[self._held] = self.from_px(self._mouse)
            self.changed.emit()
        else:
            over = self._point_at(self._mouse) >= 0 or not self.drawing and self._line_at(self._mouse) >= 0
            self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.CrossCursor if self.drawing
                           else Qt.CursorShape.ArrowCursor)
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self._from = None
        elif self.cropping and self._corner is not None:
            frame, self._corner = QRectF(self._corner, self.from_px(event.position())), None
            if self.crop(frame):
                self.cropped.emit()
        self._held = -1
        self.update()

    def wheelEvent(self, event):
        self._mouse, self._over = event.position(), True
        self.zoom_at(event.position(), 1.0015 ** event.angleDelta().y())
        event.accept()

    def leaveEvent(self, _event):
        self._over = False
        self.update()

    def resizeEvent(self, _event):
        self._keep_in_sight()

    def mouseDoubleClickEvent(self, event):
        if self.drawing and not self.cropping and event.button() == Qt.MouseButton.LeftButton and len(self.points) >= 3:     # the first of the two clicks has set the last point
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
        self._paint(p, *self._view())
        if not self.points and not self.drawing and not self.cropping:
            p.setPen(ink())
            p.drawText(QRectF(self.rect()).adjusted(40, 40, -40, -40), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       "Lay the token on a plain surface of another colour and take a photo straight from above.\n\n"
                       "Drop the photo here, paste it, or choose it below. You can also draw the outline by hand.")
        if self.cropping and self._corner is not None:
            keep = QRectF(self.to_px(self._corner), self.to_px(self.from_px(self._mouse))).normalized()
            around = QPainterPath()
            around.addRect(QRectF(self.rect()))
            around.addRect(keep)                                # what goes away is dimmed
            p.fillPath(around, QColor(0, 0, 0, 130))
            p.setPen(QPen(hot(), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(keep)
        if self.shows_loupe():
            self._paint_loupe(p)
        p.end()

    def shows_loupe(self) -> bool:
        return self._over and (self.drawing or self._held >= 0) and self._from is None

    def loupe_middle(self) -> QPointF:
        """Beside the mouse, on the side where there is room."""
        off, m = LOUPE + 24, self._mouse
        return QPointF(m.x() + off if m.x() + off + LOUPE < self.width() else m.x() - off,
                       m.y() - off if m.y() - off - LOUPE > 0 else m.y() + off)

    def _paint_loupe(self, p):
        """What is under the mouse, larger, with a cross where the point goes."""
        middle, k = self.loupe_middle(), self._view()[0] * LARGER
        ring = QPainterPath()
        ring.addEllipse(middle, LOUPE, LOUPE)
        p.save()
        p.setClipPath(ring)
        p.fillRect(ring.boundingRect(), self.palette().window())
        self._paint(p, k, middle - self.from_px(self._mouse) * k)
        p.setPen(QPen(QColor(0, 0, 0, 170), 1))
        for way in (QPointF(1, 0), QPointF(0, 1)):
            for side in (-1, 1):
                p.drawLine(middle + way * side * 7, middle + way * side * 24)
        p.restore()
        p.setPen(QPen(hot(), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(middle, LOUPE, LOUPE)

    def _paint(self, p, k, at):
        """Photo or paper with the outline on it, k times as large and with its corner at `at`."""
        room = QRectF(at, self.room().size() * k)
        if self.image:
            p.drawImage(room, self.image)
        else:
            p.setPen(QPen(ink(35), 1))
            for i in range(21):
                x, y = room.left() + room.width() * i / 20, room.top() + room.height() * i / 20
                p.drawLine(QPointF(x, room.top()), QPointF(x, room.bottom()))
                p.drawLine(QPointF(room.left(), y), QPointF(room.right(), y))
        shape = QPolygonF([q * k + at for q in self.points])
        for pen in (QPen(QColor(255, 255, 255, 220), 4), QPen(hot(), 2)):          # seen on any photo
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush if self.drawing else hot(40))
            if self.drawing:
                p.drawPolyline(shape + QPolygonF([self.from_px(self._mouse) * k + at]) if self.points and self._over else shape)
            else:
                p.drawPolygon(shape)
        for i, q in enumerate(shape):
            p.setPen(QPen(QColor(255, 255, 255), 1.5))
            p.setBrush(hot())
            r = 6.0 if self.drawing and i == 0 else 4.0
            p.drawEllipse(q, r, r)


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
        self.canvas.cropped.connect(self.after_crop)
        self._found: list = []                                  # as it was traced: points moved by hand are not thrown away
        self.lbl = QLabel("")
        self.lbl.setWordWrap(True)
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.lbl.setMinimumHeight(3 * self.lbl.fontMetrics().lineSpacing() + 4)      # the photo stays still when the text changes
        self.sld_more, self.sld_smooth = self._slider(-100, 100, 0, "Less or more of the picture"), self._slider(0, 100, 30, "Smooth")
        for s in (self.sld_more, self.sld_smooth):
            s.valueChanged.connect(lambda _v: self.trace_again())
        self.spn_width, self.spn_play = self._spin(3, 200, width, 1), self._spin(0, 5, play, 2)
        self.spn_width.setToolTip("Measure the token between the two marks in the picture above. The height follows")
        self.spn_play.setToolTip("Air between the token and its hole on every side")
        self.btn_photo = self._button("Choose photo…", self.choose)
        self.btn_paste = self._button("Paste photo", self.paste)
        self.btn_draw = self._button("Draw by hand", self.draw)
        self.btn_crop = self._button("Crop", self.crop)
        self.btn_crop.setCheckable(True)
        self.btn_crop.setToolTip("Drag a frame around the token to leave out the rest of the photo")
        self.btn_undo = self._button("Undo", self.canvas.undo)
        self.btn_turn = self._button("Turn 90°", self.turn)
        row = QHBoxLayout()
        for b in (self.btn_photo, self.btn_paste, self.btn_crop, self.btn_draw, self.btn_undo):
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
        self.btn_crop.setEnabled(canvas.image is not None)
        self.btn_crop.setChecked(canvas.cropping)
        self.btn_turn.setEnabled(self._outline is not None)
        for s in (self.sld_more, self.sld_smooth):
            s.setEnabled(canvas.image is not None)
        view = " Scroll to zoom in at the mouse, drag with the middle button to move the picture."
        self.lbl.setText("Drag a frame around the token. Esc: keep the whole photo." if canvas.cropping else
                         "Click to set points around the token. Click the first point, or double-click, to finish." + view if canvas.drawing else
                         "Drag points to move them. Click on the line for a new point, right-click a point to remove it." + view if points else "")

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
        self._found = list(self.canvas.points)
        if not got:
            self.lbl.setText("No token stands out from the surface. Try Find more, or click around the token yourself.")

    def crop(self):
        self.canvas.cropping = not self.canvas.cropping and self.canvas.image is not None
        self.canvas.setFocus()
        self.canvas.update()
        self.refresh()

    def after_crop(self):
        """The outline is looked for again in what is left, unless it was drawn or changed by hand. One step to undo."""
        past = self.canvas.past
        if past[-1][1] == self._found:
            self._find(self.canvas.image)
            del past[-1]

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.canvas.cropping:       # not out of the window
            self.crop()
            return
        super().keyPressEvent(event)

    def draw(self):
        """By hand, on the photo if there is one."""
        self._straight, self.quarter = True, 0
        self.canvas.put([], drawing=True)
