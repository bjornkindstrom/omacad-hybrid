"""A token's own outline: traced in a photo, or drawn as points, with the hole it gets shown beside it."""
import copy
import math
from dataclasses import replace
from typing import List, Optional

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QImageReader, QKeySequence, QPainter, QPainterPath, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QSlider, QVBoxLayout, QWidget)

from omacad import applog
from omacad.model.game_insert import curves, photo_square, tokens, trace
from omacad.model.game_insert import plan as P
from omacad.ui import theme
from omacad.ui.expr_spin import ExprDoubleSpinBox
from omacad.ui.insert_planner import fit_menu, photo_guide, true_size

SHOWN, TRACED = 1600, 500           # largest side of the photo on screen, and where the outline is looked for
BLANK = 400.0                       # the empty paper to draw on
NEAR = 9.0                          # pixels from a point or a line that take hold of it
LOUPE, LARGER = 62.0, 3.0          # radius of the loupe beside the mouse, and how much it enlarges
SMALLEST = 20                       # pixels, a smaller frame is a slip of the hand
FINE = 0.0008                       # part of the size: a curve is kept with as few points as this allows
SYMMETRY = {"None": None, "Left and right": "x", "Top and bottom": "y", "Both ways": "xy"}
SQUARE = "square"                   # `Canvas.upright` of a photo that the printed square has put right
SLANT = 25.0                        # degrees askew from which the token's side is seen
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


def picture(rgb: np.ndarray) -> QImage:
    rgb = np.ascontiguousarray(rgb)
    return QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format.Format_RGB888).copy()


RULED = QColor(24, 150, 120)         # measured lines


class LengthField(ExprDoubleSpinBox):
    """The length of a measured line, typed on the line. Enter does not close the window, Escape leaves it as it was."""
    left = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.left.emit()
        else:
            super().keyPressEvent(event)
        event.accept()


class Canvas(QWidget):
    """The photo with the outline on it. Points are in the photo's pixels, or on a blank paper of 400 x 400."""
    changed = Signal()
    dropped = Signal(object)
    cropped = Signal()
    measured = Signal(int, float)               # a line got a length; the number of lines for a new one

    def __init__(self):
        super().__init__()
        self.measures: list = []                # (x, y, x, y, mm): measured on the token itself
        self.measuring = False                  # the next drag is a line to measure
        self._ruler: Optional[tuple] = None     # the line being drawn, or waiting for its length: (from, to)
        self._asked = -1                        # which line the field is for
        self.field = LengthField(self)
        self.field.setRange(0.0, 999.0)
        self.field.setDecimals(2)
        self.field.setSuffix(" mm")
        self.field.setKeyboardTracking(False)
        self.field.setAccessibleName("Measured length")
        self.field.editingFinished.connect(self._typed)
        self.field.left.connect(self.stop_asking)
        self.field.hide()
        self.image: Optional[QImage] = None
        self.points: List[QPointF] = []
        self.drawing = False                    # clicks add points until the first one is clicked again
        self.corners: List[Optional[bool]] = [] # for each point: a corner, a soft turn, or None: goes by the shape
        self.mirror: Optional[curves.Mirror] = None     # then `points` is only the drawn side, from line to line
        self.source = None                      # the whole outline that the drawn side was cut from: (points, corners)
        self.past: list = []
        self.upright: Optional[bool] = None     # the photo is straightened; False: found but as it was taken; None: neither
        self.cropping = False                   # the next drag is a frame around what to keep
        self.zoom, self.moved = 1.0, QPointF()  # 1 shows all of it; how far it is moved from the middle
        self._held, self._copy, self._moving = -1, (), False    # the point in hand, its image, and whether it has moved
        self._line: Optional[tuple] = None      # the line in hand: ("move", 0) or ("turn", way), and the outline it cuts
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
        self.past.append((self.image, [QPointF(q) for q in self.points], self.drawing, self.upright, list(self.corners), self.mirror, self.source, list(self.measures)))
        del self.past[:-100]

    def undo(self):
        if self.past:
            image = self.image
            self.image, self.points, self.drawing, self.upright, self.corners, self.mirror, self.source, self.measures = self.past.pop()
            self.stop_asking()
            self._held, self._line, self.cropping = -1, None, False
            if self.image is not image:
                self.show_all()
            self._done()

    def put(self, points, image="same", drawing=False, upright="same", corners=None, mirror=None, source=None, measures=None):
        self.remember()
        self.stop_asking()
        if upright != "same":
            self.upright = upright
        self.cropping = False
        if not isinstance(image, str):
            if image is not self.image:
                self.show_all()
                self.measures = []
            self.image = image
        if measures is not None:
            self.measures = list(measures)
        self.points, self.drawing = [QPointF(*p) for p in points], drawing
        self.corners = list(corners or [None] * len(self.points))
        self.mirror, self.source, self._held, self._line = mirror, source, -1, None
        self._done()

    def spots(self) -> list:
        """The points all around as (x, y), each with the drawn point it is, and the lines it is reflected in."""
        mine = [(q.x(), q.y()) for q in self.points]
        return self.mirror.whole(mine) if self.mirror and not self.drawing else [(p, i, ()) for i, p in enumerate(mine)]

    def all_around(self):
        """The whole outline as points to move, and which of them are corners."""
        got = self.spots()
        return [p for p, _, _ in got], [self.corners[i] for _, i, _ in got]

    def curve(self) -> list:
        """The whole outline, with its curves."""
        return curves.smooth(*self.all_around())

    def reflected(self, mirror: Optional[curves.Mirror]):
        """The outline with other lines, or without any. One step. False: the lines do not go through it."""
        if self.drawing or not self.points:
            points = [(q.x(), q.y()) for q in self.points]
            if mirror and points:
                mirror = mirror.facing(points[0])
                points = [mirror.fold(p) for p in points]
            self.put(points, drawing=self.drawing, corners=self.corners, mirror=mirror)
            return True
        whole = self.source or self.all_around()
        if mirror is None:                                      # what is seen stays, and can be moved one point at a time
            points, corners = self.all_around()
            self.put(points, corners=corners)
            return True
        got = mirror.cut(*whole)
        if got is None:
            return False
        self.put(got[0], corners=got[1], mirror=mirror, source=whole)
        return True

    def crop(self, frame: QRectF) -> bool:
        """Only this part of the photo is left. The points follow; False when it is too small to be meant."""
        part = frame.normalized().intersected(self.room()).toAlignedRect().intersected(QRect(0, 0, self.image.width(), self.image.height()))
        if min(part.width(), part.height()) < SMALLEST:
            return False
        room, corner = QRectF(0, 0, part.width(), part.height()), QPointF(part.topLeft())
        points = [q - corner for q in self.points]
        points = [(min(max(q.x(), 0.0), room.right()), min(max(q.y(), 0.0), room.bottom())) for q in points]
        mirror = self.mirror and replace(self.mirror, x=self.mirror.x - corner.x(), y=self.mirror.y - corner.y())
        self.put(points, self.image.copy(part), self.drawing, corners=self.corners, mirror=mirror,
                 measures=[(a - corner.x(), b - corner.y(), c - corner.x(), d - corner.y(), mm) for a, b, c, d, mm in self.measures])
        return True

    # ---- measured lines ---------------------------------------------------------------------------------------------
    def labels(self, lines=None) -> List[QRectF]:
        """Where the lengths are written, on the screen: in the middle of the line, or further along when another one is there."""
        wide, tall = QFontMetricsF(self.font()).horizontalAdvance("000.00 mm") + 10, QFontMetricsF(self.font()).height() + 6
        out: List[QRectF] = []
        for line in self.measures if lines is None else lines:
            a, b = self.to_px(QPointF(*line[:2])), self.to_px(QPointF(*line[2:4]))
            rooms = []
            for t in (0.5, 0.35, 0.65, 0.2, 0.8):
                at = a + (b - a) * t
                rooms.append(QRectF(min(max(at.x() - wide / 2, 2.0), self.width() - wide - 2),
                                    min(max(at.y() - tall / 2, 2.0), self.height() - tall - 2), wide, tall))
            out.append(next((q for q in rooms if not any(q.intersects(o) for o in out)), rooms[0]))
        return out

    def _label_under(self, pos) -> int:
        return next((i for i, room in enumerate(self.labels()) if room.contains(pos)), -1)

    def _ruler_end(self, pos) -> QPointF:
        """A point of the outline close by, else where the mouse is; nearly level or upright lines become so."""
        at, copy = self._point_at(pos)
        if at >= 0:
            q = (self.points[at].x(), self.points[at].y())
            return QPointF(*(self.mirror.reflect(q, copy) if self.mirror else q))
        q = self.from_px(pos)
        if self._ruler:
            way = q - self._ruler[0]
            if abs(way.y()) < 0.035 * abs(way.x()):
                q.setY(self._ruler[0].y())
            elif abs(way.x()) < 0.035 * abs(way.y()):
                q.setX(self._ruler[0].x())
        return q

    def ask(self, i: int):
        """The field for the length of line i, or of the new one that was just drawn."""
        new = i == len(self.measures)
        line = (self._ruler[0].x(), self._ruler[0].y(), self._ruler[1].x(), self._ruler[1].y()) if new else self.measures[i]
        self._asked = i
        at = self.labels(self.measures[:i] + [line])[i]
        self.field.setValue(0.0 if new else line[4])
        self.field.adjustSize()
        self.field.move(int(min(at.x(), self.width() - self.field.width() - 2)), int(min(at.y(), self.height() - self.field.height() - 2)))
        self.field.show()
        self.field.setFocus()
        self.field.selectAll()

    def _typed(self):
        i, value = self._asked, self.field.value()
        if i >= 0 and value > 0 and (i == len(self.measures) or abs(value - self.measures[i][4]) > 0.004):
            self._asked = -1
            self.measured.emit(i, value)
        self.stop_asking()

    def stop_asking(self):
        self._asked, self._ruler = -1, None
        self.field.hide()
        self.update()

    def with_length(self, i: int, value: float) -> list:
        """The measured lines when line i has this length."""
        line = (self._ruler[0].x(), self._ruler[0].y(), self._ruler[1].x(), self._ruler[1].y()) if i == len(self.measures) else self.measures[i][:4]
        return self.measures[:i] + [(*line, value)] + self.measures[i + 1:]

    def _paint_measures(self, p):
        lines = [(QPointF(*m[:2]), QPointF(*m[2:4])) for m in self.measures]
        for a, b in lines + ([self._ruler] if self._ruler else []):
            a, b = self.to_px(a), self.to_px(b)
            way = b - a
            long = math.hypot(way.x(), way.y()) or 1.0
            tick = QPointF(-way.y(), way.x()) * (6 / long)
            for pen in (QPen(QColor(255, 255, 255, 220), 4), QPen(RULED, 2)):
                p.setPen(pen)
                p.drawLine(a, b)
                for end in (a, b):
                    p.drawLine(end - tick, end + tick)
        for m, room in zip(self.measures, self.labels()):       # above all lines
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(RULED)
            p.drawRoundedRect(room, 4, 4)
            p.setPen(QColor(255, 255, 255))
            p.drawText(room, Qt.AlignmentFlag.AlignCenter, f"{m[4]:g} mm")

    def _done(self):
        self.update()
        self.changed.emit()

    # ---- the mouse --------------------------------------------------------------------------------------------------
    def _point_at(self, pos):
        """The point under the mouse and the image of it that was hit; -1 for none."""
        far = [((self.to_px(QPointF(*q)) - pos).manhattanLength(), i, copy) for q, i, copy in self.spots()]
        near = min(far, default=(1e9, -1, ()))
        return near[1:] if near[0] <= NEAR * 1.4 else (-1, ())

    def _line_at(self, pos):
        """The outline under the mouse, as the place a new point gets among the drawn ones, and the image that was hit; -1 for none."""
        spots, best = self.spots(), (NEAR, -1)
        pieces = curves.bend(*self.all_around())
        for i, piece in enumerate(pieces):
            way = [self.to_px(QPointF(*q)) for q in piece + [spots[(i + 1) % len(spots)][0]]]
            best = min([best] + [(_far(pos, a, b), i) for a, b in zip(way, way[1:])])
        if best[1] < 0:
            return -1, ()
        (_, a, copy), (_, b, other) = spots[best[1]], spots[(best[1] + 1) % len(spots)]
        last = len(self.points) - 1
        if self.mirror is None:
            return a + 1, ()
        if a != b:                                              # a point on a line belongs to both of its sides
            return max(a, b), copy if a not in (0, last) else other if b not in (0, last) else max(copy, other, key=len)
        return (last + 1 if a == last else 0), copy             # straight across a line

    def handles(self) -> list:
        """Where the lines of symmetry are taken hold of, on the screen: the middle moves them, the ends turn them."""
        if not self.mirror:
            return []
        m, k = self.mirror, self._view()[0]
        middle, spots = QPointF(m.x, m.y), [QPointF(*p) for p, _, _ in self.spots()]
        out = [("move", 0, self.to_px(middle))]
        for i, n in enumerate(m.across):
            along = QPointF(-n[1], n[0])
            for way in (-1, 1):
                far = max([QPointF.dotProduct(q - middle, along) * way * k for q in spots] or [0.0]) if not self.drawing else 0.0
                far = far + 28 if far > 0 else 0.4 * min(self.width(), self.height())
                at = self.to_px(middle) + along * way * far
                out.append(("turn", (i, way), QPointF(min(max(at.x(), 10.0), self.width() - 10.0), min(max(at.y(), 10.0), self.height() - 10.0))))
        return out

    def _handle_at(self, pos):
        return next(((kind, way) for kind, way, at in self.handles() if (at - pos).manhattanLength() <= NEAR * 1.4), None)

    def _move_line(self, pos):
        (kind, way), whole, was = self._line
        q = self.from_px(pos)
        if kind == "move":
            new = replace(self.mirror, x=q.x(), y=q.y())
        else:
            n = replace(self.mirror, angle=0.0).across[way[0]]
            dx, dy = (q.x() - self.mirror.x) * way[1], (q.y() - self.mirror.y) * way[1]
            if math.hypot(dx, dy) < 1e-6:
                return
            angle = math.degrees(math.atan2(dy, dx) - math.atan2(n[0], -n[1]))
            angle = (angle + 180.0) % 360.0 - 180.0
            if abs(angle) > 45.0:
                return                                          # the other way of symmetry is chosen in the list
            new = replace(self.mirror, angle=0.0 if abs(angle) < 1.0 else angle)
        if self.drawing:
            self.points = [QPointF(*self._ends_on(new, i, new.keep(p))) for i, p in enumerate(was)]
        elif whole[0]:
            got = new.cut(*whole)
            if got is None:
                return
            self.points, self.corners = [QPointF(*p) for p in got[0]], got[1]
            self.source = whole
        self.mirror = new

    def _ends_on(self, new, i, p):
        """The first point stays on the line it was set on."""
        old, q = self.mirror, self.points[i]
        for line in range(len(old.mode)):
            if i == 0 and abs(old.off(line, (q.x(), q.y()))) < 1e-6:
                p = new.onto(p, line)
        return p

    def _drag(self, i, q):
        """Point i to q, on its own side. An end that is on a line slides along it."""
        old, p = self.points[i], (q.x(), q.y())
        m = self.mirror
        if m:
            p = m.keep(m.reflect(p, self._copy))
            if i in (0, len(self.points) - 1):
                for line in range(len(m.mode)):
                    if abs(m.off(line, (old.x(), old.y()))) < 1e-6:
                        p = m.onto(p, line)
        self.points[i] = QPointF(*p)

    def _draw_to(self, pos):
        """One more point. With symmetry only one side is drawn: a point close to a line is set on it, and the second one there ends it."""
        q, m = self.from_px(pos), self.mirror
        if not m:
            self.points.append(q)
            self.corners.append(None)
            return
        for i, line in enumerate(m.mode):                       # the first point beside a line says which side is drawn
            if all(abs(m.off(i, (old.x(), old.y()))) < 1e-6 for old in self.points) and m.off(i, (q.x(), q.y())) * self._view()[0] < -NEAR:
                m = replace(m, sides=tuple(-v if "xy"[n] == line else v for n, v in enumerate(m.sides)))
        self.mirror = m
        p, k = m.fold((q.x(), q.y())), self._view()[0]
        on = [i for i in range(len(m.mode)) if m.off(i, p) * k <= NEAR]
        for i in on:
            p = m.onto(p, i)
        first = self.points[0] if self.points else None
        self.points.append(QPointF(*p))
        self.corners.append(None)
        if first is not None and on and len(self.points) >= 3 - (len(m.mode) - 1):
            begun = [i for i in range(len(m.mode)) if abs(m.off(i, (first.x(), first.y()))) < 1e-6]
            if len(m.mode) == 1 or [i for i in on if i not in begun]:
                self.drawing = False

    def _enough(self) -> bool:
        return len(self.points) >= (2 if self.mirror else 3)

    def mousePressEvent(self, event):
        pos = self._mouse = event.position()
        self._over, self._moving = True, False
        if event.button() == Qt.MouseButton.MiddleButton:
            self._from = pos
            return
        if self.cropping:
            if event.button() == Qt.MouseButton.LeftButton:
                self._corner = self.from_px(pos)
            return
        if (label := self._label_under(pos)) >= 0 and not self.drawing:
            if event.button() == Qt.MouseButton.RightButton:
                self.remember()
                del self.measures[label]
                self._done()
            elif event.button() == Qt.MouseButton.LeftButton:
                self.ask(label)
            return
        if self.measuring and event.button() == Qt.MouseButton.LeftButton:
            self.stop_asking()
            start = self._ruler_end(pos)
            self._ruler, self._held, self._line = (start, start), -1, None
            self.update()
            return
        at, copy = self._point_at(pos)
        if event.button() == Qt.MouseButton.RightButton:
            if at >= 0 and (self.drawing or len(self.points) > (2 if self.mirror else 3)):
                self.remember()
                self.source = None
                del self.points[at], self.corners[at]
                self._done()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if at < 0 and (line := self._handle_at(pos)):
            self._line = (line, self.source or self.all_around(), [(q.x(), q.y()) for q in self.points])
            return
        if self.drawing:
            if at == 0 and self._enough():
                self.remember()
                self.drawing = False
            elif at < 0:
                self.remember()
                self._draw_to(pos)
            self._done()
            return
        if at >= 0:
            self._held, self._copy = at, copy
            return
        line, copy = self._line_at(pos)
        if line >= 0:
            self.remember()
            self.source, q = None, self.from_px(pos)
            q = (q.x(), q.y())
            self.points.insert(line, QPointF(*(self.mirror.keep(self.mirror.reflect(q, copy)) if self.mirror else q)))
            self.corners.insert(line, None)
            self._held, self._copy, self._moving = line, copy, True
            self._done()

    def mouseMoveEvent(self, event):
        before, self._mouse, self._over = self._mouse, event.position(), True
        if self._from is not None:
            self.moved += self._mouse - before
            self._keep_in_sight()
        elif self.cropping:
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif self.measuring:
            self.setCursor(Qt.CursorShape.CrossCursor)
            if self._ruler and event.buttons() & Qt.MouseButton.LeftButton and self._asked < 0:
                self._ruler = (self._ruler[0], self._ruler_end(self._mouse))
        elif self._held >= 0 or self._line:
            if not self._moving:
                self.remember()
                self._moving = True
            if self._line:
                self._move_line(self._mouse)
            else:
                self.source = None
                self._drag(self._held, self.from_px(self._mouse))
            self.changed.emit()
        else:
            over = self._point_at(self._mouse)[0] >= 0 or self._handle_at(self._mouse) or not self.drawing and self._line_at(self._mouse)[0] >= 0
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
        elif self._ruler and self._asked < 0:
            end = self._ruler_end(event.position())
            self._ruler = (self._ruler[0], end)
            way = self.to_px(end) - self.to_px(self._ruler[0])
            if way.manhattanLength() > 2 * NEAR:
                self.ask(len(self.measures))
            else:                                               # a slip of the hand
                self._ruler = None
        self._held, self._line = -1, None
        self.update()

    def wheelEvent(self, event):
        self._mouse, self._over = event.position(), True
        self.stop_asking()
        self.zoom_at(event.position(), 1.0015 ** event.angleDelta().y())
        event.accept()

    def leaveEvent(self, _event):
        self._over = False
        self.update()

    def resizeEvent(self, _event):
        self._keep_in_sight()

    def mouseDoubleClickEvent(self, event):
        if self.cropping or self.measuring or self._label_under(event.position()) >= 0 or event.button() != Qt.MouseButton.LeftButton:
            return
        if self.drawing:                                        # the first of the two clicks has set the last point
            if self._enough():
                self.remember()
                self.drawing = False
                self._done()
            return
        at, copy = self._point_at(event.position())
        if at >= 0:                                             # corner or curve
            self.remember()
            sharp = self.corners[at] if self.corners[at] is not None else self.is_corner(at)
            self.corners[at], self.source = not sharp, None
            self._done()

    def is_corner(self, i) -> bool:
        spots = self.spots()
        points, corners = self.all_around()
        k = next(k for k, spot in enumerate(spots) if spot[1] == i)
        return curves.sharp(points, corners)[k]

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
                       "Lay the token on a plain surface of another colour and take a photo straight from above. With the printed square beside it "
                       "nothing has to be measured: see Photo guide.\n\n"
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
        for kind, _, q in self.handles():
            p.setPen(QPen(QColor(255, 255, 255), 1.5))
            p.setBrush(QColor(214, 64, 110))
            if kind == "move":
                p.drawPolygon(QPolygonF([q + QPointF(*d) for d in ((-8, 0), (0, -8), (8, 0), (0, 8))]))
            else:
                p.drawEllipse(q, 6, 6)
        self._paint_measures(p)
        if self.shows_loupe():
            self._paint_loupe(p)
        p.end()

    def shows_loupe(self) -> bool:
        return self._over and (self.drawing or self._held >= 0 or self._ruler is not None and self._asked < 0) and self._from is None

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
        spots = self.spots()
        shape = QPolygonF([QPointF(*q) * k + at for q in ([q for q, _, _ in spots] if self.drawing else self.curve())])
        if self.mirror:
            self._paint_lines(p, k, at, room)
        for pen in (QPen(QColor(255, 255, 255, 220), 4), QPen(hot(), 2)):          # seen on any photo
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush if self.drawing else hot(40))
            if self.drawing:
                p.drawPolyline(shape + QPolygonF([self.from_px(self._mouse) * k + at]) if self.points and self._over else shape)
            else:
                p.drawPolygon(shape)
        sharp = [] if self.drawing else curves.sharp(*self.all_around())
        for n, (q, i, copy) in enumerate(spots):
            q = QPointF(*q) * k + at
            p.setPen(QPen(QColor(255, 255, 255), 1.5))
            p.setBrush(hot(110 if copy else 255))               # the side that follows by itself is paler
            r = 6.0 if self.drawing and i == 0 else 4.0
            if sharp and sharp[n]:
                p.drawRect(QRectF(q.x() - r + 0.5, q.y() - r + 0.5, 2 * r - 1, 2 * r - 1))
            else:
                p.drawEllipse(q, r, r)

    def _paint_lines(self, p, k, at, room):
        """The lines of symmetry, and while one side is drawn, what the other side becomes."""
        m, middle, far = self.mirror, QPointF(self.mirror.x, self.mirror.y) * k + at, room.width() + room.height()
        p.save()
        p.setClipRect(room, Qt.ClipOperation.IntersectClip)
        for n in m.across:
            along = QPointF(-n[1], n[0]) * far
            for pen in (QPen(QColor(255, 255, 255, 200), 3), QPen(QColor(214, 64, 110), 1.5, Qt.PenStyle.DashLine)):
                p.setPen(pen)
                p.drawLine(middle - along, middle + along)
        p.restore()
        if self.drawing and self.points:
            mine = [(q.x(), q.y()) for q in self.points]
            if self._over:
                q = self.from_px(self._mouse)
                mine.append(m.fold((q.x(), q.y())))
            p.setPen(QPen(hot(150), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for copy in ((0,),) if len(m.mode) == 1 else ((0,), (1,), (0, 1)):
                p.drawPolyline(QPolygonF([QPointF(*m.reflect(q, copy)) * k + at for q in mine]))


def _far(pos, a, b) -> float:
    way = b - a
    long = QPointF.dotProduct(way, way)
    t = min(1.0, max(0.0, QPointF.dotProduct(pos - a, way) / long)) if long else 0.0
    off = pos - (a + way * t)
    return QPointF.dotProduct(off, off) ** 0.5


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
    WIDE = "Measure the token between the two marks in the picture above"

    def __init__(self, outline=None, width: float = 25.0, play: float = 0.7, parent=None, handles=None, name: str = "Token", shapes=None):
        super().__init__(parent)
        self.setWindowTitle("Shape of the token")
        self.quarter, self.name = 0, name
        self.shapes = shapes                                    # `recipes.Shapes`, or None: nothing is kept
        self._before: list = []                                 # what undo brings back with the outline that a saved shape replaced
        self._lean = 0.0
        self._outline, self._fine, self._turn = None, [], 0.0
        self.canvas, self.hole = Canvas(), HoleView()
        self.canvas.changed.connect(self.refresh)
        self.canvas.dropped.connect(self.take)
        self.canvas.cropped.connect(self.after_crop)
        self._kinds: list = []
        self._found: list = []                                  # as it was traced: points moved by hand are not thrown away
        self.lbl = QLabel("")
        self.lbl.setWordWrap(True)
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.lbl.setMinimumHeight(3 * self.lbl.fontMetrics().lineSpacing() + 4)      # the photo stays still when the text changes
        self.sld_more, self.sld_smooth = self._slider(-100, 100, 0, "Less or more of the picture"), self._slider(0, 100, 30, "Smooth")
        for s in (self.sld_more, self.sld_smooth):
            s.valueChanged.connect(lambda _v: self.trace_again())
        self.spn_width, self.spn_play = self._spin(3, 200, width, 1), self._spin(0, 5, play, 2)
        self.spn_width.setToolTip(self.WIDE)
        self.spn_height = self._spin(1, 400, width, 1)
        self.spn_height.valueChanged.disconnect()
        self.spn_height.setKeyboardTracking(False)
        self.spn_height.valueChanged.connect(self.height_typed)
        self.spn_height.setToolTip("Follows the photo. Measure it and type what it is: a photo taken from the side is pulled right")
        self.canvas.measured.connect(self.length_typed)
        self.spn_play.setToolTip("Air between the token and its hole on every side")
        self.btn_photo = self._button("Choose photo…", self.choose)
        self.btn_paste = self._button("Paste photo", self.paste)
        self.btn_guide = self._button("Photo guide…", lambda: photo_guide.PhotoGuide(self).exec())
        self.btn_guide.setToolTip("How to take the photo, and a square to print and lay beside the token: then its size comes from the photo")
        self.btn_draw = self._button("Draw by hand", self.draw)
        self.btn_crop = self._button("Crop", self.crop)
        self.btn_crop.setCheckable(True)
        self.btn_crop.setToolTip("Drag a frame around the token to leave out the rest of the photo")
        self.btn_straight = self._button("Straighten", self.straighten)
        self.btn_straight.setToolTip("Turn the photo and take away the slant of the camera, so that the token's sides are level and upright. "
                                     "Done by itself with a new photo; Undo shows it as it was taken")
        self.cmb_mirror = QComboBox()
        self.cmb_mirror.addItems(list(SYMMETRY))
        self.cmb_mirror.setAccessibleName("Symmetry")
        self.cmb_mirror.setToolTip("Only one side is drawn or changed, the other follows. Drag the red square to move the line, "
                                   "its ends to turn it")
        self.cmb_mirror.activated.connect(lambda _i: self.symmetry())
        self.btn_side = self._button("Use the other side", self.other_side)
        self.btn_side.setToolTip("The side that is copied to the other one")
        self.btn_undo = self._button("Undo", self.undo)
        self.btn_turn = self._button("Turn 90°", self.turn)
        self.btn_measure = self._button("Measure", self.measure)
        self.btn_measure.setCheckable(True)
        self.btn_measure.setToolTip("Drag from one point to another on the photo and type how far it is on the token itself. With three or more "
                                    "lines in different places the slant of the camera is taken away")
        self.btn_test = self._button("Test print…", self.test_print)
        self.btn_test.setToolTip(fit_menu.TIP)
        self.btn_true = self._button("Show 1:1…", self.show_true_size)
        self.btn_true.setToolTip(true_size.TIP)
        for b in (self.btn_crop, self.btn_measure):             # it shows that the mouse does something else now
            b.setStyleSheet(f"QPushButton:checked {{ border: 2px solid {hot().name()}; }}")
        row = QHBoxLayout()
        for b in (self.btn_guide, self.btn_photo, self.btn_paste, self.btn_crop, self.btn_straight, self.btn_draw, self.btn_undo):
            row.addWidget(b)
        row.addStretch(1)
        left = QVBoxLayout()
        left.addWidget(self.canvas, 1)
        left.addLayout(row)
        left.addWidget(self.lbl)
        form = QFormLayout()
        form.addRow("Width:", self.spn_width)
        form.addRow("Height:", self.spn_height)
        form.addRow("Play around:", self.spn_play)
        form.addRow("Symmetry:", self.cmb_mirror)
        form.addRow(self.btn_side)
        form.addRow("Find more:", self.sld_more)
        form.addRow("Smoother:", self.sld_smooth)
        right = QVBoxLayout()
        right.addWidget(QLabel("The hole in the tray:"))
        right.addWidget(self.hole, 1)
        pair = QHBoxLayout()
        pair.addWidget(self.btn_turn)
        pair.addWidget(self.btn_measure)
        right.addLayout(pair)
        right.addLayout(form)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        both = QHBoxLayout()
        both.addLayout(left, 1)
        both.addLayout(right)
        lay = QVBoxLayout(self)
        lay.addLayout(both, 1)
        lay.addWidget(self._shelf())
        last = QHBoxLayout()
        last.addWidget(self.btn_true)
        last.addWidget(self.btn_test)
        last.addWidget(self.buttons, 1)
        lay.addLayout(last)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), self, self.undo)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Paste), self, self.paste)
        self._straight = True
        if outline:                                             # as it is in the tray: not straightened again
            points, self.canvas.corners, self.canvas.mirror = self._on_paper(outline, handles)
            self.canvas.points = [QPointF(*p) for p in points]
            self._straight = False
        self.resize(900, 680 if shapes else 640)
        self._show_shapes()
        self.refresh()

    @staticmethod
    def _on_paper(outline, handles) -> tuple:
        """(points, corners, line of symmetry) of a token's outline in the middle of the blank paper."""
        k = 0.8 * BLANK / max(max(abs(v) for q in outline for v in q) * 2, 1e-6)
        handles = handles or {"points": outline, "corners": [True] * len(outline)}
        points, corners = [(BLANK / 2 + x * k, BLANK / 2 - y * k) for x, y in handles["points"]], list(handles["corners"])
        if handles.get("mirror"):
            mirror = curves.Mirror(handles["mirror"], BLANK / 2, BLANK / 2)
            if got := mirror.cut(points, corners):
                return *got, mirror
        return points, corners, None

    # ---- shapes kept by name ----------------------------------------------------------------------------------------
    def _shelf(self) -> QWidget:
        """The row where the shape is given a name and saved, and saved ones are opened."""
        shelf, self.saved = QWidget(), QWidget()
        self.txt_shape = QLineEdit()
        self.txt_shape.setAccessibleName("Name of the shape")
        self.txt_shape.setPlaceholderText("Name of the shape")
        self.txt_shape.textChanged.connect(lambda _t: self._name_shape())
        self.btn_save = self._button("Save shape", self.save_shape)
        self.btn_save.setToolTip("Keeps the outline with its size and play, to use for other tokens and in other games")
        self.cmb_shapes = QComboBox()
        self.cmb_shapes.setAccessibleName("Saved shapes")
        self.cmb_shapes.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_shapes.setMinimumContentsLength(14)
        self.btn_open = self._button("Open", self.open_shape)
        self.btn_open.setToolTip("In place of the outline above. Undo brings that one back")
        self.btn_remove = self._button("Remove…", self.remove_shape)
        inner = QHBoxLayout(self.saved)
        inner.addWidget(QLabel("Saved shapes:"))
        inner.addWidget(self.cmb_shapes, 1)
        inner.addWidget(self.btn_open)
        inner.addWidget(self.btn_remove)
        row = QHBoxLayout(shelf)
        for lay in (inner, row):
            lay.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.txt_shape, 1)
        row.addWidget(self.btn_save)
        row.addWidget(self.saved, 1)
        shelf.setVisible(self.shapes is not None)
        return shelf

    def _show_shapes(self, chosen: str = ""):
        names = self.shapes.names() if self.shapes else []
        self.cmb_shapes.clear()
        self.cmb_shapes.addItems(names)
        self.cmb_shapes.setCurrentIndex(max(0, self.cmb_shapes.findText(chosen)) if names else -1)
        self.saved.setVisible(bool(names))
        self._name_shape()

    def _name_shape(self):
        name = self.txt_shape.text().strip()
        self.btn_save.setText("Replace" if name and self.shapes and self.shapes.match(name) else "Save shape")
        self.btn_save.setEnabled(bool(name) and self._outline is not None)

    def save_shape(self):
        name = self.txt_shape.text().strip()
        if not name or not self.outline():
            return
        try:
            self.shapes.save(name, {"outline": [list(p) for p in self.outline()], "handles": self.handles(), "w": self.width_mm(), "play": self.play()})
        except OSError as exc:
            QMessageBox.warning(self, "Shape of the token", f"The shape could not be saved: {exc}")
            return
        self._show_shapes(name)
        self.lbl.setText(f"✅ Saved as “{name}”. It is under Saved shapes here, for any token.")

    def open_shape(self):
        name = self.cmb_shapes.currentText()
        try:
            got = self.shapes.load(name)
            points, corners, mirror = self._on_paper(got["outline"], got["handles"])
            if len(points) != len(corners):
                raise ValueError("its points do not go together")
        except Exception as exc:                                # a file that was changed or damaged must not stop the tool
            applog.log("ERROR", f"Shape {name} could not be opened: {exc!r}")
            QMessageBox.warning(self, "Shape of the token", f"“{name}” could not be opened: {exc}")
            return
        before = self.quarter, self._straight, self.spn_width.value(), self.spn_play.value()
        self.quarter, self._straight = 0, False
        self.canvas.put(points, None, corners=corners, mirror=mirror, upright=None)
        self._before.append((self.canvas.past[-1], before))
        self._sizes(got["w"], got["play"])
        self.txt_shape.setText(name)

    def remove_shape(self):
        name = self.cmb_shapes.currentText()
        if QMessageBox.question(self, "Shape of the token", f"Remove the saved shape “{name}”? Tokens that have it keep it. This cannot be "
                                "undone.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.shapes.remove(name)
        except (OSError, KeyError) as exc:
            QMessageBox.warning(self, "Shape of the token", f"“{name}” could not be removed: {exc}")
        self._show_shapes()

    def _sizes(self, width: float, play: float):
        self.spn_width.setValue(width)
        self.spn_play.setValue(play)

    def undo(self):
        """Back over a saved shape that was opened, the size from before comes back too."""
        past, sizes = self.canvas.past, None
        if past and self._before and self._before[-1][0] is past[-1]:
            self.quarter, self._straight, *sizes = self._before.pop()[1]
        self.canvas.undo()
        if sizes:
            self._sizes(*sizes)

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

    def handles(self) -> Optional[dict]:
        """The points to go on with the next time, in the measure of `outline`."""
        if not self._outline:
            return None
        points, corners = self.canvas.all_around()
        mode = self.canvas.mirror.mode if self.canvas.mirror else None
        if self.quarter % 2 and mode in ("x", "y"):
            mode = "y" if mode == "x" else "x"
        return {"points": [list(p) for p in trace.placed(self._fine, points, self._turn)], "corners": corners, "mirror": mode}

    def symmetry(self):
        """As chosen in the list: the line is put where the outline is most alike on both sides."""
        mode, canvas = SYMMETRY[self.cmb_mirror.currentText()], self.canvas
        if (canvas.mirror.mode if canvas.mirror else None) == mode:
            return
        done = canvas.reflected(self._line_for(mode))
        self.refresh()
        if not done:
            self.lbl.setText("The outline could not be divided there.")

    def _line_for(self, mode) -> Optional[curves.Mirror]:
        canvas = self.canvas
        if not mode:
            return None
        if canvas.drawing or len(canvas.points) < 2:
            if canvas.mirror:                                   # where it was put before
                return replace(canvas.mirror, mode=mode)
            middle = canvas.room().center()
            return curves.Mirror(mode, middle.x(), middle.y())
        return self._best(mode, *(canvas.source or canvas.all_around()))

    def _best(self, mode, points, corners=None) -> curves.Mirror:
        shape = curves.smooth(points, corners)
        crooked = self._straight and not self.canvas.upright
        return curves.best(mode, shape, trace.lean([(x, -y) for x, y in shape]) if crooked else 0.0, crooked)

    def other_side(self):
        if self.canvas.mirror:
            self.canvas.reflected(self.canvas.mirror.other())

    def width_mm(self) -> float:
        return round(self.spn_width.value(), 2)

    def play(self) -> float:
        return round(self.spn_play.value(), 2)

    def refresh(self):
        canvas = self.canvas
        self._outline = None
        if not canvas.drawing and len(canvas.points) >= 2 and (whole := trace.clean(canvas.curve())):
            whole = trace.clean(trace.fewer(whole, FINE))
            up = [(x, -y) for x, y in whole]
            lean = canvas.mirror.angle if canvas.mirror else trace.lean(up) if self._straight and not canvas.upright else 0.0
            self._fine, self._lean, self._turn = whole, lean, lean + 90.0 * self.quarter
            self._outline = trace.outline(whole, self._turn)
        if self._outline:
            wide, tall = trace.across(self._fine, self._turn)
            for spin, value in ((self.spn_width, wide * trace.per_pixel(canvas.measures) if canvas.measures else self.spn_width.value()),
                                (self.spn_height, None)):
                spin.blockSignals(True)
                spin.setValue(self.spn_width.value() * tall / wide if value is None else value)
                spin.blockSignals(False)
        for spin in (self.spn_width, self.spn_height):
            spin.setEnabled(not canvas.measures)
        self.spn_height.setEnabled(self._outline is not None and not canvas.measures)
        self.spn_width.setToolTip("Comes from the lengths measured on the photo" if canvas.measures else self.WIDE)
        canvas.measuring = canvas.measuring and self._outline is not None
        self.btn_measure.setChecked(canvas.measuring)
        self.btn_measure.setEnabled(self._outline is not None)
        self.btn_test.setEnabled(self._outline is not None)
        self.btn_true.setEnabled(self._outline is not None)
        self._name_shape()
        self.cmb_mirror.setCurrentIndex(list(SYMMETRY.values()).index(canvas.mirror.mode if canvas.mirror else None))
        self.btn_side.setEnabled(canvas.mirror is not None and not canvas.drawing and bool(canvas.points))
        self.hole.shape, self.hole.wide, self.hole.play = copy.copy(self._outline), self.spn_width.value(), self.spn_play.value()
        self.hole.update()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self._outline is not None)
        self.btn_undo.setEnabled(bool(canvas.past))
        self.btn_crop.setEnabled(canvas.image is not None)
        self.btn_crop.setChecked(canvas.cropping)
        self.btn_turn.setEnabled(self._outline is not None)
        self.btn_straight.setEnabled(self._outline is not None and not canvas.cropping)
        for s in (self.sld_more, self.sld_smooth):
            s.setEnabled(canvas.image is not None)
        view = " Scroll to zoom in at the mouse, drag with the middle button to move the picture."
        self.lbl.setText("Drag a frame around the token. Esc: keep the whole photo." if canvas.cropping else
                         "Drag between two points and type how far apart they are on the token itself. The width, the height and a side or "
                         "a diagonal are enough. Click a length to change it, right-click to remove it." if canvas.measuring else
                         "Draw one side, from line to line: the other side follows. Double-click to finish anywhere else. "
                         "Drag the red marks to move or turn the line." if canvas.drawing and canvas.mirror else
                         "Click to set points around the token. Click the first point, or double-click, to finish." + view if canvas.drawing else
                         "Drag points to move them. Click on the line for a new point, right-click a point to remove it. "
                         "Double-click a point: corner (square) or curve (round)." + view if canvas.points else "")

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
        rgb = pixels(image)
        found = photo_square.find(rgb)
        if found is None:
            self._find(image, new=True)
            return
        flat, lines = photo_square.flatten(rgb, found)
        self._find(picture(flat), new=True, lines=lines)
        if self._outline:
            askew = f" The phone was held about {found.slant:.0f}° askew: straighter gives a better edge." if found.slant > SLANT else ""
            self.lbl.setText("✅ The printed square was found: the token is seen from straight above and has its real size. The two lines keep the size; "
                             "right-click a length to remove it." + askew)

    def trace_again(self):
        if self.canvas.image is not None:
            self._find(self.canvas.image)

    def straighten(self):
        """Photo and points, as one step. What was moved by hand is still that."""
        canvas = self.canvas
        whole, kinds = canvas.source or canvas.all_around()
        if canvas.drawing or not (points := trace.clean(whole)):
            return
        matrix, points = trace.straighten(points)
        self._move(matrix, points, trace.kinds_of(points, trace.moved(matrix, whole), kinds), True)

    def _move(self, matrix, points, kinds, upright, measures=None):
        """The photo, or the paper, moved by the matrix. `points` are moved already. One step, also with symmetry."""
        canvas = self.canvas
        traced, mode, steps = self._as_found(), canvas.mirror.mode if canvas.mirror else None, len(canvas.past)
        measures = canvas.measures if measures is None else measures
        ends = trace.moved(matrix, [q for m in measures for q in (m[:2], m[2:4])]) if measures else []
        k, dx, dy, image = 1.0, 0.0, 0.0, "same"
        if canvas.image is None:                                # on paper: back to its middle
            shape = QPolygonF([QPointF(*q) for q in points]).boundingRect()
            k = min(1.0, 0.95 * BLANK / max(shape.width(), shape.height()))
            dx, dy = BLANK / 2 - shape.center().x() * k, BLANK / 2 - shape.center().y() * k
        else:
            rgb, (x0, y0) = trace.warp(pixels(canvas.image), matrix, points + ends)
            dx, dy, image = -x0, -y0, picture(rgb)
        to = lambda q: (q[0] * k + dx, q[1] * k + dy)
        canvas.put([to(q) for q in points], image, upright=upright, corners=kinds,
                   measures=[(*to(a), *to(b), m[4]) for a, b, m in zip(ends[::2], ends[1::2], measures)])
        self._again(mode, steps)
        if traced:
            self._found, self._kinds = list(canvas.points), list(canvas.corners)

    # ---- as large as the token itself -------------------------------------------------------------------------------
    def height_typed(self, value: float):
        """The photo is pulled until the height is right. The width stays."""
        wide, tall = trace.across(self._fine, self._turn) if self._outline else (0.0, 0.0)
        if not tall:
            return
        by = value / self.spn_width.value() * wide / tall
        if abs(by - 1) < 1e-4:
            return
        if not 0.5 <= by <= 2.0:
            self.refresh()
            self.lbl.setText("That is far from the photo. Check the outline, the width and the height.")
            return
        matrix = np.diag([by, 1.0, 1.0] if self.quarter % 2 else [1.0, by, 1.0]) @ trace.turned(self._lean)
        whole, kinds = self.canvas.source or self.canvas.all_around()
        self._move(matrix, trace.moved(matrix, whole), kinds, True)

    def length_typed(self, i: int, value: float):
        """A line on the photo is so long on the token: the photo is corrected to agree with all of them."""
        measures = self.canvas.with_length(i, value)
        got = trace.correct(measures)
        if got is None:
            self.canvas.stop_asking()
            self.lbl.setText("That does not go with the other lengths. Check the number, and that the line has the right ends.")
            return
        matrix, off = got
        whole, kinds = self.canvas.source or self.canvas.all_around()
        self._move(matrix, trace.moved(matrix, whole), kinds, self.canvas.upright, measures)
        if off > max(0.3, 0.005 * value):
            self.lbl.setText(f"The lengths do not quite agree: up to {off:.1f} mm off. Click a length to change it, right-click to remove it.")

    def measure(self):
        self.canvas.stop_asking()
        self.canvas.measuring, self.canvas.cropping = not self.canvas.measuring, False
        self.refresh()

    def cell(self) -> dict:
        """The token as it is now, as a tray keeps it."""
        return {**P.new_cell("stack", name=self.name, shape="own", w=self.width_mm()), "play": self.play(),
                "outline": [list(q) for q in self._outline]}

    def test_print(self):
        fit_menu.offer(self.btn_test, self.cell())

    def show_true_size(self):
        """In its real size on the screen. A width that comes from lengths on the photo is not changed there."""
        got = true_size.show(self, self.cell(), fixed=bool(self.canvas.measures))
        if got and abs(got["w"] - self.width_mm()) > 0.004:
            self.spn_width.setValue(got["w"])

    def _as_found(self) -> bool:
        return self.canvas.points == self._found and self.canvas.corners == self._kinds

    def _again(self, mode, steps, line=None):
        """The symmetry that was chosen, for a new whole outline: part of the same step."""
        canvas = self.canvas
        if mode and canvas.points and not canvas.drawing:
            if not (line and canvas.reflected(line)):
                canvas.reflected(self._best(mode, *canvas.all_around()))
        del canvas.past[steps + 1:]

    def _level(self):
        """A photo with the square is seen from straight above already: it is only turned, so that the token stands straight."""
        canvas = self.canvas
        whole, kinds = canvas.all_around()
        x, y = canvas.image.width() / 2, canvas.image.height() / 2
        there, back = np.array([[1, 0, x], [0, 1, y], [0, 0, 1.0]]), np.array([[1, 0, -x], [0, 1, -y], [0, 0, 1.0]])
        matrix = there @ trace.turned(trace.lean([(a, -b) for a, b in canvas.curve()])) @ back
        self._move(matrix, trace.moved(matrix, whole), kinds, SQUARE)

    def _find(self, image, new=False, lines=None):
        """A photo is straightened the first time a token is found in it. After that it is not touched, also when that was undone.
        `lines`: the lengths that the printed square gave it."""
        small = image.scaled(TRACED, TRACED, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        k = image.width() / small.width()
        got, kinds = trace.find(pixels(small), self.sld_more.value() / 100.0, self.sld_smooth.value() / 100.0) or (None, None)
        before, line = None if new else self.canvas.upright, self.canvas.mirror
        same, steps = image is self.canvas.image, len(self.canvas.past)
        if got and before and before != SQUARE:                 # what the square shows is not made straighter than it is
            kinds = trace.kinds_of(flat := trace.even(got), got, kinds)
            got = flat
        first = SQUARE if lines else False if got and before is None else before
        self.canvas.put([(x * k, y * k) for x, y in got or ()], image, drawing=not got, upright=first, corners=kinds, measures=lines,
                        mirror=None if got or not line else replace(line, x=image.width() / 2, y=image.height() / 2, angle=0.0))
        self._again(line.mode if line else None, steps, line if same and before is not None else None)
        self._found, self._kinds = list(self.canvas.points), list(self.canvas.corners)
        if got and lines:
            self._level()
        elif got and before is None:
            self.straighten()
        if not got:
            self.lbl.setText("No token stands out from the surface. Try Find more, or click around the token yourself.")

    def crop(self):
        self.canvas.cropping, self.canvas.measuring = not self.canvas.cropping and self.canvas.image is not None, False
        self.canvas.stop_asking()
        self.canvas.setFocus()
        self.canvas.update()
        self.refresh()

    def after_crop(self):
        """The outline is looked for again in what is left, unless it was drawn or changed by hand. One step to undo."""
        past = self.canvas.past
        if past[-1][1] == self._found and past[-1][4] == self._kinds:
            steps = len(past)
            if self.canvas.upright and self.canvas.upright != SQUARE:       # it may be another token that is left, which the camera saw from another side
                self.canvas.upright = None
            self._find(self.canvas.image)
            del past[steps:]

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.txt_shape.hasFocus():      # not OK for the whole window
            self.btn_save.click()
            return
        if event.key() == Qt.Key.Key_Escape and self.canvas.cropping:       # not out of the window
            self.crop()
            return
        if event.key() == Qt.Key.Key_Escape and self.canvas.measuring:
            self.measure()
            return
        super().keyPressEvent(event)

    def draw(self):
        """By hand, on the photo if there is one."""
        self._straight, self.quarter = True, 0
        self.canvas.put([], drawing=True, mirror=self.canvas.mirror)
