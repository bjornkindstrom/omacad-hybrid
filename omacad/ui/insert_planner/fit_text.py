"""Text drawn on a tray: turned, made smaller or shortened until it fits, on a backing that hides the lines under it."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontInfo, QFontMetricsF

SMALLEST = 9                # pixels; smaller than this nobody can read


def _wrapped(name: str) -> list:
    """The name in two lines, split where they get about as long."""
    words = name.split()
    if len(words) < 2:
        return [name]
    at = min(range(1, len(words)), key=lambda i: max(len(" ".join(words[:i])), len(" ".join(words[i:]))))
    return [" ".join(words[:at]), " ".join(words[at:])]


def layout(font: QFont, size, name: str, more: str = "") -> tuple:
    """(lines, font, turned a quarter) for a name, and more about it where there is room. No lines: too small for any."""
    large = max(SMALLEST, QFontInfo(font).pixelSize())
    fonts = []
    for px in range(large, SMALLEST - 1, -1):
        f = QFont(font)
        f.setPixelSize(px)
        fonts.append((f, QFontMetricsF(f)))
    room = lambda turned: (size[turned] - 8, size[not turned] - 4)
    whole = [[name, more], [*_wrapped(name), more]] if more else []
    for ways in (whole, [[name], _wrapped(name)]):
        for turned in (False, True):
            for f, fm in fonts:
                for lines in ways:
                    if max(fm.horizontalAdvance(t) for t in lines) <= room(turned)[0] and fm.height() * len(lines) <= room(turned)[1]:
                        return lines, f, turned
    f, fm = fonts[-1]
    turned = size[1] > size[0]
    wide, high = room(turned)
    short = fm.elidedText(name, Qt.TextElideMode.ElideRight, wide)
    return ([short] if fm.height() <= high + 2 and len(short) > 1 else []), f, turned


def draw(p, r: QRectF, name: str, more: str = "", ink=QColor("black"), back=None):
    lines, font, turned = layout(p.font(), (r.width(), r.height()), name, more)
    if not lines:
        return
    fm = QFontMetricsF(font)
    w, h = max(fm.horizontalAdvance(t) for t in lines), fm.height()
    p.save()
    p.translate(r.center())
    if turned:
        p.rotate(-90)
    p.setFont(font)
    box = QRectF(-w / 2 - 3, -h * len(lines) / 2, w + 6, h * len(lines))
    if back is not None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(box, 3, 3)
    p.setPen(ink)
    for i, t in enumerate(lines):
        p.drawText(QPointF(-fm.horizontalAdvance(t) / 2, box.top() + i * h + fm.ascent()), t)
    p.restore()
