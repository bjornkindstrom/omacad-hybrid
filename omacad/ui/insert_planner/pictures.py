"""Drawn help pictures for the measuring guide: what to hold the ruler against. The size being typed is lit up."""
import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from omacad.model.game_insert import meeples
from omacad.model.game_insert import plan as P
from omacad.ui import theme
from omacad.ui.insert_planner import token_pictures

W, H = 380.0, 210.0         # the pictures are drawn in this size and scaled


def _c(rgb, a=255) -> QColor:
    return QColor(*(int(max(0, min(255, v))) for v in rgb[:3]), a)


def shade(color: QColor, k: float) -> QColor:
    return QColor(*(int(max(0, min(255, v * k))) for v in (color.red(), color.green(), color.blue())), color.alpha())


class Pen:
    """A painter with the guide's shapes: slanted boxes, measuring arrows and labels."""

    def __init__(self, p: QPainter, active: str, values: dict):
        pal = theme.palette()
        self.p, self.active, self.values = p, active, values
        self.fg, self.muted, self.bg = _c(pal.foreground), _c(pal.muted), _c(pal.background)
        self.hot = _c(pal.highlight)
        self.wood, self.blue, self.green = QColor(196, 150, 98), QColor(96, 160, 222), QColor(110, 185, 125)
        self.red, self.card = QColor(214, 112, 112), QColor(236, 230, 214)

    def iso(self, x, y, z, at=(190, 120), k=1.0) -> QPointF:
        return QPointF(at[0] + (x - y) * 0.87 * k, at[1] + (x + y) * 0.42 * k - z * k)

    def poly(self, points, fill, line=None, width=1.2):
        self.p.setPen(QPen(line or shade(fill, 0.6), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        self.p.setBrush(fill)
        self.p.drawPolygon(QPolygonF(points))

    def block(self, x, y, z, w, d, h, color, **at):
        """A box seen from above: x runs down to the right, y down to the left."""
        q = lambda a, b, c: self.iso(a, b, c, **at)
        self.poly([q(x, y + d, z), q(x + w, y + d, z), q(x + w, y + d, z + h), q(x, y + d, z + h)], shade(color, 0.86))
        self.poly([q(x + w, y, z), q(x + w, y + d, z), q(x + w, y + d, z + h), q(x + w, y, z + h)], shade(color, 0.72))
        self.poly([q(x, y, z + h), q(x + w, y, z + h), q(x + w, y + d, z + h), q(x, y + d, z + h)], color)

    def meeple(self, x, y, z, w, d, h, color, **at):
        """One that stands in the room of `block`, with its face to the lower left."""
        ring = [(x + (u + 0.5) * w, z + (v + 0.5) * h) for u, v in meeples.outline()]
        q = lambda p, b: self.iso(p[0], b, p[1], **at)
        edges = [(a, b) for a, b in zip(ring, ring[1:] + ring[:1])]
        for a, b in sorted(edges, key=lambda e: e[0][0] + e[0][1] + e[1][0] + e[1][1]):      # the far ones first
            right, up = b[1] - a[1], a[0] - b[0]                                        # which way this side faces
            if 0.42 * right + 0.9 * up > 0:
                side = shade(color, 0.66 + 0.4 * max(0.0, up) / math.hypot(right, up))
                self.poly([q(a, y), q(b, y), q(b, y + d), q(a, y + d)], side, side)
        self.poly([q(a, y + d) for a in ring], color)

    def players(self) -> list:
        """One colour for each player."""
        rgb = self.values.get("colors") or list(P.PLAYER_COLORS.values())[:int(self.values.get("players") or 4)]
        return [QColor.fromRgbF(*c) for c in rgb]

    def open_box(self, w, d, h, color, **at):
        """The bottom half of a box: far walls and floor whole, near walls see-through."""
        q = lambda a, b, c: self.iso(a, b, c, **at)
        self.poly([q(0, 0, 0), q(w, 0, 0), q(w, d, 0), q(0, d, 0)], shade(color, 0.95))
        self.poly([q(0, 0, 0), q(w, 0, 0), q(w, 0, h), q(0, 0, h)], shade(color, 0.75))
        self.poly([q(0, 0, 0), q(0, d, 0), q(0, d, h), q(0, 0, h)], shade(color, 0.65))

    def near_walls(self, w, d, h, color, **at):
        q = lambda a, b, c: self.iso(a, b, c, **at)
        glass = QColor(color.red(), color.green(), color.blue(), 60)
        self.poly([q(0, d, 0), q(w, d, 0), q(w, d, h), q(0, d, h)], glass, shade(color, 0.6))
        self.poly([q(w, 0, 0), q(w, d, 0), q(w, d, h), q(w, 0, h)], glass, shade(color, 0.6))

    def size(self, a: QPointF, b: QPointF, key: str, label: str, side=(0, 0)):
        """A measuring arrow from a to b with its value; `side` moves the label away from the line."""
        hot = key == self.active
        color = self.hot if hot else self.fg
        self.p.setPen(QPen(color, 3.0 if hot else 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        self.p.drawLine(a, b)
        angle = math.atan2(b.y() - a.y(), b.x() - a.x())
        short = math.hypot(b.x() - a.x(), b.y() - a.y()) < 20
        for tip, way in ((a, 1), (b, -1)):
            if short:                                   # too small for its arrows: they point in from outside
                self.p.drawLine(tip, tip - QPointF(way * 16 * math.cos(angle), way * 16 * math.sin(angle)))
                way = -way
            for turn in (0.45, -0.45):
                self.p.drawLine(tip, tip + QPointF(way * 9 * math.cos(angle + turn), way * 9 * math.sin(angle + turn)))
        value = self.values.get(key)
        self.tag((a + b) / 2 + QPointF(*side), label + (f"  {value:g}" if value else ""), color, hot)

    def tag(self, at: QPointF, text: str, color=None, hot=False):
        color = color or self.fg
        font = QFont(self.p.font())
        font.setPixelSize(max(13, math.ceil(12 / max(0.5, self.p.worldTransform().m11()))))      # as large when the picture is small
        font.setBold(hot)
        self.p.setFont(font)
        box = QRectF(self.p.fontMetrics().boundingRect(text)).adjusted(-6, -3, 6, 3)
        box.moveCenter(at)
        box.moveLeft(max(2.0, min(W - 2 - box.width(), box.left())))
        box.moveTop(max(2.0, min(H - 2 - box.height(), box.top())))
        self.p.setPen(QPen(color, 1.4 if hot else 0.8))
        self.p.setBrush(self.bg)
        self.p.drawRoundedRect(box, 5, 5)
        self.p.setPen(color)
        self.p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def ruler(self, a: QPointF, b: QPointF, thick=13.0):
        """A ruler with its edge from a to b."""
        self.p.save()
        self.p.translate(a)
        self.p.rotate(math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x())))
        length = math.hypot(b.x() - a.x(), b.y() - a.y())
        self.p.setPen(QPen(QColor(120, 96, 30), 1))
        self.p.setBrush(QColor(242, 205, 92))
        self.p.drawRect(QRectF(0, 0, length, thick))
        for i in range(1, int(length / 5)):
            self.p.drawLine(QPointF(i * 5, 0), QPointF(i * 5, 7 if i % 5 == 0 else 4))
        self.p.restore()

    def jug(self, x, y, w, h, fill):
        """A measuring jug standing on y with `fill` (0-1) of tokens in it."""
        p = self.p
        glass = QPolygonF([QPointF(x, y - h), QPointF(x + w, y - h), QPointF(x + w * 0.9, y), QPointF(x + w * 0.1, y)])
        p.setPen(QPen(self.fg, 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(x + w * 0.8, y - h * 0.8, w * 0.42, h * 0.5), -100 * 16, 200 * 16)
        p.setBrush(QColor(170, 205, 235, 60))
        p.drawPolygon(glass)
        clip = QPainterPath()
        clip.addPolygon(glass)
        p.save()
        p.setClipPath(clip)
        for i in range(90):
            row = i // 9
            ty = y - 6 - row * 8.5
            if ty < y - h * fill:
                break
            p.setPen(QPen(QColor(60, 60, 60), 0.8))
            p.setBrush((self.red, self.green, self.blue)[(i * 7 + row) % 3])
            p.drawEllipse(QPointF(x + 4 + (i % 9) * w / 8.3 + (row % 2) * 4, ty), 7, 4.5)
        p.restore()
        p.setPen(QPen(self.fg, 1.2))
        for i in range(1, 5):
            p.drawLine(QPointF(x + w * 0.1, y - h * i / 5), QPointF(x + w * (0.34 if i % 2 == 0 else 0.25), y - h * i / 5))


# ---- the pictures ---------------------------------------------------------------------------------------------------
def draw_box(d: Pen):
    at = dict(at=(190, 62))
    d.open_box(150, 130, 52, d.wood, **at)
    d.near_walls(150, 130, 52, d.wood, **at)
    q = lambda *a: d.iso(*a, **at)
    d.size(q(6, 95, 0), q(144, 95, 0), "length", "Length", (0, 0))
    d.size(q(40, 5, 0), q(40, 126, 0), "width", "Width", (-4, -6))
    d.size(q(150, 0, 1), q(150, 0, 51), "height", "Height", (36, 0))


def draw_boards(d: Pen):
    at = dict(at=(170, 78))
    for i, c in enumerate((d.green, d.wood, d.blue, d.card)):
        d.block(0, 0, i * 11, 130, 110, 9, c, **at)
    q = lambda *a: d.iso(*a, **at)
    d.ruler(q(130, 110, -2) + QPointF(8, 0), q(130, 110, 62) + QPointF(8, 0))
    d.size(q(130, 0, 0) + QPointF(14, 0), q(130, 0, 42) + QPointF(14, 0), "top", "All together", (52, 0))
    d.tag(QPointF(66, 26), "Rules, boards, mats")


def draw_board_piles(d: Pen):
    """Piles of different sizes beside each other; the chosen one's three sizes."""
    at = dict(at=(150, 66))
    for i, c in enumerate((d.wood, d.blue)):
        d.block(92, 0, i * 9, 58, 62, 8, c, **at)
    for i, c in enumerate((d.green, d.wood, d.card)):
        d.block(0, 0, i * 11, 84, 110, 10, c, **at)
    q = lambda *a: d.iso(*a, **at)
    d.size(q(0, 110, 0) + QPointF(-3, 10), q(84, 110, 0) + QPointF(-3, 10), "w", "Length", (-44, 14))
    d.size(q(84, 0, 33) + QPointF(4, -4), q(84, 110, 33) + QPointF(4, -4), "d", "Width", (46, 14))
    d.size(q(0, 110, 0) + QPointF(-12, 0), q(0, 110, 33) + QPointF(-12, 0), "h", "Height", (-40, 0))
    d.tag(QPointF(66, 20), "One pile at a time")


def draw_players(d: Pen):
    colors = d.players()
    n = len(colors)
    across = 3 if n <= 6 else 4
    k = 1.0 if n <= 6 else 0.78 if n <= 8 else 0.62
    for i, c in enumerate(colors):
        at = dict(at=((78 if n <= 6 else 58) + (i % across) * (118 if n <= 6 else 91), 34 + (i // across) * (92 if n <= 8 else 64)), k=k)
        d.open_box(74, 48, 16, c, **at)
        d.block(5, 6, 0, 34, 36, 9, d.card, **at)
        for j in (0, 1):
            d.meeple(44 + j * 12, 14 + j * 16, 0, 16, 7, 20, c, **at)
        d.near_walls(74, 48, 16, c, **at)


def draw_card(d: Pen):
    p = d.p
    if d.active == "pile50":
        at = dict(at=(170, 72))
        for i in range(10):
            d.block(0, 0, i * 6, 78, 108, 5, d.card, **at)
        q = lambda *a: d.iso(*a, **at)
        d.size(q(78, 0, 0) + QPointF(14, 0), q(78, 0, 60) + QPointF(14, 0), "pile50", "50 cards", (52, 0))
        d.tag(QPointF(70, 24), "In their sleeves,")
        d.tag(QPointF(70, 48), "pressed lightly")
        return
    p.setPen(QPen(QColor(150, 190, 225), 1.4))
    p.setBrush(QColor(170, 205, 235, 70))
    p.drawRoundedRect(QRectF(136, 14, 112, 162), 4, 4)
    p.setPen(QPen(shade(d.card, 0.6), 1.2))
    p.setBrush(d.card)
    p.drawRoundedRect(QRectF(142, 24, 100, 148), 8, 8)
    p.setBrush(d.green)
    p.drawRoundedRect(QRectF(151, 34, 82, 62), 4, 4)
    for y in (110, 122, 134):
        p.drawLine(QPointF(155, y), QPointF(229 - (y - 110) * 2, y))
    d.size(QPointF(142, 188), QPointF(242, 188), "w", "Width")
    d.size(QPointF(268, 24), QPointF(268, 172), "h", "Height", (38, 0))
    d.tag(QPointF(62, 40), "The card itself,")
    d.tag(QPointF(62, 64), "without sleeve")


def draw_edge(d: Pen):
    """The tray cut through, with the edge between floor and wall where it is made."""
    shape, slides, side = d.values.get("bottom") or "round", d.values.get("slides"), d.values.get("reach", "auto")
    x0, x1, top, floor, wall = 60.0, 320.0, 66.0, 160.0, 7.0
    ends = side in ("auto", "left", "right") if slides else side in ("left", "right")       # cut along the lid's way, or across it
    at_left = side in ("left", "front") or side == "auto" and not slides
    low = top + 16 if slides and ends else top              # the end where the lid slides out
    size = 0.0 if shape == "plain" else max(14.0, min(74.0, d.values.get("slope", 9.0) * 2.6))
    d.poly([QPointF(x0, top), QPointF(x0 + wall, top), QPointF(x0 + wall, floor), QPointF(x1 - wall, floor), QPointF(x1 - wall, low),
            QPointF(x1, low), QPointF(x1, floor + wall), QPointF(x0, floor + wall)], d.blue)
    if size:
        for left in (True, False) if d.values.get("around") else (at_left,):
            corner, way = (x0 + wall, 1) if left else (x1 - wall, -1)
            path = QPainterPath(QPointF(corner, floor))
            path.lineTo(corner, floor - size)
            if shape == "round":
                path.quadTo(corner + way * size * 0.18, floor - size * 0.18, corner + way * size, floor)
            else:
                path.lineTo(corner + way * size, floor)
            path.closeSubpath()
            d.p.setPen(QPen(d.hot, 1.6))
            d.p.setBrush(shade(d.blue, 1.15))
            d.p.drawPath(path)
    if slides and ends:
        d.poly([QPointF(x0 + 70, top + 5), QPointF(x1 + 40, top + 5), QPointF(x1 + 40, top + 11), QPointF(x0 + 70, top + 11)], d.wood)
        d.tag(QPointF(x1 - 70, top - 22), "The lid slides out here \u2192")
    elif slides:                                            # the rails, seen from the end
        for x, way in ((x0 + wall, 1), (x1 - wall, -1)):
            d.poly([QPointF(x, top), QPointF(x + way * 12, top), QPointF(x, top + 11)], d.wood)
        d.tag(QPointF(190, top - 22), "The rails of the lid")
    text = {"round": "Rounded", "chamfer": "Chamfer", "plain": "Straight"}[shape]
    d.tag(QPointF(190, 112), text + (", on all sides" if size and d.values.get("around") else ""), d.hot, True)
    d.tag(QPointF(190, 193), "Cut through the tray")


def draw_loose(d: Pen):
    if d.active in ("heap0", "heap1", "heap2"):
        at = dict(at=(190, 58))
        q = lambda *a: d.iso(*a, **at)
        d.open_box(120, 104, 44, d.wood, **at)
        path = QPainterPath(q(0, 104, 4))
        path.quadTo(q(20, 40, 50), q(60, 52, 38))
        path.quadTo(q(100, 40, 44), q(120, 0, 4))
        path.lineTo(q(120, 104, 0))
        path.closeSubpath()
        d.p.setPen(QPen(shade(d.red, 0.6), 1.2))
        d.p.setBrush(d.red)
        d.p.drawPath(path)
        d.near_walls(120, 104, 44, d.wood, **at)
        d.size(q(0, 114, 0), q(120, 114, 0), "heap0", "Length", (-22, 12))
        d.size(q(130, 104, 0), q(130, 0, 0), "heap1", "Width", (24, 12))
        d.size(q(120, 0, 0) + QPointF(14, 0), q(120, 0, 34) + QPointF(14, 0), "heap2", "Depth", (40, 0))
        d.tag(QPointF(72, 20), "In any square box")
        return
    if d.active == "slope":
        return draw_edge(d)
    d.jug(130, 188, 104, 160, 0.62)
    d.size(QPointF(118, 188), QPointF(118, 89), "dl", "Read here", (-52, 0))
    d.tag(QPointF(310, 40), "Pour them in,")
    d.tag(QPointF(310, 64), "shake level,")
    d.tag(QPointF(310, 88), "do not press")


def draw_pieces(d: Pen):
    w, h, l = (float(d.values.get(k) or 0) or usual for k, usual in (("w", 16), ("h", 10), ("l", 16)))
    least = 0.14 * max(w, h, l)                             # still to be seen, however thin
    w, h, l = (max(v, least) for v in (w, h, l))
    k = min(150 / (1.9 * w + h) / 0.87, 150 / ((w + h) * 0.42 + l))
    w, h, l = w * k, h * k, l * k
    at = dict(at=(212 - (w - h) * 0.43, 178 - (w + h) * 0.42))
    q = lambda *a: d.iso(*a, **at)
    colors = d.players()
    d.meeple(-w * 0.95, -h * 0.1, 0, w, h, l, colors[1 % len(colors)], **at)
    d.meeple(0, 0, 0, w, h, l, colors[0], **at)
    for i, c in enumerate(colors if len(colors) > 1 else ()):       # one small one for each player
        d.meeple(0, 0, 0, 11, 5, 14, c, at=(372 - (len(colors) - i) * min(18, 148 / len(colors)), 24))
    d.size(q(0, h + 8, 0), q(w, h + 8, 0), "w", "Width", (-30, 12))
    d.size(q(w + 8, h, 0), q(w + 8, 0, 0), "h", "Depth", (36, 10))
    d.size(q(w, 0, 0) + QPointF(18, -4), q(w, 0, l) + QPointF(18, -4), "l", "Height", (46, 0))
    d.tag(QPointF(68, 20), "The largest one,")
    d.tag(QPointF(68, 44), "at its widest")


# ---- tools ----------------------------------------------------------------------------------------------------------
def tool_ruler(d: Pen):
    d.ruler(QPointF(18, 78), QPointF(108, 40), 20)


def tool_tape(d: Pen):
    d.p.setPen(QPen(shade(d.red, 0.6), 1.4))
    d.p.setBrush(d.red)
    d.p.drawRoundedRect(QRectF(16, 24, 56, 56), 14, 14)
    d.p.setBrush(shade(d.red, 1.25))
    d.p.drawEllipse(QPointF(44, 52), 14, 14)
    d.ruler(QPointF(72, 66), QPointF(116, 66), 13)


def tool_caliper(d: Pen):
    steel = QColor(176, 184, 194)
    d.p.setPen(QPen(shade(steel, 0.55), 1.3))
    d.p.setBrush(steel)
    d.p.drawRect(QRectF(12, 36, 104, 13))
    d.p.drawPolygon(QPolygonF([QPointF(12, 36), QPointF(24, 36), QPointF(24, 88), QPointF(12, 72)]))
    d.p.drawPolygon(QPolygonF([QPointF(48, 32), QPointF(82, 32), QPointF(82, 53), QPointF(60, 53), QPointF(60, 72), QPointF(48, 88)]))
    d.block(0, 0, 0, 14, 14, 8, d.green, at=(36, 74), k=0.8)


def tool_jug(d: Pen):
    d.jug(28, 92, 58, 76, 0.55)


def tool_box(d: Pen):
    at = dict(at=(64, 26), k=0.62)
    d.open_box(80, 66, 40, d.wood, **at)
    d.near_walls(80, 66, 40, d.wood, **at)


def tool_book(d: Pen):
    at = dict(at=(62, 38), k=0.7)
    d.block(0, 0, 0, 50, 66, 14, d.card, **at)
    d.block(-6, -6, 15, 64, 80, 16, d.blue, **at)


PICTURES = {"box": draw_box, "boards": draw_boards, "board_piles": draw_board_piles, "players": draw_players, "cards": draw_card, **token_pictures.PICTURES,
            "loose": draw_loose, "pieces": draw_pieces}
TOOLS = {"tape": tool_tape, "ruler": tool_ruler, "caliper": tool_caliper, "jug": tool_jug, "box": tool_box, "book": tool_book}


class Picture(QWidget):
    """One help picture. `active` is the size to light up, `values` the sizes typed so far."""

    def __init__(self, name: str = "box", tool: bool = False, parent=None):
        super().__init__(parent)
        self.name, self.tool, self.active, self.values = name, tool, "", {}
        self.setMinimumSize(QSize(96, 76) if tool else QSize(330, 182))
        if tool:
            self.setFixedSize(96, 76)

    def show_picture(self, name: str, active: str = "", values=None):
        self.name, self.active, self.values = name, active, dict(values or {})
        self.setAccessibleDescription(f"{name}: {active}")
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = (128.0, 101.0) if self.tool else (W, H)
        k = min(self.width() / w, self.height() / h)
        p.translate((self.width() - w * k) / 2, (self.height() - h * k) / 2)
        p.scale(k, k)
        (TOOLS if self.tool else PICTURES)[self.name](Pen(p, self.active, self.values))
        p.end()
