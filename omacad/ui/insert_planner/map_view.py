"""The box from above, one layer at a time: drag trays, pull their edges, turn them. They snap to each other."""
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from omacad.model.game_insert import design, tokens
from omacad.model.game_insert import plan as P
from omacad.ui import theme

EDGE = 7.0                  # pixels from a side that pull it
SNAP = 9.0                  # pixels
SMALLEST = 15.0


class MapView(QWidget):
    edited = Signal()                   # a tray was moved, sized or turned (once, when the mouse is let go)
    selected = Signal(int)              # index in plan["places"], -1 for none

    def __init__(self, parent=None):
        super().__init__(parent)
        self.plan: Optional[dict] = None
        self.placed, self.bad = [], set()
        self.level, self.current = 0, -1
        self._drag = None               # (sides pulled, start in mm, place before)
        self._moved = False
        self.setMinimumSize(260, 200)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Drag a tray to move it, drag its edge to size it. R turns it, the arrow keys move it 1 mm.")

    def show_plan(self, plan, placed, bad):
        self.plan, self.placed, self.bad = plan, placed, set(bad)
        if not any(a.index == self.current for a in placed):
            self.current = -1
        self.level = max(0, min(self.level, self.levels() - 1))
        self.update()

    def levels(self) -> int:
        return 1 + max((a.place["level"] for a in self.placed), default=0)

    def set_level(self, level: int):
        self.level = level
        self.update()

    def set_current(self, index: int):
        self.current = index
        place = self.place()
        if place is not None:
            self.level = place["level"]
        self.update()

    def place(self) -> Optional[dict]:
        if self.plan is None or not 0 <= self.current < len(self.plan["places"]):
            return None
        return self.plan["places"][self.current]

    # ---- mm and pixels ----------------------------------------------------------------------------------------------
    def _scale(self) -> float:
        lx, ly = self.plan["box"][:2]
        return max(0.05, min((self.width() - 24) / max(1, lx), (self.height() - 24) / max(1, ly)))

    def to_px(self, x, y) -> QPointF:
        k, (lx, ly) = self._scale(), self.plan["box"][:2]
        return QPointF(self.width() / 2 + (x - lx / 2) * k, self.height() / 2 - (y - ly / 2) * k)

    def to_mm(self, pos):
        k, (lx, ly) = self._scale(), self.plan["box"][:2]
        return (pos.x() - self.width() / 2) / k + lx / 2, (self.height() / 2 - pos.y()) / k + ly / 2

    def rect(self, a) -> QRectF:
        return QRectF(self.to_px(a.x0, a.y1), self.to_px(a.x1, a.y0))

    def _hit(self, pos):
        """(the tray under the mouse, the sides it would pull) on this layer; the selected one first."""
        here = [a for a in self.placed if a.place["level"] == self.level]
        for a in sorted(here, key=lambda a: a.index != self.current):
            r = self.rect(a)
            if r.adjusted(-3, -3, 3, 3).contains(pos):
                edge = min(EDGE, r.width() / 4, r.height() / 4)
                sides = (("l" if pos.x() < r.left() + edge else "r" if pos.x() > r.right() - edge else "")
                         + ("t" if pos.y() < r.top() + edge else "b" if pos.y() > r.bottom() - edge else ""))
                return a, sides
        return None, ""

    # ---- mouse and keys ---------------------------------------------------------------------------------------------
    def mousePressEvent(self, event):
        if self.plan is None or event.button() != Qt.MouseButton.LeftButton:
            return
        a, sides = self._hit(event.position())
        self.current = a.index if a else -1
        self.selected.emit(self.current)
        if a:
            self._drag, self._moved = (sides, self.to_mm(event.position()), dict(a.place)), False
        self.update()

    def mouseMoveEvent(self, event):
        if self.plan is None:
            return
        if self._drag is None:
            _, sides = self._hit(event.position())
            shape = {"": Qt.CursorShape.ArrowCursor, "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
                     "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
                     "lt": Qt.CursorShape.SizeFDiagCursor, "rb": Qt.CursorShape.SizeFDiagCursor,
                     "rt": Qt.CursorShape.SizeBDiagCursor, "lb": Qt.CursorShape.SizeBDiagCursor}[sides]
            self.setCursor(shape)
            return
        sides, start, before = self._drag
        x, y = self.to_mm(event.position())
        self.drag_to(sides, before, x - start[0], y - start[1], SNAP / self._scale())

    def mouseReleaseEvent(self, _event):
        moved, self._drag = self._moved and self._drag is not None, None
        self._moved = False
        if moved:
            self.edited.emit()

    def drag_to(self, sides, before, dx, dy, near):
        """Moves (no sides) or sizes the selected tray from how it was `before`, with its edges snapping within `near`."""
        place = self.place()
        w, d = P.footprint(before)
        x0, y0, x1, y1 = before["x"], before["y"], before["x"] + w, before["y"] + d
        xs, ys = self._lines()
        if not sides:
            x0 = before["x"] + dx + self._snap(before["x"] + dx, w, xs, near)
            y0 = before["y"] + dy + self._snap(before["y"] + dy, d, ys, near)
            place["x"], place["y"] = round(x0, 2), round(y0, 2)
        else:
            if "l" in sides:
                x0 = min(x1 - SMALLEST, self._line(x0 + dx, xs, near, 0))
            if "r" in sides:
                x1 = max(x0 + SMALLEST, self._line(x1 + dx, xs, near, 1))
            if "b" in sides:
                y0 = min(y1 - SMALLEST, self._line(y0 + dy, ys, near, 0))
            if "t" in sides:
                y1 = max(y0 + SMALLEST, self._line(y1 + dy, ys, near, 1))
            w, d = round(x1 - x0, 2), round(y1 - y0, 2)
            place["x"], place["y"] = round(x0, 2), round(y0, 2)
            place["w"], place["d"] = (d, w) if place["turned"] else (w, d)
        self._changed()

    def _changed(self):
        self._moved = True
        for a in self.placed:
            if a.index == self.current:
                p = a.place
                w, d = P.footprint(p)
                a.x0, a.y0, a.x1, a.y1 = p["x"], p["y"], p["x"] + w, p["y"] + d
        self.update()

    def _lines(self):
        """Where edges want to be: [(position, 0 for a left/lower edge, 1 for a right/upper one)] in x and in y."""
        gap, side, box = self.plan["gap"], self.plan["side"], self.plan["box"]
        out = []
        for axis in (0, 1):
            lines = [(side, 0), (box[axis] - side, 1)]
            for a in self.placed:
                if a.index != self.current:
                    lo, hi = (a.x0, a.x1) if axis == 0 else (a.y0, a.y1)
                    lines += [(lo, 0), (hi, 1)]
                    if a.place["level"] == self.level:
                        lines += [(hi + gap, 0), (lo - gap, 1)]
            out.append(lines)
        return out

    @staticmethod
    def _line(v, lines, near, kind) -> float:
        best = min((q for q, k in lines if k == kind), key=lambda q: abs(q - v), default=v)
        return best if abs(best - v) <= near else v

    def _snap(self, lo, size, lines, near) -> float:
        moves = [q - (lo if k == 0 else lo + size) for q, k in lines]
        best = min(moves, key=abs, default=0.0)
        return best if abs(best) <= near else 0.0

    def turn(self):
        place = self.place()
        if place is None:
            return
        w, d = P.footprint(place)
        place["turned"] = not place["turned"]
        place["x"], place["y"] = round(place["x"] + (w - d) / 2, 2), round(place["y"] + (d - w) / 2, 2)
        for axis, size in (("x", d), ("y", w)):             # still inside the box
            room = self.plan["box"][0 if axis == "x" else 1] - self.plan["side"] - size
            place[axis] = round(max(self.plan["side"], min(room, place[axis])), 2)
        self.edited.emit()

    def keyPressEvent(self, event):
        steps = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, 1), Qt.Key.Key_Down: (0, -1)}
        place = self.place()
        if place is not None and event.key() in steps:
            dx, dy = steps[event.key()]
            place["x"], place["y"] = round(place["x"] + dx, 2), round(place["y"] + dy, 2)
            self.edited.emit()
        elif place is not None and event.key() == Qt.Key.Key_R:
            self.turn()
        else:
            super().keyPressEvent(event)

    # ---- drawing ----------------------------------------------------------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.palette()
        fg = QColor(*(int(v) for v in pal.foreground))
        if self.plan is None:
            return
        lx, ly = self.plan["box"][:2]
        p.setPen(QPen(QColor(196, 150, 98), 4))
        p.setBrush(QColor(196, 150, 98, 28))
        p.drawRect(QRectF(self.to_px(0, ly), self.to_px(lx, 0)))
        for a in self.placed:                                   # the layer below shows through
            if a.place["level"] == self.level - 1:
                p.setPen(QPen(QColor(fg.red(), fg.green(), fg.blue(), 70), 1, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(self.rect(a), 4, 4)
        here = [a for a in self.placed if a.place["level"] == self.level]
        for a in sorted(here, key=lambda a: a.index == self.current):
            self._paint_tray(p, a, fg)
        p.end()

    def _paint_tray(self, p, a, fg):
        r = self.rect(a)
        color = QColor.fromRgbF(*a.tray["color"][:3])
        bad, current = a.index in self.bad, a.index == self.current
        fill = QColor(214, 70, 60) if bad else color
        fill.setAlpha(90 if a.tray["spacer"] else 205)
        p.setBrush(fill)
        p.setPen(QPen(fg if current else color.darker(150), 2.6 if current else 1.2))
        p.drawRoundedRect(r, 4, 4)
        if not a.tray["spacer"]:
            p.setPen(QPen(color.darker(170), 1))
            w, d = a.place["w"], a.place["d"]
            rooms = design.rooms(self.plan, a.tray, w, d, a.place["h"])
            at = lambda x, y: self.to_px(a.x0 + d - y, a.y0 + x) if a.place["turned"] else self.to_px(a.x0 + x, a.y0 + y)
            for wall in rooms.walls if rooms else ():
                p.drawPolygon(QPolygonF([at(wall.x0, wall.y0), at(wall.x1, wall.y0), at(wall.x1, wall.y1), at(wall.x0, wall.y1)]))
            p.setBrush(fill.lighter(125))
            for pile in tokens.outlines(self.plan, a.tray, rooms.wells) if rooms else ():
                p.drawPolygon(QPolygonF([at(x, y) for x, y in pile]))
        lum = 0.3 * fill.redF() + 0.59 * fill.greenF() + 0.11 * fill.blueF()
        p.setPen(fg if a.tray["spacer"] else QColor("black") if lum > 0.42 else QColor("white"))
        w, d = P.footprint(a.place)
        text = f"{a.label}\n{w:.0f} × {d:.0f} × {a.place['h']:.0f}"
        p.save()
        if r.height() > r.width() * 1.4:                        # along a narrow tray
            p.translate(r.center())
            p.rotate(-90)
            r = QRectF(-r.height() / 2, -r.width() / 2, r.height(), r.width())
        p.drawText(r.adjusted(3, 2, -3, -2), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, text)
        p.restore()
