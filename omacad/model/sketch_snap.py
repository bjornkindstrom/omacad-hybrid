"""
Omacad - 2D Sketch Snapping Engine
Calculates intelligent snapping against Origin, Endpoints, Midpoints,
Orthogonal (H/V) axes, and Grid increments.
"""

import math
from dataclasses import dataclass
from typing import Tuple, Optional, List
import numpy as np
from omacad.model.sketch import (
    Sketch, SketchLine, SketchRect, SketchCircle, SketchArc, SketchSpline, SketchPoint,
    CIRCLE_ANGLE_NAMES, point_of,
)
from omacad.model.sketch_entities import SketchEllipse


Segment = Tuple[Tuple[float, float], Tuple[float, float]]


def _closest_on_segment(pt, p1, p2):
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return p1
    t = max(0.0, min(1.0, ((pt[0] - p1[0]) * dx + (pt[1] - p1[1]) * dy) / L2))
    return (p1[0] + t * dx, p1[1] + t * dy)


@dataclass
class SnapResult:
    """Holds information about the snapped 2D coordinate and its type."""
    uv: Tuple[float, float]
    snap_type: str  # "NONE", "ORIGIN", "ENDPOINT", "MIDPOINT", "EDGE", "AXIS", "ORTHO_H", "ORTHO_V", "GRID", "TANGENT"
    target_uv: Optional[Tuple[float, float]] = None
    guide_line: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
    label: str = ""   # ANGLE snaps: the angle shown next to the cursor ("45°", "90°")
    # SolidWorks-style inference: dotted lines from existing points the cursor lines up with
    inferences: Tuple[Tuple[Tuple[float, float], Tuple[float, float]], ...] = ()
    locked: bool = False      # Shift holds this direction


def inference_anchors(sketch, start_uv=None) -> List[Tuple[float, float]]:
    """Points other geometry can line up with: ends, midpoints, centres and the origin."""
    pts: List[Tuple[float, float]] = [(0.0, 0.0)]
    for ent in (sketch.entities if sketch else ()):
        if isinstance(ent, SketchLine):
            pts += [ent.p1, ent.p2, ((ent.p1[0] + ent.p2[0]) * 0.5, (ent.p1[1] + ent.p2[1]) * 0.5)]
        elif isinstance(ent, SketchRect):
            (x1, y1), (x2, y2) = ent.p1, ent.p2
            pts += [(x1, y1), (x2, y1), (x2, y2), (x1, y2), ((x1 + x2) * 0.5, (y1 + y2) * 0.5)]
        elif isinstance(ent, SketchCircle):
            pts.append(ent.center)
        elif isinstance(ent, SketchArc):
            pts += [ent.p_start, ent.p_end]
        elif isinstance(ent, SketchSpline) and ent.points:
            pts += [ent.points[0], ent.points[-1]]
        elif isinstance(ent, SketchPoint):
            pts.append(ent.p)
        elif isinstance(ent, SketchEllipse):
            pts += [ent.center] + ent.vertices()
    if start_uv is not None:
        pts = [p for p in pts if math.hypot(p[0] - start_uv[0], p[1] - start_uv[1]) > 1e-6]
    return pts


def _best_align(ru, rv, anchors, axis, tol):
    """The anchor whose horizontal (axis 1: same v) or vertical (axis 0: same u) line passes nearest."""
    best = None
    for p in anchors:
        d = abs((rv if axis else ru) - p[axis])
        if d <= tol:
            key = (round(d, 9), math.hypot(ru - p[0], rv - p[1]))
            if best is None or key < best[0]:
                best = (key, p)
    return best[1] if best else None


def _infer(res: "SnapResult", ru, rv, anchors, tol, endpoints=()) -> "SnapResult":
    """Adds inference lines to a start-point snap (H/V/angle), moving it onto a crossing if one is near.
    When that crossing lands right on an existing endpoint, snap directly to the endpoint so closing a chain
    near a 90°/H/V corner never stops a hair short of it."""
    u, v = res.uv
    if res.snap_type == "ORTHO_H":           # slide along the horizontal until a vertical inference
        p = _best_align(ru, rv, anchors, 0, tol)
        if p is not None:
            res.uv = (p[0], v)
            res.inferences = ((p, res.uv),)
    elif res.snap_type == "ORTHO_V":
        p = _best_align(ru, rv, anchors, 1, tol)
        if p is not None:
            res.uv = (u, p[1])
            res.inferences = ((p, res.uv),)
    elif res.snap_type == "ANGLE" and res.target_uv is not None:
        su, sv = res.target_uv
        du, dv = u - su, v - sv
        n = math.hypot(du, dv)
        best = None
        for axis in (0, 1):
            p = _best_align(ru, rv, anchors, axis, tol)
            if p is None or abs((du, dv)[axis]) < 1e-9 * max(n, 1.0):
                continue
            t = (p[axis] - (su, sv)[axis]) / (du, dv)[axis]
            q = (su + t * du, sv + t * dv)
            d = math.hypot(q[0] - ru, q[1] - rv)
            if d <= 2.0 * tol and (best is None or d < best[0]):
                best = (d, p, q)
        if best is not None:
            res.uv = best[2]
            res.inferences = ((best[1], best[2]),)
    if res.inferences and endpoints:
        near_ep = min(endpoints, key=lambda ep: math.hypot(res.uv[0] - ep[0], res.uv[1] - ep[1]))
        if math.hypot(res.uv[0] - near_ep[0], res.uv[1] - near_ep[1]) <= tol:
            return SnapResult(uv=near_ep, snap_type="ENDPOINT", target_uv=near_ep)
    return res


def _origin_axes(sketch):
    """{"u": name, "v": name} of the world axes lying along the plane's u and v axes through its origin, for
    sketches on XY/XZ/YZ (a face plane's u/v lines are not world axes)."""
    plane = getattr(sketch, "plane", None)
    name = str(getattr(plane, "name", "")).upper()
    if name not in ("XY", "XZ", "YZ"):
        return None
    return {"u": name[0], "v": name[1]}


def _axis_snap(ru, rv, axes, snap_distance, step):
    """Lock onto the axis the cursor is near: v == 0 is the plane's u axis (e.g. X), u == 0 its v axis."""
    du, dv = abs(rv), abs(ru)     # distance to the u axis (v=0) and to the v axis (u=0)
    if min(du, dv) > snap_distance:
        return None
    if du <= dv:
        u = round(ru / step) * step if step else ru
        return SnapResult(uv=(u, 0.0), snap_type="AXIS", target_uv=(u, 0.0),
                          guide_line=((-2000.0, 0.0), (2000.0, 0.0)), label=f"On {axes['u']} axis")
    v = round(rv / step) * step if step else rv
    return SnapResult(uv=(0.0, v), snap_type="AXIS", target_uv=(0.0, v),
                      guide_line=((0.0, -2000.0), (0.0, 2000.0)), label=f"On {axes['v']} axis")


def lock_to_direction(start, direction, raw, snap) -> SnapResult:
    """The end of a line held to one direction from `start`: level with the point the cursor snapped to (a dotted line
    shows which), else under the cursor."""
    (su, sv), (du, dv) = start, direction
    aim = snap.uv if snap.snap_type in ("ORIGIN", "ENDPOINT", "MIDPOINT", "EDGE") else raw
    t = (aim[0] - su) * du + (aim[1] - sv) * dv
    uv = (su + t * du, sv + t * dv)
    if abs(du) < 1e-9:
        uv = (su, uv[1])                 # exactly upright / level, so the relation is seen
    elif abs(dv) < 1e-9:
        uv = (uv[0], sv)
    kind = "ORTHO_V" if abs(du) < 1e-9 else "ORTHO_H" if abs(dv) < 1e-9 else "ANGLE"
    res = SnapResult(uv=uv, snap_type=kind, target_uv=uv, label="Locked",
                     guide_line=((su - 2000.0 * du, sv - 2000.0 * dv), (su + 2000.0 * du, sv + 2000.0 * dv)))
    res.locked = True
    if aim is not raw and math.dist(aim, uv) > 1e-6:
        res.inferences = ((aim, uv),)
    return res


class SketchSnapper:
    """Finds the best magnetic snap point for a given 2D cursor coordinate."""

    @staticmethod
    def snap(
        raw_uv: Tuple[float, float],
        sketch: Optional[Sketch],
        start_uv: Optional[Tuple[float, float]] = None,
        snap_distance: float = 4.0,  # mm tolerance
        grid_step: float = 5.0,      # mm grid step
        enable_grid_snap: bool = True,
        enable_geom_snap: bool = True,
        reference_segments=None,  # np.ndarray (N, 2, 2) of projected body edges
        infer: bool = False,      # dotted inference lines from the sketch's other points (drawing tools)
        hint_line=None,           # a line the cursor touched: offer directions parallel and square to it
    ) -> SnapResult:
        res = SketchSnapper._snap(raw_uv, sketch, start_uv, snap_distance, grid_step, enable_grid_snap,
                                  enable_geom_snap, reference_segments, infer, hint_line)
        return res

    @staticmethod
    def _snap(raw_uv, sketch, start_uv, snap_distance, grid_step, enable_grid_snap, enable_geom_snap,
              reference_segments, infer, hint_line=None) -> SnapResult:
        ru, rv = raw_uv

        if not enable_geom_snap and not enable_grid_snap:
            return SnapResult(uv=(ru, rv), snap_type="NONE")

        # 1. Highest Priority: Origin (0, 0)
        if enable_geom_snap:
            dist_origin = math.hypot(ru, rv)
            if dist_origin <= snap_distance:
                return SnapResult(uv=(0.0, 0.0), snap_type="ORIGIN", target_uv=(0.0, 0.0))

        # 2. Geometry Endpoints & Centers
        endpoints: List[Tuple[float, float]] = []
        if enable_geom_snap and sketch:
            midpoints: List[Tuple[float, float]] = []

            for ent in sketch.entities:
                if isinstance(ent, SketchLine):
                    endpoints.append(ent.p1)
                    endpoints.append(ent.p2)
                    midpoints.append(((ent.p1[0] + ent.p2[0]) * 0.5, (ent.p1[1] + ent.p2[1]) * 0.5))
                elif isinstance(ent, SketchRect):
                    x1, y1 = ent.p1
                    x2, y2 = ent.p2
                    endpoints.extend([
                        (min(x1, x2), min(y1, y2)),
                        (max(x1, x2), min(y1, y2)),
                        (max(x1, x2), max(y1, y2)),
                        (min(x1, x2), max(y1, y2))
                    ])
                    # midpoints of rectangle edges
                    midpoints.extend([
                        ((x1 + x2) * 0.5, min(y1, y2)),
                        ((x1 + x2) * 0.5, max(y1, y2)),
                        (min(x1, x2), (y1 + y2) * 0.5),
                        (max(x1, x2), (y1 + y2) * 0.5),
                    ])
                elif isinstance(ent, SketchCircle):
                    endpoints.append(ent.center)
                    for name in CIRCLE_ANGLE_NAMES:
                        endpoints.append(point_of(ent, name))
                elif isinstance(ent, SketchArc):
                    endpoints.append(ent.p_start)
                    endpoints.append(ent.p_end)
                    midpoints.append(ent.p_mid)
                    params = ent.get_circle_params()
                    if params:
                        endpoints.append(tuple(params[0]))     # the arc's centre point (drawn since #225)
                elif isinstance(ent, SketchSpline) and ent.points:
                    endpoints.extend((ent.points[0], ent.points[-1]))
                elif isinstance(ent, SketchPoint):
                    endpoints.append(ent.p)
                elif isinstance(ent, SketchEllipse):
                    endpoints.append(ent.center)
                    endpoints.extend(ent.vertices())          # the ends of both axes

            # Edges of the surrounding geometry (face boundary, other bodies' edges in this plane)
            ref = reference_segments
            if ref is not None and len(ref):
                q = np.array([ru, rv])
                A, B = ref[:, 0], ref[:, 1]
                for pts, dest in ((np.concatenate([A, B]), endpoints), ((A + B) * 0.5, midpoints)):
                    dd = np.hypot(*(pts - q).T)
                    i = int(dd.argmin())
                    if dd[i] <= snap_distance:
                        dest.append((float(pts[i, 0]), float(pts[i, 1])))

            # Check Endpoints
            best_ep = None
            min_ep_dist = snap_distance
            for ep in endpoints:
                d = math.hypot(ru - ep[0], rv - ep[1])
                if d <= min_ep_dist:
                    min_ep_dist = d
                    best_ep = ep

            if best_ep is not None:
                return SnapResult(uv=best_ep, snap_type="ENDPOINT", target_uv=best_ep)

            # Check Midpoints
            best_mp = None
            min_mp_dist = snap_distance
            for mp in midpoints:
                d = math.hypot(ru - mp[0], rv - mp[1])
                if d <= min_mp_dist:
                    min_mp_dist = d
                    best_mp = mp

            if best_mp is not None:
                return SnapResult(uv=best_mp, snap_type="MIDPOINT", target_uv=best_mp)

        # 2b. Anywhere along an edge (reference edges and the sketch's own lines)
        if enable_geom_snap:
            edge_segs: List[Segment] = []
            if sketch:
                for ent in sketch.entities:
                    edge_segs.extend(ent.to_lines())
            best_edge, best_d = None, snap_distance
            ref = reference_segments
            if ref is not None and len(ref):
                A, B = ref[:, 0], ref[:, 1]
                D = B - A
                L2 = (D * D).sum(axis=1)
                q = np.array([ru, rv])
                t = np.where(L2 > 1e-12, ((q - A) * D).sum(axis=1) / np.where(L2 > 1e-12, L2, 1.0), 0.0)
                P = A + np.clip(t, 0.0, 1.0)[:, None] * D
                dd = np.hypot(*(P - q).T)
                i = int(dd.argmin())
                if dd[i] <= best_d:
                    best_edge, best_d = (float(P[i, 0]), float(P[i, 1])), float(dd[i])
            for a, b in edge_segs:
                q = _closest_on_segment((ru, rv), a, b)
                d = math.hypot(ru - q[0], rv - q[1])
                if d <= best_d:
                    best_edge, best_d = q, d
            if best_edge is not None:
                return SnapResult(uv=best_edge, snap_type="EDGE", target_uv=best_edge)

        # 2c. The origin axes of an origin-plane sketch (Fusion: the cursor locks onto the axis, #227)
        axes = _origin_axes(sketch) if enable_geom_snap else None

        # 3. Orthogonal Alignment (Horizontal / Vertical against start point)
        if start_uv is not None:
            su, sv = start_uv
            # Check horizontal alignment (v == sv)
            if abs(rv - sv) <= snap_distance:
                guide = ((su - 500.0, sv), (su + 500.0, sv))
                u_coord = round(ru / grid_step) * grid_step if enable_grid_snap else ru
                if axes and abs(ru) <= snap_distance:
                    u_coord = 0.0                       # where the horizontal line crosses the vertical axis
                res = SnapResult(uv=(u_coord, sv), snap_type="ORTHO_H", target_uv=(su, sv), guide_line=guide)
                return _infer(res, ru, rv, inference_anchors(sketch, start_uv), snap_distance, endpoints) if infer and enable_geom_snap else res

            # Check vertical alignment (u == su)
            if abs(ru - su) <= snap_distance:
                guide = ((su, sv - 500.0), (su, sv + 500.0))
                v_coord = round(rv / grid_step) * grid_step if enable_grid_snap else rv
                if axes and abs(rv) <= snap_distance:
                    v_coord = 0.0
                res = SnapResult(uv=(su, v_coord), snap_type="ORTHO_V", target_uv=(su, sv), guide_line=guide)
                return _infer(res, ru, rv, inference_anchors(sketch, start_uv), snap_distance, endpoints) if infer and enable_geom_snap else res

        if axes:
            res = _axis_snap(ru, rv, axes, snap_distance, grid_step if enable_grid_snap else 0.0)
            if res is not None:
                if infer:                    # slide along the axis to line up with another point
                    along = 0 if res.uv[1] == 0.0 else 1
                    p = _best_align(ru, rv, inference_anchors(sketch, start_uv), along, snap_distance)
                    if p is not None and abs(p[1 - along]) > 1e-9:
                        res.uv = (p[0], 0.0) if along == 0 else (0.0, p[1])
                        res.target_uv = res.uv
                        res.inferences = ((p, res.uv),)
                return res

        if start_uv is not None:
            su, sv = start_uv
            # 45° diagonals, and 90°/45° to the line that ends where this one starts (Björn #98)
            dirs = [((1.0, 1.0), "45°"), ((1.0, -1.0), "45°")]
            prev = next((e for e in reversed(sketch.entities) if getattr(e, "entity_type", "") == "line"
                         and math.hypot(e.p2[0] - su, e.p2[1] - sv) < 1e-6), None) if sketch else None
            if prev is not None:
                pu, pv = prev.p2[0] - prev.p1[0], prev.p2[1] - prev.p1[1]
                dirs += [((-pv, pu), "90°"), ((pu - pv, pv + pu), "45°"), ((pu + pv, pv - pu), "45°")]
            if hint_line is not None and enable_geom_snap:
                hu, hv = hint_line.p2[0] - hint_line.p1[0], hint_line.p2[1] - hint_line.p1[1]
                dirs = [((hu, hv), "∥"), ((-hv, hu), "⟂")] + dirs
            best = None
            for (du, dv), label in dirs:
                n = math.hypot(du, dv)
                if n < 1e-9:
                    continue
                du, dv = du / n, dv / n
                t = (ru - su) * du + (rv - sv) * dv
                d = abs((ru - su) * dv - (rv - sv) * du)
                if d <= snap_distance and abs(t) > snap_distance and (best is None or d < best[0]):
                    best = (d, du, dv, t, label)
            if best is not None:
                _, du, dv, t, label = best
                guide = ((su - 500.0 * du, sv - 500.0 * dv), (su + 500.0 * du, sv + 500.0 * dv))
                res = SnapResult(uv=(su + t * du, sv + t * dv), snap_type="ANGLE", target_uv=(su, sv),
                                 guide_line=guide, label=label)
                return _infer(res, ru, rv, inference_anchors(sketch, start_uv), snap_distance, endpoints) if infer and enable_geom_snap else res

        # 3b. Inference: line up with existing points horizontally and/or vertically
        if infer and enable_geom_snap:
            anchors = inference_anchors(sketch, start_uv)
            pv = _best_align(ru, rv, anchors, 0, snap_distance)   # same u: vertical inference line
            ph = _best_align(ru, rv, anchors, 1, snap_distance)   # same v: horizontal inference line
            if pv is not None or ph is not None:
                step = grid_step if enable_grid_snap and grid_step > 0 else 0.0
                u = pv[0] if pv is not None else (round(ru / step) * step if step else ru)
                v = ph[1] if ph is not None else (round(rv / step) * step if step else rv)
                if endpoints:
                    near_ep = min(endpoints, key=lambda ep: math.hypot(u - ep[0], v - ep[1]))
                    if math.hypot(u - near_ep[0], v - near_ep[1]) <= snap_distance:
                        return SnapResult(uv=near_ep, snap_type="ENDPOINT", target_uv=near_ep)
                lines = tuple((p, (u, v)) for p in (pv, ph) if p is not None)
                return SnapResult(uv=(u, v), snap_type="INFER", inferences=lines)

        # 4. Grid Snapping
        if enable_grid_snap and grid_step > 0:
            gu = round(ru / grid_step) * grid_step
            gv = round(rv / grid_step) * grid_step
            return SnapResult(uv=(gu, gv), snap_type="GRID")

        # 5. Free movement
        return SnapResult(uv=(ru, rv), snap_type="NONE")
