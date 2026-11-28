"""Measurements read from geometry, never equations supplied to the sketch solver."""
import math

from omacad.model.sketch_entities import (
    SketchLine, SketchCircle, SketchArc, SketchSlot, SketchEllipse,
    SketchRect, SketchCenterRect, point_of, arm_vector, ref_segment,
)
from omacad.model.sketch_types import EDGE_PTS


def measured_value(sketch, dim):
    """Return the current measurement, or None for an unsupported/dangling reference."""
    ent = sketch.get_entity(dim.target_entity_id)
    kind = dim.dim_type
    if kind == "LENGTH":
        if isinstance(ent, SketchLine):
            return math.dist(ent.p1, ent.p2)
        if isinstance(ent, SketchSlot):
            return math.dist(ent.center1, ent.center2)
        if isinstance(ent, SketchEllipse):
            return 2 * ent.major
    if kind in ("RADIUS", "DIAMETER"):
        radius = None
        if isinstance(ent, (SketchCircle, SketchSlot)):
            radius = ent.radius
        elif isinstance(ent, SketchEllipse):
            radius = ent.minor
        elif isinstance(ent, SketchArc):
            params = ent.get_circle_params()
            radius = params[1] if params else None
        return radius * (2 if kind == "DIAMETER" else 1) if radius is not None else None
    if kind in ("RECT_WIDTH", "RECT_HEIGHT") and isinstance(ent, (SketchRect, SketchCenterRect)):
        points = ent.get_corners()
        axis = 0 if kind == "RECT_WIDTH" else 1
        return max(p[axis] for p in points) - min(p[axis] for p in points)
    other = sketch.get_entity(dim.refs[0]) if dim.refs else None
    if kind == "ANGLE" and isinstance(ent, SketchLine) and isinstance(other, SketchLine) and len(dim.pts) == 2:
        a, b = arm_vector(ent, dim.pts[0]), arm_vector(other, dim.pts[1])
        length = math.hypot(*a) * math.hypot(*b)
        if length > 1e-12:
            return math.degrees(math.acos(max(-1, min(1, (a[0]*b[0] + a[1]*b[1]) / length))))
    if ent is not None and kind in ("DISTANCE", "HORIZ_DIST", "VERT_DIST") and other is not None and len(dim.pts) == 2:
        a, b = point_of(ent, dim.pts[0]), point_of(other, dim.pts[1])
        if a is not None and b is not None:
            return math.dist(a, b) if kind == "DISTANCE" else abs(a[0]-b[0]) if kind == "HORIZ_DIST" else abs(a[1]-b[1])
    if kind == "PT_LINE_DIST" and ent is not None and dim.refs and dim.pts:
        segment = (other.p1, other.p2) if isinstance(other, SketchLine) else ref_segment(dim.refs[0])
        edge = dim.pts[0] in EDGE_PTS
        point = point_of(ent, "center" if edge else dim.pts[0])
        if segment is not None and point is not None:
            a, b = segment
            length = math.dist(a, b)
            if length > 1e-12:
                value = abs((point[0]-a[0])*(b[1]-a[1]) - (point[1]-a[1])*(b[0]-a[0])) / length
                if edge and isinstance(ent, SketchCircle):
                    value += ent.radius if dim.pts[0] == "edge_far" else -ent.radius
                return value
    return None


def refresh_reference_dimensions(sketch):
    for dim in sketch.dimensions:
        if dim.is_reference:
            value = measured_value(sketch, dim)
            if value is not None:
                dim.value = float(value)


class SketchReferenceMixin:
    """Document operations: creating or converting a measurement is one undo step."""

    def add_reference_dimension(self, sketch_id, dim_type, target, refs=(), pts=(), offset=12.0):
        from omacad.model.sketch_types import SketchDimension
        sketch = self.sketches.get(sketch_id)
        if sketch is None:
            return False
        candidate = SketchDimension("", "Reference", dim_type, target, 0, refs=list(refs), pts=list(pts), is_reference=True)
        value = measured_value(sketch, candidate)
        if value is None:
            self.last_message = "This geometry does not support that reference measurement."
            return False
        if any(d.is_reference and d.dim_type == dim_type and d.target_entity_id == target
               and d.refs == list(refs) and d.pts == list(pts) for d in sketch.dimensions):
            self.last_message = "That reference dimension already exists."
            return False
        before = sketch.to_dict()
        dim = sketch.add_dimension(dim_type, target, value, offset_distance=offset,
                                   name=dim_type.replace("_", " ").title(), refs=list(refs), pts=list(pts))
        dim.is_reference = True
        self.record_sketch_change(sketch, before)
        self.last_message = f"Added reference {dim.dim_id}. Geometry is unchanged."
        self.notify_changed()
        return True

    def set_dimension_reference(self, sketch_id, dim_id, reference):
        from omacad.model.sketch_solver import solve_sketch, sketch_freedom
        sketch = self.sketches.get(sketch_id)
        dim = next((d for d in sketch.dimensions if d.dim_id == dim_id), None) if sketch else None
        if dim is None or dim.is_reference == reference:
            return False
        if dim.follows or any(d.follows == dim_id for d in sketch.dimensions):
            self.last_message = "Unlink this pattern clearance before changing its dimension mode."
            return False
        value = measured_value(sketch, dim)
        if value is None:
            self.last_message = "This dimension cannot be measured from the current geometry."
            return False
        before = sketch.to_dict()
        dim.is_reference, dim.value, dim.expr = bool(reference), float(value), None
        if reference:
            sketch_freedom(sketch)  # update freedom without moving geometry
        else:
            result = solve_sketch(sketch)
            if not result.ok:
                sketch.restore_from_dict(before)
                self.last_message = "Cannot make this dimension driving: " + result.message
                self.notify_changed()
                return False
        self.record_sketch_change(sketch, before)
        self.last_message = "Reference dimension: follows geometry." if reference else "Driving dimension restored."
        self.timeline.recompute(self)
        self.notify_changed()
        return True
