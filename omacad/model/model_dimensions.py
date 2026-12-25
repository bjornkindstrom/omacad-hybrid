"""The sizes of a body as dimensions to draw on it and type over: which step a body or face comes from, and where its
length, radius, height or depth lies in space. Nothing here changes the document."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import List, Optional

import numpy as np

from omacad.model import expr as exprlib
from omacad.model.features.primitives import _placement_matrices

TOL = 0.05                       # mm: a face lies on the side a step made
AROUND = 24                      # places round a circle among which the view chooses the clearest
PRIMITIVES = ("box", "cylinder", "cone", "prism", "sphere")
MAX_SKETCH_DIMS = 12             # a busier sketch would hide the model: it is edited in the sketch


@dataclass
class ModelDimension:
    feature_id: str
    key: str                     # the step's parameter
    label: str
    value: float                 # as shown: a cut goes down, but its depth reads as a positive number
    expr: Optional[str]
    places: np.ndarray           # (N, 2, 3): lines the dimension can be measured along, the view takes the clearest
    centre: np.ndarray           # the dimension line is moved away from here
    leader: bool = False         # drawn on the measure itself (radius), not beside it
    negative: bool = False       # the step holds -value

    @property
    def text(self) -> str:
        number = f"{self.value:.3f}".rstrip("0").rstrip(".")
        return f"{self.label} {number}".strip()

    def new_text(self, value: float, expr: Optional[str]) -> Optional[str]:
        """What to store for a typed value or formula; None when it says what is there already."""
        if (expr or None) == self.expr and (expr or abs(value - round(self.value, 2)) < 1e-9):
            return None
        if expr:
            return f"-({expr})" if self.negative else expr
        return repr(-value if self.negative else value)


def _dimension(feature, key, label, places, centre, matrix, leader=False) -> ModelDimension:
    value, formula = float(getattr(feature, key)), feature.exprs.get(key)
    negative = value < 0
    if negative and formula:
        inner = re.fullmatch(r"-\((.*)\)", formula)
        formula = inner.group(1) if inner else f"-({formula})"
    if formula and exprlib.is_plain_number(formula):
        formula = None
    places = np.asarray(places, dtype=float).reshape(-1, 2, 3)
    world = places @ matrix[:3, :3].T + matrix[:3, 3]
    return ModelDimension(feature.feature_id, key, label, abs(value), formula, world,
                          matrix[:3, :3] @ np.asarray(centre, dtype=float) + matrix[:3, 3], leader, negative)


def _moved(doc, feature, matrix: np.ndarray) -> np.ndarray:
    later = doc.placement_after(feature.feature_id)
    return matrix if later is None else later @ matrix


def _four(m) -> np.ndarray:
    out = np.eye(4)
    out[:3] = np.asarray(m, dtype=float)[:3]
    return out


def _rim(radius: float, z: float) -> np.ndarray:
    a = np.arange(AROUND) * 2 * math.pi / AROUND
    return np.column_stack([radius * np.cos(a), radius * np.sin(a), np.full(AROUND, z)])


def _spokes(radius: float, z: float) -> np.ndarray:
    rim = _rim(radius, z)
    return np.stack([np.broadcast_to([0.0, 0.0, z], rim.shape), rim], axis=1)


def _uprights(radius: float, z0: float, z1: float) -> np.ndarray:
    return np.stack([_rim(radius, z0), _rim(radius, z1)], axis=1)


def primitive_dimensions(doc, f) -> List[ModelDimension]:
    matrix = np.eye(4)
    for m in _placement_matrices(f):
        matrix = _four(m) @ matrix
    matrix = _moved(doc, f, matrix)
    centred = f.center is True or f.center == "center"

    if f.feature_type == "sphere":
        z = f.radius if f.center in ("bottom_center", "on_face", False) else 0.0
        around = np.concatenate([_spokes(f.radius, z)[:, :, order] + shift for order, shift in
                                 (([0, 1, 2], 0), ([0, 2, 1], (0, -z, z)), ([2, 0, 1], (-z, 0, z)))])
        return [_dimension(f, "radius", "R", around, (0, 0, z), matrix, leader=True)]

    z0 = -f.height / 2 if centred else 0.0
    z1 = z0 + f.height
    middle = (0.0, 0.0, (z0 + z1) / 2)
    if f.feature_type == "box":
        if f.is_lid:
            return []                    # the box it belongs to sets its size
        around = centred or f.center == "bottom_center"
        x0, y0 = (-f.length / 2, -f.width / 2) if around else (0.0, 0.0)
        x1, y1 = x0 + f.length, y0 + f.width
        middle = ((x0 + x1) / 2, (y0 + y1) / 2, middle[2])
        # Sizes hold at the bottom: with a taper the top is smaller
        return [_dimension(f, "length", "", [((x0, y, z0), (x1, y, z0)) for y in (y0, y1)], middle, matrix),
                _dimension(f, "width", "", [((x, y0, z0), (x, y1, z0)) for x in (x0, x1)], middle, matrix),
                _dimension(f, "height", "", [((x, y, z0), (x, y, z1)) for x in (x0, x1) for y in (y0, y1)],
                           middle, matrix)]
    out = []
    if f.feature_type == "prism":
        r = f.radius
        out.append(_dimension(f, "across_flats", "", [((-r, 0, z1), (r, 0, z1))] if f.sides % 2 == 0 else
                              [((0, 0, z1), (r, 0, z1))], middle, matrix, leader=True))
    elif f.feature_type == "cone":
        out.append(_dimension(f, "radius", "R", _spokes(f.radius, z0), middle, matrix, leader=True))
        if f.top_radius > 1e-6:
            out.append(_dimension(f, "top_radius", "R", _spokes(f.top_radius, z1), middle, matrix, leader=True))
    else:
        out.append(_dimension(f, "radius", "R", _spokes(f.radius, z0 if f.taper_angle else z1), middle, matrix, leader=True))
    out.append(_dimension(f, "height", "", _uprights(f.radius, z0, z1), middle, matrix))
    return out


def _sketch_matrix(doc, f, sketch) -> np.ndarray:
    return _moved(doc, f, _four(sketch.plane.get_transform_matrix_3x4()))


def _extrude_region(doc, f):
    """(sketch, region in the sketch's plane) of an extrusion, or None when its profile is gone."""
    sketch = doc.sketches.get(f.sketch_id)
    if sketch is None or f.profile_idx >= len(sketch.profiles):
        return None
    idxs = [f.profile_idx] + [i for i in f.extra_profiles if i != f.profile_idx and i < len(sketch.profiles)]
    return sketch, f.region(doc, sketch, idxs)


def extrude_dimensions(doc, f) -> List[ModelDimension]:
    found = _extrude_region(doc, f)
    if found is None:
        return []
    sketch, region = found
    if region.is_empty:
        return []
    matrix, off = _sketch_matrix(doc, f, sketch), float(f.start_offset or 0.0)
    ring = np.asarray(region.convex_hull.exterior.coords, dtype=float)[:-1, :2]
    ring = ring[:: max(1, len(ring) // AROUND)]
    centre = (*ring.mean(axis=0), off)

    def along(key, z0, z1):
        ends = [np.column_stack([ring, np.full(len(ring), z)]) for z in (z0, z1)]
        return _dimension(f, key, "", np.stack(ends, axis=1), (*centre[:2], (z0 + z1) / 2), matrix)
    if f.direction == "symmetric":
        return [along("distance", off - abs(f.distance) / 2, off + abs(f.distance) / 2)]
    if f.direction == "two_sides":
        return [along("distance", off, off + abs(f.distance)), along("distance2", off, off - abs(f.distance2))]
    return [along("distance", off, off + f.distance)]


def _hole_at(f, corners: np.ndarray, back: np.ndarray):
    """(matrix, part) of the drilled hole all `corners` lie on: "bore" or "counterbore"; None if they are on none."""
    for m, _lying in f._placements():
        matrix = back @ _four(m)
        local = (corners - matrix[:3, 3]) @ matrix[:3, :3]
        reach = np.hypot(local[:, 0], local[:, 1])
        for part, radius in (("bore", f.diameter / 2), ("counterbore", f.cb_diameter / 2)):
            if part == "counterbore" and f.hole_type != "counterbore":
                continue
            if np.all(np.abs(reach - radius) < TOL) and local[:, 2].max() < TOL:
                return matrix, part, float(local[:, 2].min())
    return None


def hole_dimensions(f, matrix, part: str, bottom: float) -> List[ModelDimension]:
    key, deep = ("diameter", "depth") if part == "bore" else ("cb_diameter", "cb_depth")
    radius = getattr(f, key) / 2
    across = np.stack([-_rim(radius, 0) , _rim(radius, 0)], axis=1)[: AROUND // 2]
    out = [_dimension(f, key, "ø", across, (0, 0, 0), matrix, leader=True)]
    if part == "counterbore" or not f.through:
        out.append(_dimension(f, deep, "", _uprights(radius, 0, -getattr(f, deep)), (0, 0, bottom / 2), matrix))
    return out


def _extrude_made(doc, f, corners: np.ndarray) -> bool:
    """Whether the extrusion made the face with these corners: one of its ends, or a side along its outline."""
    import shapely
    found = _extrude_region(doc, f)
    if found is None or found[1].is_empty:
        return False
    sketch, region = found
    matrix = _sketch_matrix(doc, f, sketch)
    local = (corners - matrix[:3, 3]) @ matrix[:3, :3]
    z0, z1 = f._z_range()
    if local[:, 2].min() < z0 - TOL or local[:, 2].max() > z1 + TOL:
        return False
    points = shapely.points(local[:, :2])
    if np.ptp(local[:, 2]) > TOL:
        return bool(np.all(shapely.distance(region.boundary, points) < TOL))
    at_an_end = min(abs(local[0, 2] - z0), abs(local[0, 2] - z1)) < TOL
    return bool(at_an_end and np.all(shapely.distance(region, points) < TOL))


def _live_steps(doc, body_id: str) -> list:
    """The body's steps whose numbers are still sizes of the model: those before a Scale no longer are."""
    steps = doc.timeline.features[:doc.timeline.marker_index]
    scaled = [i for i, f in enumerate(steps) if f.feature_type == "scale" and f.target_body_id == body_id
              and not f.suppressed and not f.error]
    return [f for f in steps[scaled[-1] + 1 if scaled else 0:] if not f.suppressed and not f.error and body_id in getattr(f, "_last_body_outputs", ())]


def _sketch_of(doc, f):
    """(sketch, its plane where the body is now), None when it has no dimensions or too many to show on a model."""
    sketch = doc.sketches.get(f.sketch_id)
    if sketch is None or not 0 < len(sketch.dimensions) <= MAX_SKETCH_DIMS:
        return None
    m, plane = _sketch_matrix(doc, f, sketch), sketch.plane
    return sketch, type(plane)(name=plane.name, origin=m[:3, 3], u_axis=m[:3, 0], v_axis=m[:3, 1], normal=m[:3, 2])


def dimensions_for(doc, body_id: str, corners=None):
    """(dimensions, (sketch, plane) or None) to show on a body. With the `corners` (N, 3) of a chosen face, those of the
    hole or extrusion that made it; else, or when none did, those of the step the body began with."""
    steps = _live_steps(doc, body_id)
    if corners is not None:
        corners = np.asarray(corners, dtype=float).reshape(-1, 3)
        for f in reversed(steps):
            if f.feature_type == "hole":
                back = _moved(doc, f, np.eye(4))
                hit = _hole_at(f, corners, back)
                if hit is not None:
                    return hole_dimensions(f, *hit), None
            elif f.feature_type == "extrude" and _extrude_made(doc, f, corners):
                return extrude_dimensions(doc, f), _sketch_of(doc, f)
    first = next((f for f in steps if body_id not in getattr(f, "_last_body_inputs", ())), None)
    if first is None:
        return [], None
    if first.feature_type in PRIMITIVES:
        return primitive_dimensions(doc, first), None
    if first.feature_type == "extrude":
        return extrude_dimensions(doc, first), _sketch_of(doc, first)
    return [], None


def clearest(dim: ModelDimension, screen: np.ndarray, centre) -> int:
    """Which of the places to draw at, from their ends on the screen (N, 2, 2) and the centre there: the longest radius,
    else the line farthest out, the lower and right one when it is even."""
    if dim.leader:
        d = screen[:, 1] - screen[:, 0]
        return int(np.argmax(np.hypot(d[:, 0], d[:, 1]) + 0.05 * d[:, 0]))
    out = screen.mean(axis=1) - np.asarray(centre)
    return int(np.argmax(np.hypot(out[:, 0], out[:, 1]) + 0.2 * out[:, 1] + 0.1 * out[:, 0]))
