"""All trays side by side from above, to the same scale. Compartments are dragged to a side of another one, inner walls are
pulled as far as the contents allow, and a tray's right or back side makes it larger."""
from typing import NamedTuple, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from omacad.model.game_insert import design, marks, meeples, solids, tokens
from omacad.model.game_insert import plan as P
from omacad.ui import theme

TITLE = 20.0                # pixels above each tray
SPACE = 16.0
NEAR = 6.0                  # pixels from a wall that pull it
LARGEST = 600.0             # mm, a side pulled this far
NEW = (70.0, 50.0)          # mm of the place where a new tray is dropped


class Sheet(NamedTuple):
    """One tray on the board."""
    tray: dict
    size: tuple             # w, d, h in mm
    rooms: Optional[design.Rooms]
    rect: QRectF


class DesignBoard(QWidget):
    edited = Signal()
    selected = Signal(str, str)         # tray id and compartment, both "" for none
    told = Signal(str)                  # what just happened, or why something stopped

    def __init__(self, parent=None):
        super().__init__(parent)
        self.plan: Optional[dict] = None
        self.sheets, self.scale = [], 1.0
        self.new_rect = QRectF()
        self.tray_id, self.cell_key = "", ""
        self._drag = None               # ("wall", sheet, wall) / ("size", sheet, sides) / ("cell", tray id, key, start)
        self._drop = None               # (tray id or None, target key, side, QRectF)
        self._pos = QPointF()
        self._moved = False
        self.setMinimumSize(260, 200)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Drag a compartment to a side of another one, or to its middle to change places. Drag inner walls, and "
                        "a tray's right or upper side to make it larger.")

    # ---- what is shown ----------------------------------------------------------------------------------------------
    def show_plan(self, plan):
        self.plan = plan
        self._lay_out()
        if self.tray() is None:
            self.tray_id, self.cell_key = "", ""
        elif self.cell_key and design.index_of(self.tray(), self.cell_key) < 0:
            self.cell_key = ""
        self.update()

    def tray(self) -> Optional[dict]:
        return design.tray_of(self.plan, self.tray_id) if self.plan and self.tray_id else None

    def select(self, tray_id: str, key: str = ""):
        self.tray_id, self.cell_key = tray_id, key
        self.update()

    def _sizes(self) -> list:
        out = []
        for t in self.plan["trays"]:
            if t["spacer"] or t.get("bag") or not t["cells"]:
                continue
            place = next((p for p in self.plan["places"] if p["tray"] == t["id"]), None)
            size = (place["w"], place["d"], place["h"]) if place else design.start_size(self.plan, t)
            rooms = design.rooms(self.plan, t, *size) if size else None
            if rooms is None:                               # drawn as large as it has to be
                size = design.start_size(self.plan, t) or size or (60.0, 60.0, 30.0)
                rooms = design.rooms(self.plan, t, *size)
            out.append((t, size, rooms))
        return out

    def _flow(self, sizes, k):
        """Left upper corners in pixels at k pixels per mm, and the height used. None: something is wider than the board."""
        x, y, row, out = SPACE, SPACE / 2, 0.0, []
        for w, d in sizes:
            w, d = w * k, d * k + TITLE
            if x + w > self.width() - SPACE + 0.5 and x > SPACE:
                x, y, row = SPACE, y + row + SPACE, 0.0
            if x + w > self.width() - SPACE + 0.5:
                return None, 0.0
            out.append((x, y + TITLE))
            x, row = x + w + SPACE, max(row, d)
        return out, y + row + SPACE / 2

    def _lay_out(self):
        found = self._sizes() if self.plan else []
        sizes = [s[:2] for _, s, _ in found] + [NEW]
        lo, hi = 0.02, 6.0
        for _ in range(22):
            k = (lo + hi) / 2
            at, used = self._flow(sizes, k)
            lo, hi = (k, hi) if at and used <= self.height() else (lo, k)
        self.scale = lo
        at = self._flow(sizes, lo)[0] or [(SPACE, SPACE + TITLE)] * len(sizes)
        self.sheets = [Sheet(t, s, r, QRectF(x, y, s[0] * lo, s[1] * lo)) for (t, s, r), (x, y) in zip(found, at)]
        self.new_rect = QRectF(*at[-1], NEW[0] * lo, NEW[1] * lo)

    def resizeEvent(self, event):
        self._lay_out()
        super().resizeEvent(event)

    def to_px(self, sheet, x0, y0, x1, y1) -> QRectF:
        """A rectangle in the tray's own mm; its front is at the bottom."""
        r, k = sheet.rect, self.scale
        return QRectF(r.left() + x0 * k, r.bottom() - y1 * k, (x1 - x0) * k, (y1 - y0) * k)

    def to_mm(self, sheet, pos):
        return (pos.x() - sheet.rect.left()) / self.scale, (sheet.rect.bottom() - pos.y()) / self.scale

    def cells(self, sheet) -> dict:
        """key: rectangle in pixels of each compartment."""
        out = {}
        for well in sheet.rooms.wells if sheet.rooms else ():
            key = design.key_of(sheet.tray, well.cell)
            r = self.to_px(sheet, well.x, well.y, well.x + well.width, well.y + well.depth)
            out[key] = out[key].united(r) if key in out else r
        return out

    # ---- mouse ------------------------------------------------------------------------------------------------------
    def _hit(self, pos):
        for s in self.sheets:
            if not s.rect.adjusted(-NEAR, -TITLE, NEAR, NEAR).contains(pos):
                continue
            sides = ("r" if abs(pos.x() - s.rect.right()) <= NEAR else "") + ("t" if abs(pos.y() - s.rect.top()) <= NEAR else "")
            if sides:
                return "size", s, sides
            for w in s.rooms.walls if s.rooms else ():
                if w.path is not None and self.to_px(s, w.x0, w.y0, w.x1, w.y1).adjusted(-NEAR, -NEAR, NEAR, NEAR).contains(pos):
                    return "wall", s, w
            for key, r in self.cells(s).items():
                if r.contains(pos):
                    return "cell", s, key
            return "tray", s, None
        return None, None, None

    def mousePressEvent(self, event):
        if self.plan is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self._pos, self._moved = event.position(), False
        what, sheet, which = self._hit(event.position())
        self.tray_id = sheet.tray["id"] if sheet else ""
        if what != "wall":
            self.cell_key = which if what == "cell" else ""
        self._drag = {"wall": ("wall", self.tray_id, which), "size": ("size", self.tray_id, which, sheet and sheet.size),
                      "cell": ("cell", self.tray_id, which)}.get(what)
        self.selected.emit(self.tray_id, self.cell_key)
        self.update()

    def mouseMoveEvent(self, event):
        if self.plan is None:
            return
        pos = event.position()
        if self._drag is None or not event.buttons() & Qt.MouseButton.LeftButton:
            what, _, which = self._hit(pos)
            self.setCursor({"cell": Qt.CursorShape.OpenHandCursor}.get(what, Qt.CursorShape.ArrowCursor) if what not in ("wall", "size")
                           else (Qt.CursorShape.SizeHorCursor if which.x1 - which.x0 < which.y1 - which.y0 else Qt.CursorShape.SizeVerCursor)
                           if what == "wall" else {"r": Qt.CursorShape.SizeHorCursor, "t": Qt.CursorShape.SizeVerCursor,
                                                   "rt": Qt.CursorShape.SizeBDiagCursor}[which])
            return
        if not self._moved and (pos - self._pos).manhattanLength() < 5:
            return
        self._moved = True
        sheet = next(s for s in self.sheets if s.tray["id"] == self._drag[1])
        if self._drag[0] == "wall":
            self.pull_wall(sheet, self._drag[2], pos)
        elif self._drag[0] == "size":
            self.pull_side(sheet, self._drag[2], self._drag[3], pos)
        else:
            self._pos, self._drop = pos, self.drop_at(pos)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.update()

    def mouseReleaseEvent(self, _event):
        drag, drop, moved = self._drag, self._drop, self._moved
        self._drag, self._drop, self._moved = None, None, False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if not moved or drag is None:
            return
        if drag[0] == "cell":
            if drop is None:
                self.update()
                return
            self.put(drag[1], drag[2], *drop[:3])
        self.edited.emit()

    def pull_wall(self, sheet, wall, pos):
        x, y = self.to_mm(sheet, pos)
        t = self.plan["wall"] / 2
        upright = wall.x1 - wall.x0 < wall.y1 - wall.y0
        stopped = design.move_wall(self.plan, sheet.tray, sheet.size, wall.path, wall.index, (x if upright else y) - t)
        self.told.emit("The wall stops where the contents need the room. Make the tray larger to go further." if stopped else "")
        self._again(sheet, sheet.size)

    def pull_side(self, sheet, sides, before, pos):
        x, y = self.to_mm(sheet, pos)
        w = max(20.0, min(LARGEST, x)) if "r" in sides else before[0]
        d = max(20.0, min(LARGEST, y)) if "t" in sides else before[1]
        size = (round(w, 1), round(d, 1), before[2])
        if design.rooms(self.plan, sheet.tray, *size) is None:
            self.told.emit("It cannot be smaller with these contents.")
            return
        least = list(sheet.tray.get("least") or (0.0, 0.0, 0.0))
        for i, side in enumerate("rt"):
            if side in sides:
                least[i] = size[i]
        sheet.tray["least"] = least
        self.told.emit(f"{sheet.tray['name']}: at least {size[0]:.0f} × {size[1]:.0f} mm")
        for p in self.plan["places"]:
            if p["tray"] == sheet.tray["id"]:
                p["w"], p["d"] = size[0] if "r" in sides else p["w"], size[1] if "t" in sides else p["d"]
        self._again(sheet, size)

    def _again(self, sheet, size):
        """The same tray redrawn while it is dragged, without moving the others."""
        i = self.sheets.index(sheet)
        w, d = size[0] * self.scale, size[1] * self.scale
        rect = QRectF(sheet.rect.left(), sheet.rect.bottom() - d, w, d)
        self.sheets[i] = Sheet(sheet.tray, size, design.rooms(self.plan, sheet.tray, *size), rect)

    def drop_at(self, pos):
        """Where a compartment let go here would end up."""
        if self.new_rect.adjusted(0, -TITLE, 0, 0).contains(pos):
            return None, None, "right", self.new_rect
        for s in self.sheets:
            for key, r in self.cells(s).items():
                if not r.adjusted(-2, -2, 2, 2).contains(pos):
                    continue
                if (s.tray["id"], key) == (self._drag[1], self._drag[2]):
                    return None
                u, v = (pos.x() - r.left()) / max(1.0, r.width()), (r.bottom() - pos.y()) / max(1.0, r.height())
                near = {"left": u, "right": 1 - u, "front": v, "back": 1 - v}
                side = min(near, key=near.get)
                if near[side] > 0.3:
                    return s.tray["id"], key, "swap", r
                w, h = r.width() / 2, r.height() / 2
                half = {"left": QRectF(r.left(), r.top(), w, r.height()), "right": QRectF(r.center().x(), r.top(), w, r.height()),
                        "back": QRectF(r.left(), r.top(), r.width(), h), "front": QRectF(r.left(), r.center().y(), r.width(), h)}
                return s.tray["id"], key, side, half[side]
        return None

    def put(self, src_id, key, dst_id, target, side):
        """Drops a compartment, and says so when counts had to change."""
        src = design.tray_of(self.plan, src_id)
        dst = design.tray_of(self.plan, dst_id) if dst_id else None
        each = dst is not None and src["per_player"] != dst["per_player"]
        shared = src["per_player"]
        tray, cell = design.dock(self.plan, src, key, dst, target, side)
        self.tray_id, self.cell_key = tray["id"], cell
        self.told.emit("" if not each else "The number is now for all players together." if shared else
                       "The number is now for one player, rounded up.")
        self.selected.emit(self.tray_id, self.cell_key)

    # ---- drawing ----------------------------------------------------------------------------------------------------
    def paintEvent(self, _event):
        if self.plan is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fg = QColor(*(int(v) for v in theme.palette().foreground))
        for s in self.sheets:
            self._paint_sheet(p, s, fg)
        p.setPen(QPen(QColor(fg.red(), fg.green(), fg.blue(), 130), 1.4, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(self.new_rect, 5, 5)
        p.drawText(self.new_rect.adjusted(3, 3, -3, -3), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, "Drop here:\nnew tray")
        if self._drag and self._drag[0] == "cell" and self._moved:
            accent = QColor(255, 176, 46)
            if self._drop:
                fill = QColor(accent)
                fill.setAlpha(120)
                p.setPen(QPen(accent, 2.5))
                p.setBrush(fill)
                p.drawRoundedRect(self._drop[3], 4, 4)
            tray = design.tray_of(self.plan, self._drag[1])
            index = design.index_of(tray, self._drag[2])
            text = tray["cells"][index]["name"] + ("  ⇄" if self._drop and self._drop[2] == "swap" else "")
            r = QFontMetricsF(p.font()).boundingRect(text).adjusted(-8, -5, 8, 5)
            r.moveCenter(self._pos + QPointF(0, -18))
            p.setPen(QPen(accent, 1.5))
            p.setBrush(QColor(35, 35, 40, 235))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        p.end()

    def _paint_sheet(self, p, s, fg):
        t, chosen = s.tray, s.tray["id"] == self.tray_id
        color = QColor.fromRgbF(*t["color"][:3])
        many = P.copies(self.plan, t)
        title = f"{t['name']}{f' ×{many}' if many > 1 else ''}{'  ▣ lid' if t['lid'] else ''}"
        p.setPen(fg)
        font = p.font()
        font.setBold(chosen)
        p.setFont(font)
        head = QRectF(s.rect.left(), s.rect.top() - TITLE, max(s.rect.width(), 40.0), TITLE - 2)
        p.drawText(head, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetricsF(font).elidedText(title, Qt.TextElideMode.ElideRight, head.width()))
        font.setBold(False)
        p.setFont(font)
        p.setPen(QPen(fg if chosen else color.darker(160), 2.4 if chosen else 1.2))
        p.setBrush(color)
        p.drawRoundedRect(s.rect, 5, 5)
        if s.rooms is None:
            p.setPen(QColor(190, 30, 20))
            p.drawText(s.rect.adjusted(4, 4, -4, -4), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, "Does not fit")
            return
        ink = QColor(32, 32, 36)
        for well in s.rooms.wells:
            self._paint_well(p, s, well, color)
        named = set() if s.rooms is None else self._paint_marks(p, s, ink)
        self._paint_tags(p, s)
        for key, r in self.cells(s).items():
            cell = t["cells"][design.index_of(t, key)]
            if chosen and key == self.cell_key:
                p.setPen(QPen(QColor(255, 176, 46), 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 3, 3)
            p.save()
            if r.height() > r.width() * 1.4:                # along a narrow compartment
                p.translate(r.center())
                p.rotate(-90)
                r = QRectF(-r.height() / 2, -r.width() / 2, r.height(), r.width())
            p.setPen(ink)
            name = QFontMetricsF(p.font()).elidedText(cell["name"], Qt.TextElideMode.ElideRight, r.width() - 6)
            if key in named:                                # its piles say what they are
                p.restore()
                continue
            count = f"\n{cell['count']} pcs" if "count" in cell and r.height() > 34 else ""
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, name + count)
            p.restore()

    def _paint_marks(self, p, s, ink) -> set:
        """The text under each pile where they differ, and their numbers in the chosen compartment. Returns the compartments."""
        out = set()
        for i, cell in enumerate(s.tray["cells"]):
            key, piles = design.key_of(s.tray, i), marks.order(self.plan, s.rooms.wells, i)
            chosen = s.tray["id"] == self.tray_id and key == self.cell_key
            if len(piles) < 2 or not (cell.get("marks") or chosen):
                continue
            out.add(key)
            for n, (at, row) in enumerate(piles):
                well = s.rooms.wells[at]
                r = self.to_px(s, *P.pile_places(self.plan, well)[row]).adjusted(2, 2, -2, -2)
                text = P.mark_of(self.plan, cell, n) or cell["name"]
                p.setPen(ink)
                p.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, f"{n + 1}: {text}" if chosen else text)
        return out

    def _paint_tags(self, p, s):
        """A white strip along each side with a label."""
        for pocket in solids._pockets(self.plan, s.tray, *s.size)[0]:
            half, t = pocket.length / 2, max(1.6, 3.0 / self.scale)
            w, d = s.size[:2]
            box = {"front": (pocket.at - half, 0, pocket.at + half, t), "back": (pocket.at - half, d - t, pocket.at + half, d),
                   "left": (0, pocket.at - half, t, pocket.at + half), "right": (w - t, pocket.at - half, w, pocket.at + half)}[pocket.side]
            p.setPen(QPen(QColor(40, 40, 44), 0.8))
            p.setBrush(QColor(250, 249, 244))
            p.drawRect(self.to_px(s, *box))

    def _paint_well(self, p, s, well, color):
        """The compartment, the piles in it, and a bite in the side one reaches in from."""
        r = self.to_px(s, well.x, well.y, well.x + well.width, well.y + well.depth)
        p.setPen(QPen(color.darker(170), 1))
        p.setBrush(color.lighter(135))
        p.drawRect(r)
        cell = s.tray["cells"][well.cell]
        rooms = P.pile_places(self.plan, well) if well.fixed else [(well.x, well.y, well.x + well.width, well.y + well.depth)]
        for (x0, y0, x1, y1), side in zip(rooms, design.reach(self.plan, s.tray, well, *s.size[:2])):
            if well.fixed:
                w, d = (v - P.play_of(cell) for v in P.pile_size(self.plan, well))
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                p.setPen(QPen(QColor(140, 130, 110), 1))
                p.setBrush(QColor(244, 238, 220) if cell["kind"] == "cards" else QColor(214, 196, 156))
                box = self.to_px(s, cx - w / 2, cy - d / 2, cx + w / 2, cy + d / 2)
                form = tokens.form_of(cell)
                if tokens.is_cradled(cell):
                    p.drawPolygon(QPolygonF([box.center() + QPointF(x, -y) for x, y in tokens.outline(form, box.width(), box.height())]))
                else:
                    p.drawRoundedRect(box, 3, 3)
            elif cell["kind"] == "pieces":
                lying = meeples.lay(cell, *meeples.room(self.plan, s.tray, well, s.size[2]))
                for one, rgb in zip(lying, meeples.colors(self.plan, s.tray, len(lying))):
                    face = QColor.fromRgbF(*(0.4 + 0.6 * v for v in rgb))       # pale: the name is written over it
                    p.setPen(QPen(face.darker(160), 1))
                    p.setBrush(face)
                    up = one.z * 0.12 * self.scale                             # those on top a little aside, so that all are seen
                    at = self.to_px(s, *((x0 + x1) / 2 + one.x, (y0 + y1) / 2 + one.y) * 2).center() + QPointF(up, -up)
                    p.drawPolygon(QPolygonF([at + QPointF(x, -y) * self.scale for x, y in meeples.seen_from_above(cell, one)]))
            if side is None:
                continue
            q = self.to_px(s, x0, y0, x1, y1)
            along = q.width() if side in ("front", "back") else q.height()
            half = design.opening_at(self.plan, cell, well, side) / 2 * self.scale if well.fixed else along * 0.4
            deep = min(half, 9.0) if well.fixed else 4.0
            box = {"front": QRectF(q.center().x() - half, q.bottom() - deep, 2 * half, deep),
                   "back": QRectF(q.center().x() - half, q.top(), 2 * half, deep),
                   "left": QRectF(q.left(), q.center().y() - half, deep, 2 * half),
                   "right": QRectF(q.right() - deep, q.center().y() - half, deep, 2 * half)}[side]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color.darker(125))
            p.drawRoundedRect(box, 3, 3)
