"""
Omacad - Sketch constraint solver (SolveSpace)

Translates a Sketch (lines, circles and arcs, constraints, and the dimensions that apply to them)
into a SolveSpace system, solves it and writes the new coordinates back.
A drawn arc is a SolveSpace arc (centre, start, end; its radius and ends move with constraints and dimensions).
A projected arc (a body edge) is held where it is. A slot is its two centres, the axis between them (so it takes
Horizontal/Vertical/Parallel/... like a line) and its radius. Rectangles are not part of the solver yet; a fillet
arc's two lines are solved as the sharp corner it rounds (Sketch.refit_fillets puts the arc back after).
A spline takes part only through the points that a dimension or constraint names (pt0, pt1, ...), so a
spline without dimensions adds no degrees of freedom.
An ellipse is its centre and the end of its major axis (the axis between them takes line relations, like a slot's)
plus its minor radius, held on a helper circle round the centre so a width dimension can drive it. Its LENGTH
dimension is the whole major axis (2a), its DIAMETER the whole minor axis (2b).
"""

import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, Optional, Tuple

from python_solvespace import SolverSystem

from omacad.model.sketch import (Sketch, SketchArc, SketchLine, SketchCircle, SketchSlot, SketchSpline, SketchPoint, SketchEllipse,
                                 SOLVER_DIM_TYPES,
                                 EDGE_PTS, point_of, point_names, circle_point_angle, ref_segment)

SUPPORTED = (SketchLine, SketchCircle, SketchSlot, SketchPoint, SketchEllipse)
FIXED_GROUP, FREE_GROUP = 1, 2
ORIGIN_RELATIONS = ("ORIGIN", "ON_U_AXIS", "ON_V_AXIS", "CENTERED")      # see sketch_relations


def solver_arc(ent) -> bool:
    """A drawn arc the solver moves: not a fillet arc (refit from its lines) and not a straight (degenerate) one."""
    return (isinstance(ent, SketchArc) and not getattr(ent, "fillet_info", None)
            and ent.get_circle_params() is not None)


def _solved_kind(ent) -> bool:
    return isinstance(ent, SUPPORTED) or solver_arc(ent)


@dataclass
class SolveResult:
    ok: bool
    dof: Optional[int] = None
    message: str = ""
    conflicts: set = field(default_factory=set)   # elements of the constraints that clash (over defined)


def sketch_freedom(sketch: Sketch) -> SolveResult:
    """The sketch's degrees of freedom and which elements can still move, without moving anything: the same system
    as a solve, but nothing is written back (sketch.dof / free_ids / solved_ids are set). Also for a sketch with no
    relations yet, where a solve does nothing (every element is then free)."""
    return solve_sketch(sketch, dry=True)


def solve_sketch(sketch: Sketch, fixed_ids: Iterable[str] = (), pinned: Iterable[Tuple[str, str]] = (),
                 dry: bool = False) -> SolveResult:
    """Enforces the sketch's constraints in place. Geometry is only modified on success.

    fixed_ids: entities held exactly where they are (e.g. just moved by the user); the
    connected geometry adjusts around them.
    pinned: (entity_id, point_name) pairs held in place, e.g. the start of a line whose length
    dimension is being edited, so the line grows from that end.
    """
    from omacad.model.sketch_reference import refresh_reference_dimensions
    refresh_reference_dimensions(sketch)
    _measure_from_walls(sketch)
    ents = _solver_entities(sketch)
    if dry and not ents:                    # nothing the solver handles: no freedom to tell
        sketch.dof = None
        sketch.free_ids = sketch.solved_ids = None
        return SolveResult(True, None, "")
    if not dry and not sketch.constraints and not any(d.dim_type in SOLVER_DIM_TYPES for d in sketch.driving_dimensions):
        sketch.dof = None
        sketch.free_ids = sketch.solved_ids = None
        return SolveResult(True, None, "")
    fixed = {c.refs[0] for c in sketch.constraints if c.ctype == "FIX" and c.refs} | set(fixed_ids)
    fixed |= {eid for eid, e in ents.items() if isinstance(e, SketchArc) and getattr(e, "projected", False)}

    held = set(fixed_ids)
    for c in sketch.constraints if held and not dry else ():
        # the solver skips relations between held elements, so one to the origin would silently stop being true
        if c.ctype in ORIGIN_RELATIONS and set(c.refs) <= held and not relation_holds(sketch, c.ctype, c.refs, c.pts):
            return SolveResult(False, None, "Held at the origin (remove that relation, or use Move)", set(c.refs))

    corners = _sharp_corners(sketch, ents)
    sketch.conflict_ids = set()
    sol, msg = _attempt(sketch, ents, fixed, True, tuple(pinned), corners)
    conflicts = set(sketch.conflict_ids)
    if sol is None and not msg.startswith("Constraints would collapse"):
        # SolveSpace reports redundant-but-consistent systems (e.g. a closed triangle with all
        # three lengths dimensioned) as failures: retry without dimensions and accept the
        # result if the dimensions happen to hold.
        alt, _ = _attempt(sketch, ents, fixed, False, tuple(pinned), corners)
        if alt is not None and _dims_hold(sketch, ents, alt[0], corners):
            sol, msg = alt, ""
        if sol is None and fixed:
            # A fixed rectangle side can already imply its opposite side's length.
            # Drop one redundant equation, retaining all other dimensions, and only
            # accept a solution that still satisfies every requested dimension.
            for dim in sketch.driving_dimensions:
                alt, _ = _attempt(sketch, ents, fixed, True, tuple(pinned), corners,
                                  skip_dims={dim.dim_id})
                if alt is not None and _dims_hold(sketch, ents, alt[0], corners):
                    sol, msg = alt, ""
                    break
    if sol is None:
        sketch.dof = None
        sketch.free_ids = sketch.solved_ids = None
        sketch.conflict_ids = conflicts
        return SolveResult(False, None, msg, conflicts)

    values, dof = sol
    sketch.conflict_ids = set()
    sketch.free_ids = values.pop("#free", None)
    sketch.solved_ids = set(ents)
    if dry:
        sketch.dof = dof
        return SolveResult(True, dof, "")
    for eid, ent in ents.items():
        if isinstance(ent, SketchLine):
            ent.p1, ent.p2 = values[eid]
        elif isinstance(ent, SketchSpline):
            for name, uv in values[eid].items():
                ent.points[int(name[2:])] = uv
        elif isinstance(ent, SketchArc):
            _write_arc(ent, *values[eid])
        elif isinstance(ent, SketchSlot):
            ent.center1, ent.center2, ent.radius = values[eid]
        elif isinstance(ent, SketchEllipse):
            ent.center, ent.major_end, ent.minor = values[eid][0], values[eid][1], abs(values[eid][2])
        elif isinstance(ent, SketchPoint):
            ent.p = values[eid]
        else:
            ent.center = values[eid]
            if f"{eid}#r" in values:
                ent.radius = values[f"{eid}#r"]
    sketch.dof = dof
    sketch.refit_fillets()
    sketch.refit_spline_offsets()
    sketch.solve_profiles()
    return SolveResult(True, dof, "")


def solve_keeping_arcs(sketch: Sketch, ids: Iterable[str]) -> SolveResult:
    """Solves a sketch after a relation was added on these elements: their arcs are held first (the other element
    goes to the arc, as before arcs were solved), and only if that cannot work may they move too. The final solve
    is a plain one, so the degrees of freedom and the defined/free colours are right."""
    arcs = [i for i in ids if solver_arc(sketch.get_entity(i))]
    if arcs and solve_sketch(sketch, fixed_ids=arcs).ok:
        res = solve_sketch(sketch)
        if res.ok:
            return res
    return solve_sketch(sketch)


def _named_points(sketch, targets: Dict[str, object], accept) -> Dict[str, set]:
    """Entity id -> the point names that dimensions and constraints refer to."""
    named: Dict[str, set] = {}

    def note(eid, name):
        if eid in targets and accept(targets[eid], name):
            named.setdefault(eid, set()).add(name)

    for d in sketch.driving_dimensions:
        if d.pts:
            note(d.target_entity_id, d.pts[0])
        if d.refs and len(d.pts) > 1:
            note(d.refs[0], d.pts[1])
    for c in sketch.constraints:
        for eid, name in zip(c.refs, c.pts):
            note(eid, name)
    return named


def _spline_points(sketch) -> Dict[str, set]:
    """Spline id -> the point names that dimensions and constraints refer to."""
    splines = {e.entity_id: e for e in sketch.entities if isinstance(e, SketchSpline)}
    return _named_points(sketch, splines, lambda ent, name: point_of(ent, name) is not None)


def _circle_angle_points(sketch) -> Dict[str, set]:
    """Circle id -> the 45-degree point names that dimensions and constraints refer to."""
    circles = {e.entity_id: e for e in sketch.entities if isinstance(e, SketchCircle)}
    return _named_points(sketch, circles, lambda _ent, name: circle_point_angle(name) is not None)


def _solver_entities(sketch) -> Dict[str, object]:
    named = _spline_points(sketch)
    return {e.entity_id: e for e in sketch.entities if _solved_kind(e) or e.entity_id in named}


def _arc_ends(arc) -> Tuple[Tuple[float, float], Tuple[float, float], bool]:
    """(start, end, swapped) as SolveSpace wants them: it runs an arc counter-clockwise from start to end."""
    ccw = arc.get_circle_params()[4]
    return (arc.p_start, arc.p_end, False) if ccw else (arc.p_end, arc.p_start, True)


def _write_arc(arc, center, start, end) -> None:
    """Puts a solved arc back (start/end in the arc's own order): the middle point half way round, in the arc's own
    direction, at the start's radius."""
    params = arc.get_circle_params()
    ccw = params[4]
    if max(math.dist(start, arc.p_start), math.dist(end, arc.p_end), math.dist(center, params[0])) < 1e-12:
        return                          # did not move: keep the arc exactly as drawn (no round-off in its middle)
    cx, cy = center
    r = math.hypot(start[0] - cx, start[1] - cy)
    a0 = math.atan2(start[1] - cy, start[0] - cx)
    a1 = math.atan2(end[1] - cy, end[0] - cx)
    sweep = (a1 - a0) % (2 * math.pi) if ccw else -((a0 - a1) % (2 * math.pi))
    mid = a0 + sweep / 2.0
    arc.p_start, arc.p_end = tuple(start), tuple(end)
    arc.p_mid = (cx + r * math.cos(mid), cy + r * math.sin(mid))


def _measure_from_walls(sketch) -> None:
    """A distance measured from a rounded corner's guide line is moved over to the wall the guide carries on (#100):
    the guide is free in the solver and re-seated afterwards, so the solver moved the guide instead of the point."""
    walls = sketch.corner_guide_walls()
    if not walls:
        return
    for d in sketch.driving_dimensions:
        if d.dim_type == "PT_LINE_DIST" and d.refs and d.refs[0] in walls:
            d.refs = [walls[d.refs[0]], *d.refs[1:]]


def _sharp_corners(sketch, ents) -> list:
    """(line_a, end_a, line_b, end_b, corner, trim_a, trim_b) for every fillet between two solver lines (line_b and
    end_b None where the line meets a whole circle or ellipse: only the line has an end there). The arc is
    not in the solver, so lengthening one side left its neighbour where it was and the refit pulled the side back;
    solved as the sharp corner, the neighbour follows, and a length dimension (which measures the flat) becomes
    flat + the trims at its ends."""
    corners = []
    for arc in sketch.entities:
        corner = sketch.sharp_corner(arc)
        info = getattr(arc, "fillet_info", None)
        if corner is None or info["line_a"] not in ents or info["line_b"] not in ents:
            continue
        if info.get("turn"):
            line = ents[info["line_a"]]
            far = line.p2 if info["end_a"] == "p1" else line.p1
            # signed: a curve just made larger may already reach past the arc's start
            corners.append((info["line_a"], info["end_a"], None, None, corner,
                            math.dist(corner, far) - math.dist(arc.p_start, far), 0.0))
            continue
        trims = [math.hypot(p[0] - corner[0], p[1] - corner[1]) for p in (arc.p_start, arc.p_end)]
        corners.append((info["line_a"], info["end_a"], info["line_b"], info["end_b"], corner, *trims))
    return corners


def _length_add(corners) -> Dict[str, float]:
    add: Dict[str, float] = {}
    for la, _, lb, _, _, ta, tb in corners:
        add[la] = add.get(la, 0.0) + ta
        add[lb] = add.get(lb, 0.0) + tb
    return add


def _dims_hold(sketch, ents, values, corners=(), tol=1e-4) -> bool:
    """Do the dimensions hold for these solved coordinates? (used to accept redundant systems)"""
    def pos(eid, name):
        v = values[eid]
        if isinstance(ents[eid], SketchLine):
            return v[0] if name == "p1" else v[1]
        if isinstance(ents[eid], SketchSpline):
            return v[name]
        if isinstance(ents[eid], SketchArc):
            centre, start, end = v
            return centre if name == "center" else start if name == "p_start" else end
        if isinstance(ents[eid], SketchSlot):
            return v[0] if name == "center1" else v[1]
        if isinstance(ents[eid], SketchEllipse):
            return v[0] if name == "center" else v[1]
        if isinstance(ents[eid], SketchCircle):
            deg = circle_point_angle(name)
            if deg is not None:
                r = values.get(f"{eid}#r", ents[eid].radius)
                rad = math.radians(deg)
                return (v[0] + r * math.cos(rad), v[1] + r * math.sin(rad))
        return v                # a circle's centre or a point

    def line_vec(eid):
        (x1, y1), (x2, y2) = values[eid]
        return x2 - x1, y2 - y1

    add = _length_add(corners)
    for d in sketch.driving_dimensions:
        a = d.target_entity_id
        if a not in ents:
            continue
        if d.dim_type in ("DIAMETER", "RADIUS") and isinstance(ents[a], SketchArc):
            centre, start, _end = values[a]
            want = d.value / 2.0 if d.dim_type == "DIAMETER" else d.value
            if abs(math.hypot(start[0] - centre[0], start[1] - centre[1]) - want) > tol * max(1.0, want):
                return False
        elif isinstance(ents[a], SketchSlot) and d.dim_type in ("DIAMETER", "RADIUS", "LENGTH"):
            c1, c2, radius = values[a]
            got = math.dist(c1, c2) if d.dim_type == "LENGTH" else radius * (2.0 if d.dim_type == "DIAMETER" else 1.0)
            if abs(got - d.value) > tol * max(1.0, d.value):
                return False
        elif isinstance(ents[a], SketchEllipse) and d.dim_type in ("DIAMETER", "RADIUS", "LENGTH"):
            c, m, minor = values[a]
            got = 2.0 * math.dist(c, m) if d.dim_type == "LENGTH" else minor * (2.0 if d.dim_type == "DIAMETER" else 1.0)
            if abs(got - d.value) > tol * max(1.0, d.value):
                return False
        elif d.dim_type in ("DIAMETER", "RADIUS") and isinstance(ents[a], SketchCircle):
            radius = values.get(f"{a}#r", ents[a].radius)
            want = d.value / 2.0 if d.dim_type == "DIAMETER" else d.value
            if abs(radius - want) > tol * max(1.0, want):
                return False
        elif d.dim_type == "LENGTH" and isinstance(ents[a], SketchLine):
            x, y = line_vec(a)
            if abs(math.hypot(x, y) - d.value - add.get(a, 0.0)) > tol * max(1.0, d.value):
                return False
        elif d.dim_type == "ANGLE" and d.refs and d.refs[0] in ents and len(d.pts) == 2:
            u = line_vec(a) if d.pts[0] == "p1" else tuple(-c for c in line_vec(a))
            w = line_vec(d.refs[0]) if d.pts[1] == "p1" else tuple(-c for c in line_vec(d.refs[0]))
            nu, nw = math.hypot(*u), math.hypot(*w)
            if nu < 1e-9 or nw < 1e-9:
                return False
            ang = math.degrees(math.acos(max(-1.0, min(1.0, (u[0] * w[0] + u[1] * w[1]) / (nu * nw)))))
            if abs(ang - d.value) > 1e-3 * max(1.0, d.value):
                return False
        elif d.dim_type == "PT_LINE_DIST" and d.refs and d.pts:
            seg = ref_segment(d.refs[0])
            if seg is None and d.refs[0] in ents and isinstance(ents[d.refs[0]], SketchLine):
                seg = values[d.refs[0]]
            if seg is not None:
                P = pos(a, _pt_name(d.pts[0]))
                (x1, y1), (x2, y2) = seg
                L = math.hypot(x2 - x1, y2 - y1)
                if L > 1e-9:
                    dist = abs((P[0] - x1) * (y2 - y1) - (P[1] - y1) * (x2 - x1)) / L
                    want = _centre_distance(ents[a], d.pts[0], d.value) if isinstance(ents[a], SketchCircle) else d.value
                    if abs(dist - want) > tol * max(1.0, want) * 10:
                        return False
        elif d.dim_type in ("DISTANCE", "HORIZ_DIST", "VERT_DIST") and d.refs and d.refs[0] in ents and len(d.pts) == 2:
            pa, pb = pos(a, d.pts[0]), pos(d.refs[0], d.pts[1])
            dist = (math.hypot(pa[0] - pb[0], pa[1] - pb[1]) if d.dim_type == "DISTANCE"
                    else abs(pa[0] - pb[0]) if d.dim_type == "HORIZ_DIST" else abs(pa[1] - pb[1]))
            if abs(dist - d.value) > tol * max(1.0, d.value):
                return False
    return True


def _attempt(sketch, ents, fixed, use_dims, pinned=(), corners=(), skip_dims=()):
    ents = _solver_entities(sketch)

    spline_points = _spline_points(sketch)
    circle_pts = _circle_angle_points(sketch)
    sys_ = SolverSystem()
    wp = sys_.create_2d_base()
    pts: Dict[Tuple[str, str], object] = {}
    geo: Dict[str, object] = {}
    radii: Dict[str, object] = {}
    slot_circles: Dict[str, object] = {}    # a slot's radius lives on a circle round its first centre
    normal = None
    href = None
    sharp = {}
    for la, ea, lb, eb, corner, _, _ in corners:
        sharp[(la, ea)] = sharp[(lb, eb)] = corner

    def workplane_normal(ent):
        """The workplane normal as a constant (see the circle branch of build), made once."""
        nonlocal normal
        if normal is None:
            sys_.set_group(FIXED_GROUP)
            normal = sys_.add_normal_3d(1.0, 0.0, 0.0, 0.0)
            sys_.set_group(FREE_GROUP if ent.entity_id not in fixed else FIXED_GROUP)
        return normal

    def horiz_ref(ent):
        """Fixed +U reference line for 45-degree circle angle points, made once."""
        nonlocal href
        if href is None:
            sys_.set_group(FIXED_GROUP)
            o = sys_.add_point_2d(0.0, 0.0, wp)
            x1 = sys_.add_point_2d(10.0, 0.0, wp)
            href = sys_.add_line_2d(o, x1, wp)
            sys_.set_group(FREE_GROUP if ent.entity_id not in fixed else FIXED_GROUP)
        return href

    def build(ent):
        nonlocal normal
        if isinstance(ent, SketchLine):
            p1 = sharp.get((ent.entity_id, "p1"), ent.p1)
            p2 = sharp.get((ent.entity_id, "p2"), ent.p2)
            a = sys_.add_point_2d(p1[0], p1[1], wp)
            b = sys_.add_point_2d(p2[0], p2[1], wp)
            geo[ent.entity_id] = sys_.add_line_2d(a, b, wp)
            pts[(ent.entity_id, "p1")], pts[(ent.entity_id, "p2")] = a, b
        elif isinstance(ent, SketchSpline):
            for name in sorted(spline_points.get(ent.entity_id, ())):
                uv = point_of(ent, name)
                pts[(ent.entity_id, name)] = sys_.add_point_2d(uv[0], uv[1], wp)
        elif isinstance(ent, SketchPoint):
            pts[(ent.entity_id, "p")] = sys_.add_point_2d(ent.p[0], ent.p[1], wp)
        elif isinstance(ent, SketchSlot):
            a = sys_.add_point_2d(ent.center1[0], ent.center1[1], wp)
            b = sys_.add_point_2d(ent.center2[0], ent.center2[1], wp)
            geo[ent.entity_id] = sys_.add_line_2d(a, b, wp)          # the axis: line relations apply to it
            r = sys_.add_distance(float(ent.radius), wp)
            slot_circles[ent.entity_id] = sys_.add_circle(workplane_normal(ent), a, r, wp)
            pts[(ent.entity_id, "center1")], pts[(ent.entity_id, "center2")] = a, b
            radii[ent.entity_id] = r
        elif isinstance(ent, SketchEllipse):
            c = sys_.add_point_2d(ent.center[0], ent.center[1], wp)
            m = sys_.add_point_2d(ent.major_end[0], ent.major_end[1], wp)
            geo[ent.entity_id] = sys_.add_line_2d(c, m, wp)          # the major axis: line relations apply to it
            r = sys_.add_distance(float(ent.minor), wp)
            slot_circles[ent.entity_id] = sys_.add_circle(workplane_normal(ent), c, r, wp)
            pts[(ent.entity_id, "center")], pts[(ent.entity_id, "major_end")] = c, m
            radii[ent.entity_id] = r
        elif isinstance(ent, SketchArc):
            centre = ent.get_circle_params()[0]
            start, end, swapped = _arc_ends(ent)
            c = sys_.add_point_2d(centre[0], centre[1], wp)
            a = sys_.add_point_2d(start[0], start[1], wp)
            b = sys_.add_point_2d(end[0], end[1], wp)
            geo[ent.entity_id] = sys_.add_arc(workplane_normal(ent), c, a, b, wp)
            pts[(ent.entity_id, "center")] = c
            pts[(ent.entity_id, "p_end" if swapped else "p_start")] = a
            pts[(ent.entity_id, "p_start" if swapped else "p_end")] = b
        else:
            c = sys_.add_point_2d(ent.center[0], ent.center[1], wp)
            if normal is None:
                # the workplane normal is a constant: in the free group its quaternion counted as 3 extra
                # degrees of freedom, so a fully dimensioned sketch with a circle still said "under defined"
                sys_.set_group(FIXED_GROUP)
                normal = sys_.add_normal_3d(1.0, 0.0, 0.0, 0.0)
                sys_.set_group(FREE_GROUP if ent.entity_id not in fixed else FIXED_GROUP)
            r = sys_.add_distance(float(ent.radius), wp)
            geo[ent.entity_id] = sys_.add_circle(normal, c, r, wp)
            pts[(ent.entity_id, "center")] = c
            radii[ent.entity_id] = r
            for name in sorted(circle_pts.get(ent.entity_id, ())):
                pt = point_of(ent, name)
                q = sys_.add_point_2d(pt[0], pt[1], wp)
                if ent.entity_id not in fixed:
                    deg = circle_point_angle(name)
                    seg = sys_.add_line_2d(c, q, wp)
                    sys_.coincident(q, geo[ent.entity_id], wp)
                    if deg in (0, 180):
                        sys_.horizontal(seg, wp)
                    elif deg in (90, 270):
                        sys_.vertical(seg, wp)
                    else:
                        sys_.angle(horiz_ref(ent), seg, float(deg if deg <= 180 else 360 - deg), wp)
                pts[(ent.entity_id, name)] = q

    # Fixed entities live in an earlier group so the solver treats them as constants
    sys_.set_group(FIXED_GROUP)
    for eid, ent in ents.items():
        if eid in fixed:
            build(ent)
    sys_.set_group(FREE_GROUP)
    for eid, ent in ents.items():
        if eid not in fixed:
            build(ent)

    for eid, pname in pinned:
        handle = pts.get((eid, pname))
        if handle is not None and eid not in fixed:
            sys_.dragged(handle, wp)

    def line(eid):
        return geo[eid] if isinstance(ents.get(eid), (SketchLine, SketchSlot, SketchEllipse)) else None

    def circle(eid):
        return geo[eid] if isinstance(ents.get(eid), SketchCircle) else None

    def on_line(point, uv, line_id):
        """A point on a line, as a helper line from the line's farther end to the point, parallel to it.
        SolveSpace's own point-on-line slides a point that already lies on the line 1/64 mm along it (the line
        too); this cross-product form has no such residue. The farther end keeps the helper from being 0 long."""
        ent = ents[line_id]
        names = (("p1", "p2") if isinstance(ent, SketchLine) else ("center", "major_end") if isinstance(ent, SketchEllipse)
                 else ("center1", "center2"))
        ends = [point_of(ent, n) for n in names]
        far = names[0] if uv is None or math.dist(uv, ends[0]) >= math.dist(uv, ends[1]) else names[1]
        sys_.parallel(sys_.add_line_2d(pts[(line_id, far)], point, wp), geo[line_id], wp)

    def on_arc_circle(point, arc_id):
        """A point on a solved arc's circle (the binding has no point-on-arc): as far from the centre as its start."""
        centre = pts[(arc_id, "center")]
        sys_.equal(sys_.add_line_2d(centre, point, wp), sys_.add_line_2d(centre, pts[(arc_id, "p_start")], wp), wp)

    def round_(eid):
        """A circle or a solved arc (anything with a centre and a radius in the solver)."""
        e = ents.get(eid)
        return geo[eid] if isinstance(e, SketchCircle) or (isinstance(e, SketchArc) and eid in geo) else None

    def center_handle(line_ids):
        """Create an auxiliary solver point at the midpoint of a four-line loop's diagonal."""
        corners = []
        for eid in line_ids:
            ent = ents.get(eid)
            if not isinstance(ent, SketchLine):
                return None
            for name in ("p1", "p2"):
                uv = getattr(ent, name)
                handle = pts[(eid, name)]
                if not any(math.hypot(uv[0] - old[0][0], uv[1] - old[0][1]) < 1e-5 for old in corners):
                    corners.append((uv, handle))
        if len(corners) != 4:
            return None
        a, b = max(((a, b) for i, a in enumerate(corners) for b in corners[i + 1:]),
                   key=lambda pair: math.hypot(pair[0][0][0] - pair[1][0][0], pair[0][0][1] - pair[1][0][1]))
        center = (sum(pt[0][0] for pt in corners) / 4.0, sum(pt[0][1] for pt in corners) / 4.0)
        center_point = sys_.add_point_2d(center[0], center[1], wp)
        diagonal = sys_.add_line_2d(a[1], b[1], wp)
        sys_.midpoint(center_point, diagonal, wp)
        return center_point, center

    arcs = {e.entity_id: e for e in sketch.entities if isinstance(e, SketchArc)}
    arc_handles: Dict[str, Optional[dict]] = {}

    def arc_handle(eid):
        """A 3-point arc is not solved: it is held where it is (centre, radius and end points as constants), so a
        line end can be put on it (#221) and follows the arc the next time the sketch is solved."""
        if eid not in arc_handles:
            params = arcs[eid].get_circle_params()
            if params is None:
                arc_handles[eid] = None
            else:
                arc = arcs[eid]
                sys_.set_group(FIXED_GROUP)
                arc_handles[eid] = {"center": sys_.add_point_2d(params[0][0], params[0][1], wp), "r": params[1],
                                    "p_start": sys_.add_point_2d(arc.p_start[0], arc.p_start[1], wp),
                                    "p_end": sys_.add_point_2d(arc.p_end[0], arc.p_end[1], wp)}
                sys_.set_group(FREE_GROUP)
        return arc_handles[eid]

    origin = None

    def origin_point():
        """The sketch's origin as a constant, made once."""
        nonlocal origin
        if origin is None:
            sys_.set_group(FIXED_GROUP)
            origin = sys_.add_point_2d(0.0, 0.0, wp)
            sys_.set_group(FREE_GROUP)
        return origin

    owners = []        # (solver constraints before it, entity ids): tells which elements a failure involves
    for c in sketch.constraints:
        owners.append((sys_.cons_len(), list(c.refs)))
        if c.ctype in ("POINT_ON_CIRCLE", "ARC_END") and len(c.refs) == 2 and c.pts and any(r in arcs for r in c.refs):
            arc_id, line_id = (c.refs[0], c.refs[1]) if c.ctype == "POINT_ON_CIRCLE" else (c.refs[1], c.refs[0])
            if arc_id in geo and isinstance(ents.get(line_id), SketchLine) and not (arc_id in fixed and line_id in fixed):
                point = pts[(line_id, c.pts[0])]           # a solved arc: both may move to meet
                if c.ctype == "POINT_ON_CIRCLE":
                    on_arc_circle(point, arc_id)
                elif len(c.pts) == 2 and c.pts[1] in ("p_start", "p_end"):
                    sys_.coincident(point, pts[(arc_id, c.pts[1])], wp)
                continue
            handle = arc_handle(arc_id) if arc_id in arcs else None
            if handle is None or not isinstance(ents.get(line_id), SketchLine) or line_id in fixed:
                continue
            point = pts[(line_id, c.pts[0])]
            if c.ctype == "POINT_ON_CIRCLE":
                sys_.distance(point, handle["center"], handle["r"], wp)
            elif len(c.pts) == 2 and c.pts[1] in ("p_start", "p_end"):
                sys_.coincident(point, handle[c.pts[1]], wp)
            continue
        if any(r not in ents for r in c.refs):
            continue  # references an entity the solver does not handle (e.g. rectangle)
        if c.ctype == "FIX" or all(r in fixed for r in c.refs):
            continue  # nothing free to solve for
        a = c.refs[0]
        b = c.refs[1] if len(c.refs) > 1 else None
        t = c.ctype
        if t == "HORIZONTAL" and line(a):
            sys_.horizontal(geo[a], wp)
        elif t == "VERTICAL" and line(a):
            sys_.vertical(geo[a], wp)
        elif t == "PARALLEL" and line(a) and line(b):
            sys_.parallel(geo[a], geo[b], wp)
        elif t == "PERPENDICULAR" and line(a) and line(b):
            sys_.perpendicular(geo[a], geo[b], wp)
        elif t == "EQUAL" and b and ((line(a) and line(b)) or (round_(a) and round_(b))):
            sys_.equal(geo[a], geo[b], wp)
        elif t == "CONCENTRIC" and b and all(round_(e) or isinstance(ents.get(e), SketchEllipse) for e in (a, b)):
            sys_.coincident(pts[(a, "center")], pts[(b, "center")], wp)
        elif t == "COINCIDENT" and b and len(c.pts) == 2:
            sys_.coincident(pts[(a, c.pts[0])], pts[(b, c.pts[1])], wp)
        elif t == "POINT_ON_CIRCLE" and round_(a) and b and c.pts and (b, c.pts[0]) in pts:
            if circle(a):
                sys_.coincident(pts[(b, c.pts[0])], geo[a], wp)
            else:
                on_arc_circle(pts[(b, c.pts[0])], a)
        elif t == "TANGENT" and b:
            _tangent(sys_, wp, ents, pts, geo, a, b)
        elif t == "POINT_ON_LINE" and b and line(b) and c.pts and (a, c.pts[0]) in pts:
            on_line(pts[(a, c.pts[0])], point_of(ents[a], c.pts[0]), b)
        elif t == "MIDPOINT" and b and line(b) and c.pts and (a, c.pts[0]) in pts:
            sys_.midpoint(pts[(a, c.pts[0])], geo[b], wp)
        elif t == "SYMMETRIC" and len(c.refs) == 3 and len(c.pts) == 2 and line(c.refs[2]) and b \
                and (a, c.pts[0]) in pts and (b, c.pts[1]) in pts:
            sys_.symmetric(pts[(a, c.pts[0])], pts[(b, c.pts[1])], geo[c.refs[2]], wp)
        elif t == "ORIGIN" and c.pts and (a, c.pts[0]) in pts:
            sys_.coincident(pts[(a, c.pts[0])], origin_point(), wp)
        elif t in ("ON_U_AXIS", "ON_V_AXIS") and c.pts and (a, c.pts[0]) in pts:
            to_origin = sys_.add_line_2d(origin_point(), pts[(a, c.pts[0])], wp)
            (sys_.horizontal if t == "ON_U_AXIS" else sys_.vertical)(to_origin, wp)
        elif t == "CENTERED" and len(c.refs) in (2, 3) and len(c.pts) == len(c.refs) \
                and all(k in pts for k in zip(c.refs, c.pts)):
            target = pts[(c.refs[2], c.pts[2])] if len(c.refs) == 3 else origin_point()
            sys_.midpoint(target, sys_.add_line_2d(pts[(a, c.pts[0])], pts[(b, c.pts[1])], wp), wp)
        elif t == "CENTER" and len(c.refs) == 8:
            center_a = center_handle(c.refs[:4])
            center_b = center_handle(c.refs[4:])
            if center_a is not None and center_b is not None:
                reference_point, reference_uv = center_a
                target_point, _target_uv = center_b
                sys_.set_group(FIXED_GROUP)
                anchor = sys_.add_point_2d(reference_uv[0], reference_uv[1], wp)
                axis_start = sys_.add_point_2d(reference_uv[0], reference_uv[1] - 1.0, wp)
                axis_end = sys_.add_point_2d(reference_uv[0], reference_uv[1] + 1.0, wp)
                vertical_axis = sys_.add_line_2d(axis_start, axis_end, wp)
                sys_.set_group(FREE_GROUP)
                sys_.coincident(reference_point, anchor, wp)
                # Keep only the horizontal centre alignment. The target may move vertically
                # and can be positioned with the normal distance dimension between its edges.
                sys_.coincident(target_point, vertical_axis, wp)

    for la, ea, lb, eb, _, _, _ in corners:
        # a fixed side already holds the corner: joining to it would make e.g. the opposite size dimension redundant
        if lb is not None and la not in fixed and lb not in fixed:
            sys_.coincident(pts[(la, ea)], pts[(lb, eb)], wp)

    ref_lines: Dict[str, object] = {}  # fixed face edges used by dimensions, created on demand
    add = _length_add(corners)

    # Dimensions that belong to solver entities
    for d in (sketch.driving_dimensions if use_dims else []):
        owners.append((sys_.cons_len(), [d.target_entity_id] + list(d.refs)))
        if d.dim_id in skip_dims:
            continue
        ent = ents.get(d.target_entity_id)
        if d.dim_type in SOLVER_DIM_TYPES:
            _add_multi_dimension(sys_, wp, ents, pts, geo, fixed, d, ref_lines)
            continue
        if ent is None or ent.entity_id in fixed:
            continue
        if isinstance(ent, SketchSlot) and d.dim_type in ("LENGTH", "DIAMETER", "RADIUS"):
            if d.dim_type == "LENGTH":
                sys_.distance(pts[(ent.entity_id, "center1")], pts[(ent.entity_id, "center2")], float(d.value), wp)
            else:
                sys_.diameter(slot_circles[ent.entity_id], float(d.value) * (1.0 if d.dim_type == "DIAMETER" else 2.0))
        elif isinstance(ent, SketchEllipse) and d.dim_type in ("LENGTH", "DIAMETER", "RADIUS"):
            if d.dim_type == "LENGTH":
                sys_.distance(pts[(ent.entity_id, "center")], pts[(ent.entity_id, "major_end")], float(d.value) / 2.0, wp)
            else:
                sys_.diameter(slot_circles[ent.entity_id], float(d.value) * (1.0 if d.dim_type == "DIAMETER" else 2.0))
        elif d.dim_type == "LENGTH" and isinstance(ent, SketchLine):
            sys_.distance(pts[(ent.entity_id, "p1")], pts[(ent.entity_id, "p2")],
                          float(d.value) + add.get(ent.entity_id, 0.0), wp)
        elif d.dim_type == "DIAMETER" and (isinstance(ent, SketchCircle) or ent.entity_id in geo and isinstance(ent, SketchArc)):
            sys_.diameter(geo[ent.entity_id], float(d.value))
        elif d.dim_type == "RADIUS" and (isinstance(ent, SketchCircle) or ent.entity_id in geo and isinstance(ent, SketchArc)):
            sys_.diameter(geo[ent.entity_id], float(d.value) * 2.0)

    flag = sys_.solve()
    if flag != 0:
        failed = sys_.failures()
        sketch.conflict_ids = _conflicting_entities(failed, owners, ents)
        return None, "Conflicting or unsolvable constraints" + (f" ({len(failed)} involved)" if failed else "")

    # Reject solutions that collapse geometry (e.g. a line forced both horizontal and vertical)
    for eid, ent in ents.items():
        if eid in fixed:
            continue
        if isinstance(ent, SketchLine):
            p1, p2 = _xy(sys_, pts[(eid, "p1")]), _xy(sys_, pts[(eid, "p2")])
            if math.hypot(p1[0] - p2[0], p1[1] - p2[1]) < 1e-3:
                sketch.conflict_ids = {eid}
                return None, "Constraints would collapse a line to a point"
        elif isinstance(ent, SketchEllipse):
            c, m = _xy(sys_, pts[(eid, "center")]), _xy(sys_, pts[(eid, "major_end")])
            if math.dist(c, m) < 1e-3 or abs(float(sys_.params(radii[eid].params)[0])) < 1e-3:
                sketch.conflict_ids = {eid}
                return None, "Constraints would collapse an ellipse"

    values = {"#free": _free_entities(sys_, ents, fixed, pts, radii)}
    for eid, ent in ents.items():
        if isinstance(ent, SketchLine):
            values[eid] = (_xy(sys_, pts[(eid, "p1")]), _xy(sys_, pts[(eid, "p2")]))
        elif isinstance(ent, SketchSpline):
            values[eid] = {name: _xy(sys_, pts[(eid, name)]) for name in spline_points.get(eid, ())}
        elif isinstance(ent, SketchArc):
            values[eid] = (_xy(sys_, pts[(eid, "center")]), _xy(sys_, pts[(eid, "p_start")]), _xy(sys_, pts[(eid, "p_end")]))
        elif isinstance(ent, SketchPoint):
            values[eid] = _xy(sys_, pts[(eid, "p")])
        elif isinstance(ent, SketchSlot):
            values[eid] = (_xy(sys_, pts[(eid, "center1")]), _xy(sys_, pts[(eid, "center2")]),
                           float(sys_.params(radii[eid].params)[0]))
        elif isinstance(ent, SketchEllipse):
            values[eid] = (_xy(sys_, pts[(eid, "center")]), _xy(sys_, pts[(eid, "major_end")]),
                           float(sys_.params(radii[eid].params)[0]))
        else:
            values[eid] = _xy(sys_, pts[(eid, "center")])
            solved_r = float(sys_.params(radii[eid].params)[0])
            if getattr(ent, "group", None) or abs(solved_r - float(ent.radius)) > 1e-6:
                values[f"{eid}#r"] = solved_r
    return (values, int(sys_.dof())), ""



def _conflicting_entities(failed, owners, ents) -> set:
    """Solver constraint handles that failed -> the sketch elements of the constraints/dimensions behind them."""
    out = set()
    for h in failed or ():
        owner = None
        for start, ids in owners:
            if start < h:
                owner = ids
            else:
                break
        if owner:
            out |= {i for i in owner if i in ents}
    return out


def entity_defined(sketch, ent) -> bool:
    """True when this entity is fully defined by the last solve (drawn black, SolidWorks style)."""
    free = getattr(sketch, "free_ids", None)
    solved = getattr(sketch, "solved_ids", None) or set()
    if free is None or sketch.dof is None:
        return sketch.dof == 0
    if _solved_kind(ent):     # drawn after the last solve: not known to be defined yet
        return ent.entity_id in solved and ent.entity_id not in free
    if sketch.dof == 0:
        return True
    info = getattr(ent, "fillet_info", None)
    if isinstance(info, dict) and info.get("line_a") and info.get("line_b"):   # a rounded corner follows its lines
        lines = [sketch.get_entity(info["line_a"]), sketch.get_entity(info["line_b"])]
        return all(isinstance(l, SUPPORTED) and l.entity_id not in free for l in lines)
    return False


def _free_entities(sys_, ents, fixed, pts, radii, step=1e-2, tries=2) -> set:
    """Entities that can still move (SolidWorks: blue = under defined, black = fully defined).

    Every free parameter is nudged at once, by a random amount, in a copy of the solved system,
    which is then solved again. A parameter the constraints pin down has only one value nearby
    and springs back exactly; a free one keeps part of its nudge (the solver takes the smallest
    correction, so a random nudge leaves some of it in every free direction)."""
    if sys_.dof() == 0:
        return set()
    import random
    rnd = random.Random(221)
    handles = [(eid, h) for (eid, _name), h in pts.items() if eid not in fixed]
    handles += [(eid, h) for eid, h in radii.items() if eid not in fixed]
    base = [list(sys_.params(h.params)) for _eid, h in handles]
    free = set()
    for _ in range(tries):
        probe = sys_.copy()
        for (eid, h), vals in zip(handles, base):
            probe.set_params(h.params, [v + step * rnd.uniform(0.3, 1.0) * rnd.choice((-1, 1)) for v in vals])
        if probe.solve() != 0:
            return {eid for eid, _h in handles}       # cannot tell: leave everything blue
        for (eid, h), vals in zip(handles, base):
            if eid not in free and any(abs(float(a) - b) > 1e-6 for a, b in zip(probe.params(h.params), vals)):
                free.add(eid)
    return free & set(ents)


def _side_sign(p, a, b) -> float:
    """SolveSpace's point-to-line distance is signed: positive when the point is to the right of
    a -> b. Using the point's current side keeps it from jumping across the line."""
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    return 1.0 if cross <= 0 else -1.0


def _centre_distance(ent, pt_name: str, value: float) -> float:
    """Distance to hold between a circle's centre and a line when the dimension is measured to the
    circle's near/far edge (the radius is read at solve time, so diameter changes carry through)."""
    if pt_name == "edge_near":
        return max(0.0, value + ent.radius)
    if pt_name == "edge_far":
        return max(0.0, value - ent.radius)
    return value


def _pt_name(pt_name: str) -> str:
    return "center" if pt_name in EDGE_PTS else pt_name


def _add_multi_dimension(sys_, wp, ents, pts, geo, fixed, d, ref_lines) -> None:
    """Angle and distance dimensions between two entities (or an entity and a line)."""
    a = d.target_entity_id
    others = list(d.refs)
    edge_refs = [o for o in others if ref_segment(o) is not None]
    others_ents = [o for o in others if o not in edge_refs]
    if a not in ents or any(o not in ents for o in others_ents):
        return
    value = float(d.value)

    if edge_refs:  # distance from a point to a fixed face edge
        if d.dim_type != "PT_LINE_DIST" or not d.pts or (a, _pt_name(d.pts[0])) not in pts:
            return
        key = edge_refs[0]
        if key not in ref_lines:
            (x1, y1), (x2, y2) = ref_segment(key)
            sys_.set_group(FIXED_GROUP)  # constants for the solver
            p1, p2 = sys_.add_point_2d(x1, y1, wp), sys_.add_point_2d(x2, y2, wp)
            ref_lines[key] = sys_.add_line_2d(p1, p2, wp)
            sys_.set_group(FREE_GROUP)
        (x1, y1), (x2, y2) = ref_segment(key)
        sign = _side_sign(point_of(ents[a], _pt_name(d.pts[0])), (x1, y1), (x2, y2))
        sys_.distance(pts[(a, _pt_name(d.pts[0]))], ref_lines[key], sign * _centre_distance(ents[a], d.pts[0], value), wp)
        return

    if d.dim_type == "ANGLE":
        b = others[0]
        if not (isinstance(ents[a], SketchLine) and isinstance(ents[b], SketchLine)) or len(d.pts) < 2:
            return
        # value is the angle between the arms at the vertex; SolveSpace measures between the
        # line vectors p1->p2, so a line whose vertex end is p2 is reversed (180 - angle).
        flip = (d.pts[0] == "p2") != (d.pts[1] == "p2")
        sys_.angle(geo[a], geo[b], 180.0 - value if flip else value, wp)
        return

    if d.dim_type == "PT_LINE_DIST":
        line_id = others[0]
        if isinstance(ents[line_id], SketchLine) and d.pts and (a, _pt_name(d.pts[0])) in pts:
            ln = ents[line_id]
            sign = _side_sign(point_of(ents[a], _pt_name(d.pts[0])), ln.p1, ln.p2)
            sys_.distance(pts[(a, _pt_name(d.pts[0]))], geo[line_id], sign * _centre_distance(ents[a], d.pts[0], value), wp)
        return

    b = others[0]
    if len(d.pts) < 2 or (a, d.pts[0]) not in pts or (b, d.pts[1]) not in pts:
        return
    pa, pb = pts[(a, d.pts[0])], pts[(b, d.pts[1])]
    if d.dim_type == "DISTANCE":
        sys_.distance(pa, pb, value, wp)
        return
    # Horizontal / vertical distance: measure to a helper point sharing one coordinate with B
    ax, ay = point_of(ents[a], d.pts[0])
    bx, by = point_of(ents[b], d.pts[1])
    horizontal = d.dim_type == "HORIZ_DIST"
    helper = sys_.add_point_2d(bx if horizontal else ax, ay if horizontal else by, wp)
    l_a = sys_.add_line_2d(pa, helper, wp)
    l_b = sys_.add_line_2d(pb, helper, wp)
    if horizontal:
        sys_.horizontal(l_a, wp)
        sys_.vertical(l_b, wp)
    else:
        sys_.vertical(l_a, wp)
        sys_.horizontal(l_b, wp)
    sys_.distance(pa, helper, value, wp)


def _xy(sys_, handle) -> Tuple[float, float]:
    p = sys_.params(handle.params)
    return float(p[0]), float(p[1])


def _tangent(sys_, wp, ents, pts, geo, a, b):
    """Line-circle: centre-to-line distance = radius. Circle-circle: centre distance = r1 +/- r2
    (the radius is held by the circle's diameter dimension, so the current value is used)."""
    ea, eb = ents[a], ents[b]
    ea, eb = _as_round(ea), _as_round(eb)            # a solved arc is tangent like its circle
    if isinstance(ea, SketchCircle) and isinstance(eb, SketchLine):
        ea, eb, a, b = eb, ea, b, a
    if isinstance(ea, SketchLine) and isinstance(eb, SketchCircle):
        sign = _side_sign(eb.center, ea.p1, ea.p2)
        sys_.distance(pts[(b, "center")], geo[a], sign * float(eb.radius), wp)
    elif isinstance(ea, SketchCircle) and isinstance(eb, SketchCircle):
        d = math.hypot(ea.center[0] - eb.center[0], ea.center[1] - eb.center[1])
        inner = d < max(ea.radius, eb.radius) - 1e-6
        value = abs(ea.radius - eb.radius) if inner else ea.radius + eb.radius
        sys_.distance(pts[(a, "center")], pts[(b, "center")], float(value), wp)


def _as_round(ent):
    """A solved arc as the circle it lies on (centre and current radius), for the tangent rules; others as they are."""
    if solver_arc(ent):
        centre, r = ent.get_circle_params()[:2]
        return SketchCircle(ent.entity_id, centre, r)
    return ent


def _foot_inside(p, line) -> Optional[Tuple[float, float]]:
    """(distance from p to the line, position along it 0..1) when p's foot falls strictly inside the segment."""
    dx, dy = line.p2[0] - line.p1[0], line.p2[1] - line.p1[1]
    length2 = dx * dx + dy * dy
    if length2 < 1e-18:
        return None
    t = ((p[0] - line.p1[0]) * dx + (p[1] - line.p1[1]) * dy) / length2
    if not 1e-6 < t < 1 - 1e-6:
        return None
    return abs((p[0] - line.p1[0]) * dy - (p[1] - line.p1[1]) * dx) / math.sqrt(length2), t


def point_on_line_at(p, line, tol: float) -> bool:
    """p lies on the inside of the segment (not at an end), within tol."""
    foot = _foot_inside(p, line)
    return foot is not None and foot[0] <= tol and min(foot[1], 1 - foot[1]) * math.dist(line.p1, line.p2) > tol


def coincident_spec(a, b):
    """(ctype, refs, pts) for Coincident on two lines, as Fusion: the end point nearest the other line goes onto it.
    When an end of one line is closer to the inside of the other line (at any angle) than to any of its ends, it lies
    on that line (POINT_ON_LINE); otherwise the two nearest end points are joined (COINCIDENT)."""
    ends = min(((pa, pb) for pa in ("p1", "p2") for pb in ("p1", "p2")),
               key=lambda t: math.dist(getattr(a, t[0]), getattr(b, t[1])))
    best = ("COINCIDENT", [a.entity_id, b.entity_id], list(ends))
    best_d = math.dist(getattr(a, ends[0]), getattr(b, ends[1]))
    for x, y in ((a, b), (b, a)):
        for name in ("p1", "p2"):
            foot = _foot_inside(getattr(x, name), y)
            if foot is not None and foot[0] < best_d - 1e-9:
                best, best_d = ("POINT_ON_LINE", [x.entity_id, y.entity_id], [name]), foot[0]
    return best


def curve_relation(sketch, line, pname, rel_tol=0.02):
    """Auto relation for a line end drawn onto a circle or arc (the snap puts it on the drawn polygon,
    so a few percent of the radius counts as on it): circle/arc edge, circle centre or arc end."""
    p = getattr(line, pname)
    eid = line.entity_id
    for ent in sketch.entities:
        if ent is line or getattr(ent, "projected", False):
            continue
        if isinstance(ent, SketchCircle):
            d = math.hypot(p[0] - ent.center[0], p[1] - ent.center[1])
            if d < 1e-6:
                return ("COINCIDENT", [eid, ent.entity_id], [pname, "center"])
            if abs(d - ent.radius) <= rel_tol * ent.radius + 1e-6:
                return ("POINT_ON_CIRCLE", [ent.entity_id, eid], [pname])
        elif isinstance(ent, SketchArc):
            for end in ("p_start", "p_end"):
                q = getattr(ent, end)
                if math.hypot(p[0] - q[0], p[1] - q[1]) < 1e-6:
                    return ("ARC_END", [eid, ent.entity_id], [pname, end])
            params = ent.get_circle_params()
            if params is None:
                continue
            center, r, _a1, _a3, ccw = params
            d = math.hypot(p[0] - center[0], p[1] - center[1])
            if abs(d - r) <= rel_tol * r + 1e-6 and _on_arc_span(p, center, ent.p_start, ent.p_end, ccw):
                return ("POINT_ON_CIRCLE", [ent.entity_id, eid], [pname])
    return None


def _on_arc_span(p, center, start, end, ccw) -> bool:
    """p's direction from the arc's centre lies within the arc's sweep."""
    t = math.atan2(p[1] - center[1], p[0] - center[0]) % (2 * math.pi)
    if ccw:
        return (t - start) % (2 * math.pi) <= (end - start) % (2 * math.pi)
    return (start - t) % (2 * math.pi) <= (start - end) % (2 * math.pi)


def coincident_curve_spec(line, curve):
    """(ctype, refs, pts) for Coincident on a line and a circle or arc (#221), as Fusion: the line end nearest the curve
    goes onto it (POINT_ON_CIRCLE). On a circle an end nearer the centre than the curve goes to the centre; on an arc an
    end beside the arc's sweep joins the nearest arc end (ARC_END). An arc stays where it is; the line moves."""
    best = None
    if isinstance(curve, SketchCircle):
        for name in ("p1", "p2"):
            p = getattr(line, name)
            to_center = math.dist(p, curve.center)
            options = [(abs(to_center - curve.radius), ("POINT_ON_CIRCLE", [curve.entity_id, line.entity_id], [name])),
                       (to_center, ("COINCIDENT", [line.entity_id, curve.entity_id], [name, "center"]))]
            for d, spec in options:
                if best is None or d < best[0] - 1e-9:
                    best = (d, spec)
        return best[1]
    params = curve.get_circle_params()
    if params is None:
        return None
    center, radius, start, end, ccw = params
    for name in ("p1", "p2"):
        p = getattr(line, name)
        if _on_arc_span(p, center, start, end, ccw):
            options = [(abs(math.dist(p, center) - radius), ("POINT_ON_CIRCLE", [curve.entity_id, line.entity_id], [name]))]
        else:
            options = [(math.dist(p, getattr(curve, end_name)), ("ARC_END", [line.entity_id, curve.entity_id], [name, end_name]))
                       for end_name in ("p_start", "p_end")]
        for d, spec in options:
            if best is None or d < best[0] - 1e-9:
                best = (d, spec)
    return best[1]


def midpoint_spec(lines, circles):
    """(ctype, refs, pts) for a Midpoint constraint from two selected elements: a circle's centre, or the end of one
    line nearest the other line's middle, goes to the middle of the other line (Fusion: point + line)."""
    if circles:
        return ("MIDPOINT", [circles[0].entity_id, lines[0].entity_id], ["center"])
    best = None
    for a, b in ((lines[0], lines[1]), (lines[1], lines[0])):
        mid = ((b.p1[0] + b.p2[0]) / 2.0, (b.p1[1] + b.p2[1]) / 2.0)
        for name in ("p1", "p2"):
            p = getattr(a, name)
            d = math.hypot(p[0] - mid[0], p[1] - mid[1])
            if best is None or d < best[0]:
                best = (d, a, b, name)
    _, a, b, name = best
    return ("MIDPOINT", [a.entity_id, b.entity_id], [name])


def _across(axis, b, c) -> Optional[float]:
    """How far the mirror of b's middle is from c's middle, or None when b and c do not lie on opposite sides of axis."""
    ax, ay = axis.p2[0] - axis.p1[0], axis.p2[1] - axis.p1[1]
    length = math.hypot(ax, ay)
    if length == 0.0:
        return None

    def side(p):
        return (ax * (p[1] - axis.p1[1]) - ay * (p[0] - axis.p1[0])) / length

    mb = ((b.p1[0] + b.p2[0]) / 2.0, (b.p1[1] + b.p2[1]) / 2.0)
    mc = ((c.p1[0] + c.p2[0]) / 2.0, (c.p1[1] + c.p2[1]) / 2.0)
    if side(mb) * side(mc) >= 0.0:
        return None
    dx, dy = mc[0] - mb[0], mc[1] - mb[1]
    gap = math.hypot(dx, dy)
    return abs(ax * dx + ay * dy) / (length * gap) if gap else 0.0


def symmetric_spec(lines, circles, axis_id=None):
    """(ctype, refs, pts) for a Symmetric constraint: two circles (their centres) or two lines (their nearest end
    points) mirrored across the third selected line. The mirror line is the one that puts the other two on opposite
    sides and most square to them. Returns None when no line fits that description."""
    if circles:
        if len(circles) != 2 or len(lines) != 1:
            return None
        return ("SYMMETRIC", [circles[0].entity_id, circles[1].entity_id, lines[0].entity_id], ["center", "center"])
    if len(lines) != 3:
        return None
    best = None
    axes = [line for line in lines if line.entity_id == axis_id] if axis_id else lines
    for axis in axes:
        b, c = [l for l in lines if l is not axis]
        dev = _across(axis, b, c)
        if dev is not None and (best is None or dev < best[0]):
            best = (dev, axis, b, c)
    if best is None:
        return None
    _, axis, b, c = best
    pa, pb = min(((x, y) for x in ("p1", "p2") for y in ("p1", "p2")),
                 key=lambda t: math.hypot(getattr(b, t[0])[0] - getattr(c, t[1])[0],
                                          getattr(b, t[0])[1] - getattr(c, t[1])[1]))
    return ("SYMMETRIC", [b.entity_id, c.entity_id, axis.entity_id], [pa, pb])


CURVE_JOIN_TOL = 1e-6        # mm: a snapped end/centre lies exactly on what it was snapped to
TANGENT_SIN_TOL = 1e-3       # sin of the angle under which an arc leaving a line's end counts as tangent


def curve_auto_relations(sketch, curve) -> list:
    """Relations for an arc or circle just drawn, like those a line gets (SolidWorks/Fusion inference):
    an arc end on a line end -> ARC_END (+ TANGENT when it leaves the line smoothly), an arc end on another arc's
    end -> COINCIDENT, a centre on a line end -> COINCIDENT, a centre on another circle's/arc's centre ->
    CONCENTRIC. Only solved arcs (not fillet or projected ones) take part."""
    specs = []
    cid = curve.entity_id
    near = lambda a, b: a is not None and b is not None and math.hypot(a[0] - b[0], a[1] - b[1]) < CURVE_JOIN_TOL
    others = [e for e in sketch.entities if e is not curve]
    if isinstance(curve, SketchArc):
        if not solver_arc(curve):
            return []
        centre = curve.get_circle_params()[0]
        tangent_done = set()
        for end in ("p_start", "p_end"):
            p = getattr(curve, end)
            for other in others:
                if isinstance(other, SketchLine):
                    hit = next((n for n in ("p1", "p2") if near(p, getattr(other, n))), None)
                    if hit is None:
                        continue
                    specs.append(("ARC_END", [other.entity_id, cid], [hit, end]))
                    far = other.p2 if hit == "p1" else other.p1
                    radial = (p[0] - centre[0], p[1] - centre[1])
                    along = (p[0] - far[0], p[1] - far[1])
                    lr, la = math.hypot(*radial), math.hypot(*along)
                    if (lr > 1e-9 and la > 1e-9 and other.entity_id not in tangent_done
                            and abs(radial[0] * along[0] + radial[1] * along[1]) / (lr * la) < TANGENT_SIN_TOL):
                        specs.append(("TANGENT", [other.entity_id, cid], []))
                        tangent_done.add(other.entity_id)
                    break
                if solver_arc(other):
                    hit = next((n for n in ("p_start", "p_end") if near(p, getattr(other, n))), None)
                    if hit is not None:
                        specs.append(("COINCIDENT", [cid, other.entity_id], [end, hit]))
                        break
    else:
        centre = getattr(curve, "center", None)
    for other in others:
        if isinstance(other, SketchLine):
            hit = next((n for n in ("p1", "p2") if near(centre, getattr(other, n))), None)
            if hit is not None:
                specs.append(("COINCIDENT", [other.entity_id, cid], [hit, "center"]))
                break
        elif isinstance(other, SketchCircle) or solver_arc(other):
            if near(centre, point_of(other, "center")):
                specs.append(("CONCENTRIC", [cid, other.entity_id], []))
                break
    return specs


def point_auto_relations(sketch, point) -> list:
    """Relations for a point just placed: on a line end, circle/arc centre or arc end it is joined to it; on the
    inside of a line it stays on it; on a circle it stays on it."""
    p = point.p
    pid = point.entity_id
    near = lambda q: q is not None and math.hypot(p[0] - q[0], p[1] - q[1]) < CURVE_JOIN_TOL
    for other in sketch.entities:
        if other is point:
            continue
        for name in point_names(other) if not isinstance(other, SketchPoint) else ():
            if near(point_of(other, name)):
                return [("COINCIDENT", [pid, other.entity_id], ["p", name])]
    for other in sketch.entities:
        if isinstance(other, SketchLine) and not getattr(other, "projected", False) and point_on_line_at(p, other, 1e-5):
            return [("POINT_ON_LINE", [pid, other.entity_id], ["p"])]
        if isinstance(other, SketchCircle) and abs(math.hypot(p[0] - other.center[0], p[1] - other.center[1]) - other.radius) < 1e-5:
            return [("POINT_ON_CIRCLE", [other.entity_id, pid], ["p"])]
    return []


HOLD_TOL = 1e-5


def relation_holds(sketch, ctype: str, refs, pts) -> bool:
    """Does a relation actually hold in the sketch as it stands? The solver skips relations whose elements are
    all held (Fix), so one added between fixed elements was accepted without being true. Unknown kinds: True."""
    ents = [sketch.get_entity(r) for r in refs]
    if any(e is None for e in ents):
        return True

    def vec(line):
        return line.p2[0] - line.p1[0], line.p2[1] - line.p1[1]

    def unit(v):
        n = math.hypot(*v)
        return (v[0] / n, v[1] / n) if n > 1e-12 else (0.0, 0.0)

    a = ents[0]
    b = ents[1] if len(ents) > 1 else None
    if ctype in ORIGIN_RELATIONS:
        at = []
        for ent, name in zip(ents, pts):
            corner = next((sketch.sharp_corner(arc) for arc in sketch.entities
                           for info in [getattr(arc, "fillet_info", None) or {}]
                           if (ent.entity_id, name) in ((info.get("line_a"), info.get("end_a")),
                                                        (info.get("line_b"), info.get("end_b")))), None)
            at.append(corner if corner is not None else point_of(ent, name))     # a rounded corner: where its sides meet
        if any(p is None for p in at):
            return True
        if ctype == "CENTERED":
            goal = at[2] if len(at) > 2 else (0.0, 0.0)
            return math.dist(((at[0][0] + at[1][0]) / 2.0, (at[0][1] + at[1][1]) / 2.0), goal) < HOLD_TOL * 10
        u, v = at[0]
        return {"ORIGIN": math.hypot(u, v), "ON_U_AXIS": abs(v), "ON_V_AXIS": abs(u)}[ctype] < HOLD_TOL * 10
    if ctype in ("HORIZONTAL", "VERTICAL") and isinstance(a, SketchLine):
        dx, dy = unit(vec(a))
        return abs(dy if ctype == "HORIZONTAL" else dx) < HOLD_TOL
    if ctype in ("PARALLEL", "PERPENDICULAR") and isinstance(a, SketchLine) and isinstance(b, SketchLine):
        ua, ub = unit(vec(a)), unit(vec(b))
        cross, dot = ua[0] * ub[1] - ua[1] * ub[0], ua[0] * ub[0] + ua[1] * ub[1]
        return abs(cross if ctype == "PARALLEL" else dot) < HOLD_TOL
    if ctype == "COINCIDENT" and b is not None and len(pts) == 2:
        pa, pb = point_of(a, pts[0]), point_of(b, pts[1])
        return pa is None or pb is None or math.dist(pa, pb) < HOLD_TOL * 10
    if ctype == "EQUAL" and b is not None:
        if isinstance(a, SketchLine) and isinstance(b, SketchLine):
            return abs(math.hypot(*vec(a)) - math.hypot(*vec(b))) < HOLD_TOL * 10
        if isinstance(a, SketchCircle) and isinstance(b, SketchCircle):
            return abs(a.radius - b.radius) < HOLD_TOL * 10
    if ctype == "POINT_ON_LINE" and isinstance(b, SketchLine) and pts:
        p = point_of(a, pts[0])
        if p is None:
            return True
        (x1, y1), (x2, y2) = b.p1, b.p2
        L = math.hypot(x2 - x1, y2 - y1)
        return L < 1e-12 or abs((p[0] - x1) * (y2 - y1) - (p[1] - y1) * (x2 - x1)) / L < HOLD_TOL * 10
    return True
