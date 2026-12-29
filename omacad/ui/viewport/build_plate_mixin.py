"""View > Build Plate: the printer's plate under the model, and a mark on each body that does not fit the printer."""
from __future__ import annotations

from functools import lru_cache

import manifold3d as m3d
import numpy as np
from OpenGL import GL
from shapely.geometry.polygon import orient

from omacad.model import build_plate, text_layout
from omacad.ui.settings import get_settings

TOO_LARGE = (0.90, 0.22, 0.18)
PLATE = (0.29, 0.56, 0.89)
BOX_EDGES = ((0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7))


def printer_bed() -> list:
    """The printer's size (X, Y, Z), shared with Inspect > Print Check."""
    return list((get_settings().get("print_check") or {}).get("bed") or build_plate.BED)


def chosen_printer():
    """The name of the printer that was chosen; None when only a size is known."""
    return (get_settings().get("print_check") or {}).get("printer")


@lru_cache(maxsize=16)
def label_triangles(text: str, width: float, depth: float) -> np.ndarray:
    """The text as triangles (n, 3, 2), small in the front left corner of a plate with its middle at 0, 0."""
    shape = text_layout.layout(text=text, height=10.0)
    x0, y0, x1, _ = shape.bounds
    scale = min(0.003 * min(width, depth), 0.9 * width / (x1 - x0))         # capitals are 3 % of the plate
    found = []
    for part in getattr(shape, "geoms", [shape]):
        part = orient(part)
        rings = [np.asarray(r.coords)[:-1, :2] for r in (part.exterior, *part.interiors)]
        found.append(np.concatenate(rings)[m3d.triangulate(rings)])
    corner = np.array([0.05 * width - width / 2, 0.03 * depth - depth / 2])
    return (np.concatenate(found) - (x0, y0)) * scale + corner


def box_segments(low, high) -> list:
    """The 12 edges of a box as flat line pairs."""
    corners = [[(low, high)[i >> k & 1][k] for k in range(3)] for i in range(8)]
    return [c for a, b in BOX_EDGES for c in (*corners[a], *corners[b])]


class BuildPlateMixin:
    """Used by :class:`Viewport3D`."""

    def build_plate_shown(self) -> bool:
        return bool(get_settings().get("build_plate", False))

    def toggle_build_plate(self) -> None:
        on = not get_settings().get("build_plate", False)
        get_settings().set("build_plate", on)
        size = " × ".join(f"{v:g}" for v in printer_bed())
        self.status_message.emit(f"Build plate {size} mm. Choose yours in View > Printer." if on else
                                 "Build plate hidden.")
        self.update()

    def _printed_boxes(self) -> dict:
        """Body id -> its box, for the visible bodies that are printed (no helpers)."""
        solids = {i: b.manifold for i, b in self.doc.bodies.items() if b.visible and not b.construction}
        return {i: s.bounding_box() for i, s in solids.items() if s is not None and not s.is_empty()}

    def _plate_place(self, boxes, bed) -> tuple:
        """The plate's centre, at the height of what stands on it."""
        return build_plate.plate_place(boxes, bed)

    def bodies_too_large(self) -> list:
        """Ids of the visible bodies the printer cannot take, however they are turned on the plate."""
        bed = printer_bed()
        return [i for i, box in self._printed_boxes().items()
                if build_plate.placement(build_plate.size_of(box), bed) is None]

    def build_plate_chip(self):
        """(text, colour) for the chip at the top of the view, or None when everything fits as it stands. An open tool
        hides it: a click there would throw away what is being made."""
        if not self.build_plate_shown() or self.doc.active_sketch is not None or self.active_tool_title():
            return None
        large = self.bodies_too_large()
        if large:
            what = self.doc.bodies[large[0]].name if len(large) == 1 else f"{len(large)} bodies"
            return f"⚠ {what} too large for the printer · click to split", (217, 70, 50)
        boxes = list(self._printed_boxes().values())
        if len(boxes) == 1:
            way = build_plate.placement(build_plate.size_of(boxes[0]), printer_bed())
            if way != "straight":
                return f"Fits the printer turned {'90°' if way == 'quarter' else 'slantwise'}", (74, 144, 226)
        return None

    def render_build_plate(self, mvp: np.ndarray) -> None:
        if not self.build_plate_shown() or not self.prog_flat:
            return
        bed, boxes = printer_bed(), self._printed_boxes()
        x, y, z = self._plate_place(list(boxes.values()), bed)
        low = np.array([x - bed[0] / 2, y - bed[1] / 2, z])
        high = np.array([x + bed[0] / 2, y + bed[1] / 2, z])
        a, b, c, d = low, (high[0], low[1], z), high, (low[0], high[1], z)
        GL.glDepthMask(GL.GL_FALSE)         # a backdrop, as the grid: it never hides a body seen from below
        GL.glUseProgram(self.prog_flat)
        GL.glUniformMatrix4fv(GL.glGetUniformLocation(self.prog_flat, "u_mvp"), 1, GL.GL_TRUE, mvp.flatten())
        GL.glUniform4f(GL.glGetUniformLocation(self.prog_flat, "u_color"), *PLATE, 0.13)
        self.draw_buffer_arrays(GL.GL_TRIANGLES, GL.glGetAttribLocation(self.prog_flat, "in_pos"),
                                np.array([a, b, c, a, c, d], dtype=np.float32).reshape(-1))
        flat = label_triangles(build_plate.printer_label(bed, chosen_printer()), *bed[:2]).reshape(-1, 2)
        GL.glUniform4f(GL.glGetUniformLocation(self.prog_flat, "u_color"), *PLATE, 0.95)
        self.draw_buffer_arrays(GL.GL_TRIANGLES, GL.glGetAttribLocation(self.prog_flat, "in_pos"),
                                np.column_stack([flat + (x, y), np.full(len(flat), z)]).astype(np.float32).reshape(-1))
        GL.glUseProgram(0)
        self.draw_thick_lines(mvp, [v for p, q in ((a, b), (b, c), (c, d), (d, a)) for v in (*p, *q)],
                              (*PLATE, 0.95), 2.0, halo=False)
        if self.bodies_too_large():         # how far up the printer reaches matters only now
            self.draw_thick_lines(mvp, box_segments(low, high + (0, 0, bed[2])), (*PLATE, 0.45), 1.2, halo=False)
        GL.glDepthMask(GL.GL_TRUE)

    def render_too_large(self, mvp: np.ndarray) -> None:
        """A red box about each body that does not fit, a little outside it so that the two do not flicker."""
        if not self.build_plate_shown() or self.doc.active_sketch is not None:
            return
        boxes, gap = self._printed_boxes(), float(self.distance) * 0.002
        for body_id in self.bodies_too_large():
            low, high = np.array(boxes[body_id][:3]) - gap, np.array(boxes[body_id][3:]) + gap
            self.draw_thick_lines(mvp, box_segments(low, high), (*TOO_LARGE, 1.0), 2.4, halo=False)
