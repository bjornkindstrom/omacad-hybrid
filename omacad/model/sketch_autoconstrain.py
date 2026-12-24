"""
Omacad - Auto Constrain: the relations and dimensions a sketch still needs to be fully defined.

Like Fusion's AutoConstrain and SolidWorks' Fully Define Sketch. Relations that the drawing already (nearly) meets come
first, then dimensions with the measured values. Everything is tried on the sketch one at a time and kept only when it
takes away freedom and moves nothing farther than the tolerance; the sketch is put back afterwards, so `plan` changes
nothing and the caller applies what the user keeps.
"""
import math
from dataclasses import dataclass, field
from typing import List

from omacad.model.sketch_entities import (SketchArc, SketchCircle, SketchEllipse, SketchLine, SketchPoint, SketchSlot,
                                          point_names, point_of)
from omacad.model.sketch_relations import axis_names, ground_relation, has_relation, relation_name
from omacad.model.sketch_types import SketchConstraint

AXIS_REACH = 1000.0           # mm: half the length of the reference segments that stand for the origin axes
MAX_ELEMENTS = 150            # a larger sketch would take too long to try out


def axis_segment(axis: str):
    """The plane's horizontal ("u") or vertical ("v") axis as a reference segment a dimension can be measured to."""
    return ((-AXIS_REACH, 0.0), (AXIS_REACH, 0.0)) if axis == "u" else ((0.0, -AXIS_REACH), (0.0, AXIS_REACH))


@dataclass
class Suggestion:
    kind: str                         # "constraint" / "dimension"
    ctype: str                        # relation or dimension type
    refs: list
    pts: list = field(default_factory=list)
    value: float = 0.0
    label: str = ""

    def add_to(self, sketch) -> None:
        if self.kind == "constraint":
            sketch.constraints.append(SketchConstraint(sketch.new_constraint_id(), self.ctype, list(self.refs), list(self.pts)))
        else:
            sketch.add_dimension(self.ctype, self.refs[0], self.value, refs=list(self.refs[1:]), pts=list(self.pts))


_POINT_WORDS = {"p1": "start of ", "p2": "end of ", "p_start": "start of ", "p_end": "end of ", "center1": "first centre of ",
                "center2": "second centre of "}


def _word(sketch, eid: str) -> str:
    ent = sketch.get_entity(eid)
    return f"{ent.entity_type} {eid.rsplit('_', 1)[-1]}" if ent is not None else eid


def _relation(sketch, spec) -> Suggestion:
    ctype, refs, pts = spec
    text = f"{relation_name(sketch, ctype)}: " + " and ".join(_word(sketch, r) for r in refs)
    return Suggestion("constraint", ctype, list(refs), list(pts), label=text)


def _dimension(sketch, dim_type, refs, pts, value, text) -> Suggestion:
    return Suggestion("dimension", dim_type, list(refs), list(pts), float(value), f"{text}: {value:.4g} mm")


def _relation_candidates(sketch, tol: float, angle_tol: float):
    """Relations the drawing already meets within the tolerance, the most telling ones first."""
    from omacad.model.sketch_solver import point_on_line_at, solver_arc
    ents = [e for e in sketch.entities if not getattr(e, "fillet_info", None) and not getattr(e, "projected", False)]
    lines = [e for e in ents if isinstance(e, SketchLine)]
    rounds = [e for e in ents if isinstance(e, SketchCircle) or solver_arc(e)]
    owned = {g for a in sketch.entities for g in (getattr(a, "fillet_info", None) or {}).get("guides", ())}
    lines = [l for l in lines if l.entity_id not in owned and math.dist(l.p1, l.p2) > 1e-6]
    slots = [SketchLine(e.entity_id, e.center1, e.center2) for e in ents
             if isinstance(e, SketchSlot) and math.dist(e.center1, e.center2) > 1e-6]      # a slot's axis
    sin_tol = math.sin(math.radians(angle_tol))

    def unit(l):
        n = math.dist(l.p1, l.p2)
        return (l.p2[0] - l.p1[0]) / n, (l.p2[1] - l.p1[1]) / n

    def names(e):
        return ("center",) if isinstance(e, SketchCircle) else point_names(e)

    ends = [(e, k, point_of(e, k)) for e in ents if e.entity_id not in owned for k in names(e)]
    # 1. points that meet
    for i, (a, ka, pa) in enumerate(ends):
        for b, kb, pb in ends[i + 1:]:
            if a is not b and math.dist(pa, pb) <= tol:
                yield ("COINCIDENT", [a.entity_id, b.entity_id], [ka, kb])
    # 2. level and upright lines
    level = {}
    for l in lines + slots:
        ux, uy = unit(l)
        if abs(uy) <= sin_tol:
            level[l.entity_id] = "H"
            yield ("HORIZONTAL", [l.entity_id], [])
        elif abs(ux) <= sin_tol:
            level[l.entity_id] = "V"
            yield ("VERTICAL", [l.entity_id], [])
    # 3. the origin and its axes
    for e, k, p in ends:
        near = (0.0 if abs(p[0]) <= tol else p[0], 0.0 if abs(p[1]) <= tol else p[1])
        ground = ground_relation(sketch, e, k, near)
        if ground:
            yield ground
    # 4. an end on a line, a centre in a line's middle
    for e, k, p in ends:
        for l in lines:
            if l is e:
                continue
            mid = ((l.p1[0] + l.p2[0]) / 2.0, (l.p1[1] + l.p2[1]) / 2.0)
            if math.dist(p, mid) <= tol:
                yield ("MIDPOINT", [e.entity_id, l.entity_id], [k])
            elif point_on_line_at(p, l, max(tol, 1e-6)):
                yield ("POINT_ON_LINE", [e.entity_id, l.entity_id], [k])
    # 5. smooth joints and shared centres
    for l in lines:
        for r in rounds:
            centre = point_of(r, "center")
            radius = r.radius if isinstance(r, SketchCircle) else r.get_circle_params()[1]
            ux, uy = unit(l)
            off = abs((centre[0] - l.p1[0]) * uy - (centre[1] - l.p1[1]) * ux)
            t = (centre[0] - l.p1[0]) * ux + (centre[1] - l.p1[1]) * uy
            if abs(off - radius) <= tol and -tol <= t <= math.dist(l.p1, l.p2) + tol:
                yield ("TANGENT", [l.entity_id, r.entity_id], [])
    # 6. directions
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            if a.entity_id in level or b.entity_id in level:
                continue
            (ax, ay), (bx, by) = unit(a), unit(b)
            if abs(ax * bx + ay * by) <= sin_tol:
                yield ("PERPENDICULAR", [a.entity_id, b.entity_id], [])
            elif abs(ax * by - ay * bx) <= sin_tol:
                yield ("PARALLEL", [a.entity_id, b.entity_id], [])
    # 7. same size
    for i, a in enumerate(rounds):
        ra = a.radius if isinstance(a, SketchCircle) else a.get_circle_params()[1]
        for b in rounds[i + 1:]:
            rb = b.radius if isinstance(b, SketchCircle) else b.get_circle_params()[1]
            if abs(ra - rb) <= tol:
                yield ("EQUAL", [a.entity_id, b.entity_id], [])
                break
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            if not a.is_construction and not b.is_construction and abs(math.dist(a.p1, a.p2) - math.dist(b.p1, b.p2)) <= tol:
                yield ("EQUAL", [a.entity_id, b.entity_id], [])
                break


def _dimension_candidates(sketch):
    """Sizes first, then positions from the origin."""
    from omacad.model.sketch import ref_id
    from omacad.model.sketch_solver import solver_arc
    ents = [e for e in sketch.entities if not getattr(e, "fillet_info", None) and not getattr(e, "projected", False)]
    for e in ents:
        eid = e.entity_id
        if isinstance(e, SketchCircle):
            yield _dimension(sketch, "DIAMETER", [eid], [], 2.0 * e.radius, f"Diameter of {_word(sketch, eid)}")
        elif solver_arc(e):
            yield _dimension(sketch, "RADIUS", [eid], [], e.get_circle_params()[1], f"Radius of {_word(sketch, eid)}")
        elif isinstance(e, SketchSlot):
            yield _dimension(sketch, "LENGTH", [eid], [], math.dist(e.center1, e.center2), f"Length of {_word(sketch, eid)}")
            yield _dimension(sketch, "DIAMETER", [eid], [], 2.0 * e.radius, f"Width of {_word(sketch, eid)}")
        elif isinstance(e, SketchEllipse):
            yield _dimension(sketch, "LENGTH", [eid], [], 2.0 * e.major, f"Length of {_word(sketch, eid)}")
            yield _dimension(sketch, "DIAMETER", [eid], [], 2.0 * e.minor, f"Width of {_word(sketch, eid)}")
        elif isinstance(e, SketchLine) and math.dist(e.p1, e.p2) > 1e-6:
            yield _dimension(sketch, "LENGTH", [eid], [], math.dist(e.p1, e.p2), f"Length of {_word(sketch, eid)}")
    axes = axis_names(sketch) or {"u": "horizontal axis", "v": "vertical axis"}
    points = []
    for e in ents:
        names = ("center",) if isinstance(e, SketchCircle) else point_names(e)
        points += [(e, k, point_of(e, k)) for k in names]
    points.sort(key=lambda t: math.hypot(*t[2]))          # nearest the origin first: one corner places a whole figure
    for e, k, p in points:
        for axis, dist in (("v", abs(p[0])), ("u", abs(p[1]))):
            if dist > 1e-6:
                label = f"{_POINT_WORDS.get(k, '')}{_word(sketch, e.entity_id)} from the {axes[axis]}{' axis' if len(axes[axis]) == 1 else ''}"
                yield _dimension(sketch, "PT_LINE_DIST", [e.entity_id, ref_id(axis_segment(axis))], [k], dist, label)


def _positions(sketch) -> dict:
    return {(e.entity_id, k): point_of(e, k) for e in sketch.entities
            for k in (("center",) if isinstance(e, SketchCircle) else point_names(e))}


def plan(sketch, relations: bool = True, dimensions: bool = True, tol: float = 0.05, angle_tol: float = 0.5,
         seconds: float = 8.0) -> List[Suggestion]:
    """What to add so the sketch gets fully defined (or as close as it goes within `seconds`). The sketch is left as
    it was."""
    import time
    from omacad.model.sketch_solver import sketch_freedom, solve_sketch
    if not sketch.entities or len(sketch.entities) > MAX_ELEMENTS:
        return []
    start = sketch.to_dict()
    drawn = _positions(sketch)
    room = max(tol * 4.0, 1e-3)
    stop = time.monotonic() + seconds
    found: List[Suggestion] = []

    def moved() -> bool:
        return any(p is not None and q is not None and math.dist(p, q) > room
                   for p, q in ((drawn[k], v) for k, v in _positions(sketch).items() if k in drawn))

    try:
        sketch_freedom(sketch)
        dof = sketch.dof

        def attempt(item: Suggestion) -> None:
            nonlocal dof
            free = sketch.free_ids
            if time.monotonic() > stop or (free is not None and not free & set(item.refs)):
                return                       # nothing left to hold on these elements
            keep = sketch.to_dict()
            item.add_to(sketch)
            res = solve_sketch(sketch)
            if res.ok and res.dof is not None and res.dof < dof and not moved():
                found.append(item)
                dof = res.dof
            else:
                sketch.restore_from_dict(keep)

        if dof and relations:
            for spec in list(_relation_candidates(sketch, tol, angle_tol)):
                if not dof:
                    break
                if not has_relation(sketch, spec):
                    attempt(_relation(sketch, spec))
        if dof and dimensions:
            for item in list(_dimension_candidates(sketch)):
                if not dof:
                    break
                attempt(item)
    finally:
        sketch.restore_from_dict(start)
        sketch_freedom(sketch)
        sketch.solve_profiles()
    return found


def apply(sketch, items) -> bool:
    """Adds the kept suggestions and solves; False (and the sketch untouched) when they do not fit together."""
    from omacad.model.sketch_solver import solve_sketch
    before = sketch.to_dict()
    for item in items:
        item.add_to(sketch)
    if solve_sketch(sketch).ok:
        return True
    sketch.restore_from_dict(before)
    return False
