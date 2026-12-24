"""Zooming towards the pointer and orbiting about the point under it."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen

from omacad.ui import theme
from omacad.ui.math3d import MAX_DISTANCE, MIN_DISTANCE, clamp_distance, orbit_step, orbit_target, ray_from_screen, \
    zoom_target


def about_pointer() -> bool:
    from omacad.ui.settings import get_settings
    return bool(get_settings().get("zoom_to_cursor", True))


class NavigationMixin:
    """Used by :class:`Viewport3D`."""

    _zoom_anchor = None         # (x, y, camera after the last wheel step, point): the next step keeps the same point
    _orbit = None               # {"pivot", "in_view", "moved"} while dragging about a point on the model

    def _camera_key(self) -> tuple:
        return (*(float(c) for c in self.target), float(self.distance), float(self.azimuth), float(self.elevation))

    def _surface_under(self, x: float, y: float):
        """The point of a visible body under the pointer (with a section view: of what is left of it), or None."""
        from omacad.model.faces import ray_mesh_hit
        proj, view, _ = self.get_matrices()
        origin, ray = ray_from_screen(x, y, self.width(), self.height(), view, proj)
        origin, ray = np.asarray(origin, dtype=np.float64), np.asarray(ray, dtype=np.float64)
        reach, cut = float("inf"), False
        section = self.section
        if section is not None:
            n = np.asarray(section["normal"], dtype=np.float64)
            keep = n if section["flip"] else -n
            side = float((origin - np.asarray(section["origin"]) - n * section["offset"]) @ keep)
            along = float(ray @ keep)
            crossing = -side / along if abs(along) > 1e-9 else -1.0
            if side < 0:                         # we look through the part that is cut away
                if crossing <= 0:
                    return None
                origin, cut = origin + crossing * ray, True
            elif crossing > 0:
                reach = crossing
        held = {self.shell_target_body_id, *getattr(self, "shell_target_body_ids", ())}   # a tool shows its preview instead
        best = None
        for body in self.doc.bodies.values():
            mesh = self._pick_mesh(body)
            if not (body.pickable or body.body_id in held) or mesh is None or not len(mesh.vertices):
                continue
            hit = ray_mesh_hit(mesh, origin, ray)
            if hit is None or hit[0] > reach or (best is not None and hit[0] >= best):
                continue
            best = hit[0]
            if cut:
                corner = np.asarray(mesh.vertices, dtype=np.float64).reshape(-1, 3, 3)[hit[1]]
                if float(np.cross(corner[1] - corner[0], corner[2] - corner[0]) @ ray) > 0:
                    best = 0.0                   # met from inside: what one sees is the cut face itself
        return None if best is None else origin + best * ray

    def _zoom_point(self, x: float, y: float) -> np.ndarray:
        """What a wheel step moves towards: the model, else the sketch being drawn, else straight ahead at the depth of
        the view's centre."""
        last = self._zoom_anchor
        if last is not None and last[:2] == (x, y) and last[2] == self._camera_key():
            return last[3]
        point = self._surface_under(x, y)
        if point is not None:
            return point
        proj, view, _ = self.get_matrices()
        origin, ray = ray_from_screen(x, y, self.width(), self.height(), view, proj)
        ahead = -np.linalg.inv(view)[:3, 2]
        planes = [(self.target, ahead)]
        if self.doc.active_sketch is not None:
            plane = self.doc.active_sketch.plane
            planes.insert(0, (plane.origin, np.asarray(plane.normal, dtype=np.float64)))
        for base, normal in planes:
            slope = float(ray @ normal)
            if abs(slope) < 0.2:                # a plane seen from the side: the point would be far off
                continue
            t = float((np.asarray(base, dtype=np.float64) - origin) @ normal) / slope
            if t > 0:
                return origin + t * ray
        return np.asarray(self.target, dtype=np.float64)

    def zoom_at(self, x: float, y: float, factor: float) -> None:
        """Change the distance by `factor`; what is under the pointer stays under it."""
        if hasattr(self, "camera_ease"):
            self.camera_ease.stop()
        if not about_pointer():
            self.distance = clamp_distance(self.distance * factor)
            return
        point = self._zoom_point(x, y)
        # Take the depth of that point as the view's own depth first. The picture is the same, but the zoom limits and
        # the pan speed now count from what is looked at, so one never gets stuck in front of a surface further away.
        proj, view, _ = self.get_matrices()
        inv = np.linalg.inv(view)
        back, eye = inv[:3, 2].astype(np.float64), inv[:3, 3].astype(np.float64)
        target, distance = np.asarray(self.target, dtype=np.float64), float(self.distance)
        depth = float((eye - point) @ back)
        eye_distance = float(np.linalg.norm(eye - target))
        if proj[3, 3] != 0:                      # orthographic: depth does not change the size
            target = target + back * float((point - target) @ back)
        elif depth > 0 and MIN_DISTANCE <= distance * depth / eye_distance <= MAX_DISTANCE:
            target, distance = eye - back * depth, distance * depth / eye_distance
        new = clamp_distance(distance * factor)
        self.target = zoom_target(target, point, new / distance).astype(np.float32)
        self.distance = new
        self._zoom_anchor = (x, y, self._camera_key(), point)

    def begin_orbit(self, x: float, y: float) -> None:
        self.is_orbiting = True
        self._orbit = None
        pivot = self._surface_under(x, y) if about_pointer() else None
        if pivot is not None:
            _, view, _ = self.get_matrices()
            self._orbit = {"pivot": pivot, "moved": False,
                           "in_view": view[:3, :3].astype(np.float64) @ (pivot - np.asarray(self.target, dtype=np.float64))}

    def orbit_by(self, dx: float, dy: float) -> None:
        self.azimuth, self.elevation = orbit_step(self.azimuth, self.elevation, dx, dy)
        orbit = self._orbit
        if orbit is not None:
            orbit["moved"] = True
            self.target = orbit_target(orbit["pivot"], orbit["in_view"], self.azimuth, self.elevation).astype(np.float32)

    def _draw_orbit_pivot(self, painter) -> None:
        if not self.is_orbiting or self._orbit is None or not self._orbit["moved"]:
            return
        at = self.world_to_screen(self._orbit["pivot"])
        if at is None:
            return
        painter.save()
        color = QColor.fromRgbF(*(float(c) for c in theme.palette().highlight01()[:3]))
        painter.setPen(QPen(color, 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(float(at[0]), float(at[1])), 6.0, 6.0)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(float(at[0]), float(at[1])), 1.5, 1.5)
        painter.restore()
