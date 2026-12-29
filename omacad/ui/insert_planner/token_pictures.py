"""How to measure tokens of each shape: a caliper across the right place, and a pile for the height. Also the shapes' icons."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

from omacad.model.game_insert import tokens
from omacad.ui import theme

STEEL = QColor(176, 184, 194)
SIZES = {"round": (84, 84), "hex": (84, 97), "square": (80, 80), "rect": (92, 62), "own": (80, 96)}      # in the picture, across and up


def face(shape: str, w: float, d: float, at: QPointF) -> QPolygonF:
    return QPolygonF([at + QPointF(x, -y) for x, y in tokens.outline(shape, w, d)])


def icon(shape: str, size: int = 30) -> QIcon:
    pix = QPixmap(size * 2, size * 2)
    pix.setDevicePixelRatio(2.0)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(*(int(v) for v in theme.palette().foreground)), 1.6))
    p.setBrush(QColor(110, 185, 125))
    w, d = SIZES[shape]
    k = (size - 5) / max(w, d)
    p.drawPolygon(face(shape, w * k, d * k, QPointF(size / 2, size / 2)))
    p.end()
    return QIcon(pix)


def _token(d, shape, w, h, at):
    """The token from above, with its thickness showing below and a printed edge."""
    p, green = d.p, d.green
    edge = QColor(*(int(v * 0.6) for v in (green.red(), green.green(), green.blue())))
    p.setPen(QPen(edge, 1.3))
    p.setBrush(edge)
    p.drawPolygon(face(shape, w, h, at + QPointF(0, 4)))
    p.setBrush(green)
    p.drawPolygon(face(shape, w, h, at))
    p.setPen(QPen(QColor(255, 255, 255, 150), 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolygon(face(shape, w - 14, h - 14, at))


def _caliper(d, x0, x1, top, y):
    """A caliper from below with its jaws at x0 and x1, up to `top`; y is its bar."""
    p = d.p
    p.setPen(QPen(QColor(96, 102, 110), 1.2))
    p.setBrush(STEEL)
    p.drawPolygon(QPolygonF([QPointF(x0, top), QPointF(x0, y + 14), QPointF(x0 - 13, y + 14), QPointF(x0 - 13, top + 16)]))
    p.drawRect(QRectF(x0 - 13, y, x1 - x0 + 62, 14))
    for i in range(1, int((x1 - x0 + 44) / 5)):
        p.drawLine(QPointF(x0 + i * 5, y), QPointF(x0 + i * 5, y + (7 if i % 5 == 0 else 4)))
    p.drawPolygon(QPolygonF([QPointF(x1, top), QPointF(x1, y + 19), QPointF(x1 + 34, y + 19), QPointF(x1 + 34, y - 4),
                             QPointF(x1 + 13, y - 4), QPointF(x1 + 13, top + 16)]))


def _pile(d, shape, w, h, at, many, thick):
    """Tokens on top of each other, seen from slightly above."""
    p = d.p
    flat = lambda up: QPolygonF([QPointF(at.x() + x, at.y() - y * 0.42 - up) for x, y in tokens.outline(shape, w, h)])
    for i in range(many):
        low, high = flat(i * thick), flat((i + 1) * thick - 1.2)
        left, right = min(q.x() for q in low), max(q.x() for q in low)
        side = QPolygonF([q for q in low]).united(high)
        middle = at.y() - (i + 0.5) * thick
        side = side.united(QPolygonF([QPointF(left, middle + thick / 2), QPointF(right, middle + thick / 2),
                                      QPointF(right, middle - thick / 2 + 1.2), QPointF(left, middle - thick / 2 + 1.2)]))
        p.setPen(QPen(QColor(60, 108, 70), 1))
        p.setBrush(QColor(92, 158, 106) if i % 2 else QColor(80, 142, 94))
        p.drawPolygon(side)
        p.setBrush(d.green)
        p.drawPolygon(high)


def draw(shape: str):
    label, tip = {"round": ("Diameter", "Across the middle"), "hex": ("Flat to flat", "Not from point to point"),
                  "square": ("Side", "One side is enough"), "rect": ("Width", "One side, then the other"),
                  "own": ("Width", "Left to right, as drawn")}[shape]

    def picture(d):
        w, h = SIZES[shape]
        at = QPointF(108, 84)
        x0, x1 = at.x() - w / 2, at.x() + w / 2
        _caliper(d, x0, x1, at.y() - 6, 146)
        _token(d, shape, w, h, at)
        if shape == "hex":                                      # the wrong way, crossed out
            d.p.setPen(QPen(QColor(205, 70, 60), 1.6, Qt.PenStyle.DashLine))
            d.p.drawLine(at + QPointF(0, -h / 2 + 3), at + QPointF(0, h / 2 - 3))
        d.size(QPointF(x0, at.y()), QPointF(x1, at.y()), "w", label, (0, -16) if shape != "round" else (0, -17))
        if shape == "rect":
            d.size(QPointF(x0 - 24, at.y() + h / 2), QPointF(x0 - 24, at.y() - h / 2), "h", "Length", (0, -h / 2 - 12))
        d.tag(QPointF(100, 190), tip)
        base, many, thick = QPointF(278, 146), 10, 9.0
        k = 62 / max(w, h)
        _pile(d, shape, w * k, h * k, base, many, thick)
        edge = base.x() + w * k / 2 + 10
        d.ruler(QPointF(edge, base.y() + 2), QPointF(edge, base.y() - many * thick - 12))
        low, left = base.y() - (many - 1) * thick, base.x() - w * k / 2 - 9
        d.size(QPointF(left, low), QPointF(left, low - thick + 1), "t", "Height of one", (-8, -36))
        d.tag(QPointF(290, 190), "Measure 10, divide by 10")
    return picture


PICTURES = {f"stack_{shape}": draw(shape) for shape in tokens.SHAPES}
