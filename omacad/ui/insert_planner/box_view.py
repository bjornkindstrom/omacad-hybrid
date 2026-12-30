"""The insert in its box in 3D: the real bodies, with their contents, that can be lifted apart layer by layer."""
import hashlib
import math
from functools import lru_cache

import manifold3d as m3d
from PySide6.QtCore import QPointF, Qt

from omacad.model.document import Document
from omacad.model.game_insert import plan as P
from omacad.model.game_insert import boards, cardfile, design, meeples, solids, tokens
from omacad.ui.insert_planner import heap_picture
from omacad.ui.viewport import Viewport3D
from omacad.ui.viewport.build_plate_mixin import printer_bed

GREY = 0.62


TOKENS = [tuple(0.25 + 0.75 * v for v in P.COLORS[i]) for i in (1, 2, 3, 5, 6, 4, 0, 7)]      # one for each kind in a tray


@lru_cache(maxsize=256)
def token_pile(shape: tokens.Form, w: float, d: float, t: float, count: int) -> m3d.Manifold:
    """Tokens on top of each other with a groove between them, in the middle of w x d."""
    face = m3d.CrossSection([tokens.outline(shape, w, d)])
    groove = min(0.35, t * 0.2)
    core = face.offset(-groove, m3d.JoinType.Miter).extrude(count * t)
    one = face.extrude(t - groove)
    return core + m3d.Manifold.compose([one.translate([0, 0, i * t]) for i in range(count)])


class Pile:
    """Piles of several kinds, one after the other: the last has what is left."""

    def __init__(self, cell, first: int):
        self.cell, self.first = cell, first                 # number of the lowest kind among all in the tray, for its colour
        self.left = [int(c["count"]) for c in P.layers(cell)]

    def next(self, w: float, d: float, high: float) -> list:
        """[(solid, colour)] around 0, 0 from z = 0. A larger kind rests on the step above the hole of those below it."""
        out, at, step, below = [], 0.0, 0.0, 0.0
        for i, ((one, a, b), hole, many) in enumerate(zip(P.layers_in(self.cell, w, d), tokens.holes(self.cell, w, d), P.per_pile(self.cell, high))):
            if i and hole.area() > below + 1.0:
                at = step
            below, step = hole.area(), step + many * one["t"]
            many = min(many, self.left[i])
            self.left[i] -= many
            if many:
                size = (round(v - P.play_of(one), 3) for v in (a, b))
                out.append((token_pile(tokens.form_of(one), *size, one["t"], many).translate([0, 0, at]), TOKENS[(self.first + i) % len(TOKENS)]))
                at += many * one["t"]
        return out


def two_piles(plan, tray, well, nth: int, w: float, d: float) -> m3d.Manifold:
    """The draw pile, on its slope if it has one, or a few cards on the discard pile."""
    cell = tray["cells"][well.cell]
    pw, pd = P.pile_size(plan, well)
    a, b, t = P.content_size(cell)
    side = design.reach(plan, tray, well, w, d)[0] or "front"
    if abs(pw - P.CARD_PLAY - a) > 0.01:
        a, b = b, a
    high = max(t, cell["count"] * t * (1.0 if nth == 0 else 0.15))
    block = m3d.Manifold.cube([a, b, high])
    if nth == 0 and cell.get("sloped") and side in ("front", "back"):
        block = block.rotate([cardfile.SLOPE, 0, 0])
        block = block.translate([0, -block.bounding_box()[1], 0.05])
        if side == "back":
            block = block.mirror([0, 1, 0]).translate([0, pd - P.CARD_PLAY, 0])
    return block.translate([-a / 2, -(pd - P.CARD_PLAY) / 2, 0])


def contents(plan, placed) -> list:
    """[(solid, colour, place index)]: cards as blocks lying in their wells, tokens as piles of their own shape,
    heaps as mixed tokens, figures as meeples in the players' colours."""
    out = []
    for a in placed:
        if a.tray["spacer"]:
            continue
        w, d, h = a.place["w"], a.place["d"], a.place["h"]
        left = {i: int(c["count"]) for i, c in enumerate(a.tray["cells"]) if c["kind"] == "stack"}
        piles = {i: Pile(c, sum(len(P.layers(b)) for b in a.tray["cells"][:i])) for i, c in enumerate(a.tray["cells"]) if c.get("over")}
        wells = P.wells(plan, a.tray, w, d, h) or []
        for well, nth in zip(wells, cardfile.order(a.tray, wells)):
            kind = a.tray["cells"][well.cell]["kind"]
            if well.fixed:
                pw, pd = P.pile_size(plan, well)
                play = P.play_of(a.tray["cells"][well.cell])
                size = (pw - play, pd - play, well.h - P.HEAD)
                color = (0.95, 0.92, 0.84) if kind == "cards" else TOKENS[sum(len(P.layers(c)) for c in a.tray["cells"][:well.cell]) % len(TOKENS)]
                rooms = P.pile_places(plan, well)
            else:
                cell = a.tray["cells"][well.cell]
                if not P.heap_volume(cell):
                    continue
                size = (well.width - 2, well.depth - 2, 0.0)
                lost = P.slope_loss(cell, well.width, well.depth, P.headroom(plan, a.tray, h))
                deep = (P.heap_volume(cell) + lost) / (size[0] * size[1])
                size = (*size[:2], max(1.0, min(deep, P.headroom(plan, a.tray, h) - 1.0)))
                color = None                                # each piece has its own
                rooms = [(well.x, well.y, well.x + well.width, well.y + well.depth)]
            way = cardfile.way(a.tray["cells"][well.cell])
            if way in ("lean", "box"):
                for block in cardfile.picture(plan, a.tray, well, h, nth):
                    if a.place["turned"]:
                        block = block.rotate([0, 0, 90]).translate([d, 0, 0])
                    out.append((block.translate([a.x0, a.y0, a.z]), color, a.index))
                continue
            if way == "two":
                size = two_piles(plan, a.tray, well, nth, w, d)
            for x0, y0, x1, y1 in rooms:
                blocks = None
                if way == "two":
                    blocks = [(size, color)]
                if kind == "stack":                         # the last pile has what is left
                    cell = a.tray["cells"][well.cell]
                    if cell.get("over"):
                        blocks = piles[well.cell].next(pw, pd, well.h - P.HEAD)
                    if P.on_edge(cell):
                        rolls = sum(x.cell == well.cell for x in wells)
                        many = min(left[well.cell], -(-int(cell["count"]) // rolls))
                        if many < 1:
                            continue
                        left[well.cell] -= many
                        long, short = sorted(P.content_size(cell)[:2], reverse=True)
                        block = token_pile(tokens.form_of(cell), short, long, cell["t"], many).rotate([0, 90, 0])
                        block = block.translate([-many * cell["t"] / 2, 0, short / 2])
                        if abs(pd - long - P.CARD_PLAY) > 0.01:         # the row lies from front to back
                            block = block.rotate([0, 0, 90])
                        blocks = [(block, color)]
                if kind == "stack" and blocks is None:
                    many = min(left[well.cell], round(size[2] / cell["t"]))
                    if many < 1:
                        continue
                    left[well.cell] -= many
                    block = token_pile(tokens.form_of(cell), round(size[0], 3), round(size[1], 3), cell["t"], many)
                elif blocks is not None:
                    pass
                elif kind == "pieces":
                    blocks = meeples.solids(plan, a.tray, cell, meeples.room(plan, a.tray, well, h), a.place["copy"])
                elif kind == "loose":
                    blocks = heap_picture.heap(*(math.floor(v * 10) / 10 for v in size))
                else:
                    block = m3d.Manifold.cube(list(size)).translate([-size[0] / 2, -size[1] / 2, 0])
                for block, color in blocks if blocks is not None else [(block, color)]:
                    block = block.translate([(x0 + x1) / 2, (y0 + y1) / 2, P.base(plan, a.tray) + P.lift(plan, a.tray, h, well) + 0.02])
                    if a.place["turned"]:       # turned about the tray's corner, not the block's own
                        block = block.rotate([0, 0, 90]).translate([d, 0, 0])
                    out.append((block.translate([a.x0, a.y0, a.z]), color, a.index))
    return out


def pile_block(a) -> m3d.Manifold:
    """A pile of boards that lies among the trays."""
    block = m3d.Manifold.cube([a.x1 - a.x0 - 0.2, a.y1 - a.y0 - 0.2, a.place["h"] - 0.1])
    return block.translate([a.x0 + 0.1, a.y0 + 0.1, a.z + 0.05])


def on_top(plan, placed, up=0.0) -> list:
    """The boards that lie on the trays, each as a block: right on the highest tray, `up` higher when lifted apart."""
    z = max((a.top for a in placed), default=0.0) + up
    lying = boards.lay_out(plan)
    if not plan.get("boards"):                              # one height for all of it
        lying = [boards.Lying(0, 0.0, 0.0, 0.0, *plan["box"][:2], plan["top"])]
    return [m3d.Manifold.cube([b.w - 0.6, b.d - 0.6, b.h - 0.2]).translate([b.x + 0.3, b.y + 0.3, z + b.z + 0.1])
            for b in lying if min(b.w, b.d) > 1.0 and b.h > 0.3]


def frame(plan) -> m3d.Manifold:
    """The box: a thin floor and its edges."""
    lx, ly, lz = plan["box"]
    t = max(0.8, max(lx, ly) / 260)
    bars = [m3d.Manifold.cube([lx + 2 * t, ly + 2 * t, t]).translate([-t, -t, -t - 0.2])]
    for z in (0.0, lz):
        for y in (-t, ly):
            bars.append(m3d.Manifold.cube([lx + 2 * t, t, t]).translate([-t, y, z]))
        for x in (-t, lx):
            bars.append(m3d.Manifold.cube([t, ly + 2 * t, t]).translate([x, -t, z]))
    for x in (-t, lx):
        for y in (-t, ly):
            bars.append(m3d.Manifold.cube([t, t, lz + t]).translate([x, y, 0]))
    return m3d.Manifold.batch_boolean(bars, m3d.OpType.Add)


MESHES = 300                # shapes to remember


class BoxView(Viewport3D):
    """Only turns and zooms: no tool, menu or key of the main view works here."""
    PREVIEW_LOOK = ((0.86, 0.72, 0.48), 0.18, (0.93, 0.80, 0.56, 1.0), 2.0)      # cardboard; the trays show through it

    def __init__(self, parent=None):
        super().__init__(Document("Insert preview"), parent)
        self.capture_model_only = True
        self.setMinimumSize(260, 200)
        self.setMouseTracking(False)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setToolTip("Drag to turn, scroll to zoom, double-click to see all of it.")
        self.azimuth, self.elevation = -60.0, 42.0
        self._from, self._fitted, self.stands = QPointF(), None, None
        self.alone = False
        self._meshes = {}                                   # what is drawn of a solid, by its triangles

    def _reuse_mesh(self, body):
        """Most of the insert is the same as before a change: its edges and shading are not worked out again."""
        mesh = body.manifold.to_mesh64()
        key = hashlib.sha1(mesh.vert_properties.tobytes() + mesh.tri_verts.tobytes()).digest()
        drawn = self._meshes.pop(key, None)
        body.render_mesh = self._meshes[key] = body.render_mesh if drawn is None else drawn
        while len(self._meshes) > MESHES:                   # the one that was used longest ago
            del self._meshes[next(iter(self._meshes))]

    def show_insert(self, plan, placed, parts, lift=0.0, lids=True, filled=True, current=-1, only=False, with_boards=True):
        doc = self.doc
        doc.timeline.features.clear()
        doc.timeline.marker_index = 0
        doc.bodies.clear()
        doc.body_colors.clear()
        level = {a.index: a.place["level"] for a in placed}
        levels = max(level.values(), default=0) + 1
        gap = lift * max(40.0, plan["box"][2])

        def add(name, solid, color, place, up):
            if current >= 0 and place >= 0 and place != current:
                color = tuple(c * 0.35 + GREY * 0.65 for c in color)
            feat = doc.add_preview_solid(name, solid.translate([0, 0, up]) if up else solid)
            # not `set_body_color`: that is an undo step, which looks for faces and edges to pick, and nothing is picked here
            self._reuse_mesh(doc.bodies[feat.created_body_id])
            doc.body_colors[feat.created_body_id] = doc.bodies[feat.created_body_id].color = [*map(float, color[:3]), 1.0]

        self.alone = only and current >= 0
        if self.alone:                                  # one tray by itself
            placed = [a for a in placed if a.index == current]
            parts = [p for p in parts if p.place == current]
        else:
            only = False
            if not plan.get("single"):
                add("Box", frame(plan), (0.72, 0.55, 0.36), -1, 0.0)
        for part in parts:
            up = level[part.place] * gap * 1.6
            if part.is_lid:
                if not lids:
                    continue
                up += gap * 0.6
            add(part.name, solids.in_box(part), part.color, part.place, up)
        above = []
        if with_boards and not only:
            for a in placed:
                if a.tray.get("pile"):
                    add("Boards", pile_block(a), a.tray["color"], a.index, level[a.index] * gap * 1.6)
            above = on_top(plan, placed, (levels - 1) * gap * 1.6 + (gap if lift else 0.0))
        # see-through: they lie over everything else
        self.set_preview(m3d.Manifold.batch_boolean(above, m3d.OpType.Add) if above else None)
        if filled:
            for solid, color, place in contents(plan, placed):
                add("Contents", solid, color, place, level[place] * gap * 1.6)
        doc.notify_changed()
        mine = [a for a in placed if a.index == current]
        self.stands = None                                  # the box around what stands on the build plate
        if mine:
            a, up = mine[0], level[current] * gap * 1.6
            self.stands = (a.x0, a.y0, a.z + up, a.x1, a.y1, a.z + up + a.place["h"])
        size = (*plan["box"], round(lift, 2), levels, (current, *parts[0].solid.bounding_box()) if only and parts else 0,
                tuple(round(v) for a in placed for v in (a.x1, a.y1, a.top)) if plan.get("single") else 0)
        if size != self._fitted:
            self._fitted = size
            self.fit()
        self.update()

    def paintGL(self):
        super().paintGL()                                   # only the bodies: `capture_model_only`
        _proj, _view, mvp = self.get_matrices()
        self.render_build_plate(mvp)
        self.render_too_large(mvp)
        self.render_preview(mvp)                            # the boards on top

    def _printed_boxes(self) -> dict:
        return {0: self.stands} if self.stands else {}

    def build_plate_shown(self) -> bool:
        return self.stands is not None and super().build_plate_shown()

    def _plate_place(self, boxes, bed) -> tuple:
        x0, y0, z0, x1, y1, _ = boxes[0]
        return (x0 + x1) / 2, (y0 + y1) / 2, z0

    def fit(self):
        self.zoom_fit()
        self.distance *= 0.62 * max(1.0, 1.6 * self.height() / max(1, self.width()))       # a high view is narrow
        if self.alone and self.build_plate_shown():         # all of the plate, not only a small tray on it
            self.distance = max(self.distance, 1.75 * max(printer_bed()[:2]))
        self.update()

    def mousePressEvent(self, event):
        self._from = event.position()

    def mouseMoveEvent(self, event):
        if event.buttons():
            by, self._from = event.position() - self._from, event.position()
            self.azimuth -= by.x() * 0.4
            self.elevation = max(3.0, min(89.0, self.elevation + by.y() * 0.4))
            self.update()

    def mouseReleaseEvent(self, _event):
        pass

    def mouseDoubleClickEvent(self, _event):
        self.fit()

    def contextMenuEvent(self, _event):
        pass

    def keyPressEvent(self, event):
        event.ignore()

    def keyReleaseEvent(self, event):
        event.ignore()
