"""
Omacad - Relations a sketch gets by itself while drawing (inference), and relations to the sketch's origin.

What a snap shows is what is stored: a point snapped to the origin or an origin axis is held there, a line end on a
line's middle keeps the middle, a line drawn square to another one keeps the right angle.

Relations to the origin have only the element in `refs`; the origin never moves:
    ORIGIN      refs [element], pts [point]              the point is at the origin
    ON_U_AXIS   refs [element], pts [point]              the point is on the plane's horizontal axis (v = 0)
    ON_V_AXIS   refs [element], pts [point]              the point is on the plane's vertical axis (u = 0)
    CENTERED    refs [a, b] or [a, b, target], pts alike  the middle between two points is at the origin / the target point
"""
import math
from typing import List, Optional, Tuple

from omacad.model.sketch_entities import (SketchArc, SketchCircle, SketchEllipse, SketchLine, SketchPoint, SketchSlot,
                                          point_names, point_of)

Spec = Tuple[str, list, list]

GROUND = ("ORIGIN", "ON_U_AXIS", "ON_V_AXIS")
AT = 1e-6                # mm: a snapped point lies exactly on what it was snapped to
SQUARE = 1e-6            # sine/cosine of the angle error that still counts as parallel/square when drawn


def _near(a, b, tol=AT) -> bool:
    return a is not None and b is not None and math.dist(a, b) < tol


def axis_names(sketch) -> Optional[dict]:
    """{"u": "X", "v": "Y"} when the plane's axes are world axes through its origin, else None (a face)."""
    from omacad.model.sketch_snap import _origin_axes
    return _origin_axes(sketch)


def relation_name(sketch, ctype: str) -> str:
    """A relation's name as the user reads it."""
    if ctype in ("ON_U_AXIS", "ON_V_AXIS"):
        names = axis_names(sketch) or {"u": "horizontal", "v": "vertical"}
        return f"On {names['u' if ctype == 'ON_U_AXIS' else 'v']} axis"
    return {"ORIGIN": "At origin", "CENTERED": "Centred", "ARC_END": "Coincident",
            "POINT_ON_LINE": "On line", "POINT_ON_CIRCLE": "On curve"}.get(ctype) or ctype.replace("_", " ").capitalize()


def ground_relation(sketch, ent, name: str, uv=None) -> Optional[Spec]:
    """The relation that holds this point at the origin or on an origin axis, when it lies there."""
    p = uv if uv is not None else point_of(ent, name)
    if p is None:
        return None
    if math.hypot(*p) < AT:
        return ("ORIGIN", [ent.entity_id], [name])
    if axis_names(sketch) is None:
        return None
    if abs(p[1]) < AT:
        return ("ON_U_AXIS", [ent.entity_id], [name])
    if abs(p[0]) < AT:
        return ("ON_V_AXIS", [ent.entity_id], [name])
    return None


def _on_grounded(sketch, eid: str) -> set:
    """Point names of an element that are already held at the origin."""
    return {c.pts[0] for c in sketch.constraints if c.ctype == "ORIGIN" and c.refs[:1] == [eid] and c.pts}


def joined_point(sketch, p, skip=()) -> Optional[Tuple[object, str]]:
    """(element, point name) of an end or centre that lies at p."""
    for other in sketch.entities:
        if other.entity_id in skip or getattr(other, "fillet_info", None):
            continue
        for name in point_names(other):
            if _near(p, point_of(other, name)):
                return other, name
    return None


def midpoint_line(sketch, p, skip=()) -> Optional[SketchLine]:
    """The line whose middle lies at p."""
    for other in sketch.entities:
        if (isinstance(other, SketchLine) and other.entity_id not in skip and not getattr(other, "projected", False)
                and _near(p, ((other.p1[0] + other.p2[0]) / 2.0, (other.p1[1] + other.p2[1]) / 2.0))):
            return other
    return None


def point_relations(sketch, ent, name: str, skip=(), uv=None) -> List[Spec]:
    """Relations for a point placed on something: another point, a line's middle, a line, a circle, the origin or
    an axis. `uv` is where the solver sees the point when that differs from the drawn one (a rounded corner)."""
    from omacad.model.sketch_solver import point_on_line_at
    p = uv if uv is not None else point_of(ent, name)
    if p is None:
        return []
    skip = set(skip) | {ent.entity_id}
    eid = ent.entity_id
    ground = ground_relation(sketch, ent, name, p)
    hit = joined_point(sketch, p, skip)
    if hit is not None:
        other, oname = hit
        specs = [("COINCIDENT", [eid, other.entity_id], [name, oname])]
        if ground and ground[0] == "ORIGIN" and oname not in _on_grounded(sketch, other.entity_id):
            specs.append(ground)
        return specs
    if ground and ground[0] == "ORIGIN":
        return [ground]
    specs = []
    mid = midpoint_line(sketch, p, skip)
    if mid is not None:
        return [("MIDPOINT", [eid, mid.entity_id], [name])]
    for other in sketch.entities:
        if other.entity_id in skip or getattr(other, "projected", False):
            continue
        if isinstance(other, SketchLine) and point_on_line_at(p, other, 1e-5):
            specs.append(("POINT_ON_LINE", [eid, other.entity_id], [name]))
            break
        if isinstance(other, SketchCircle) and abs(math.dist(p, other.center) - other.radius) < 1e-5:
            specs.append(("POINT_ON_CIRCLE", [other.entity_id, eid], [name]))
            break
    if ground:
        specs.append(ground)
    return specs


def _direction(line) -> Tuple[float, float]:
    dx, dy = line.p2[0] - line.p1[0], line.p2[1] - line.p1[1]
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def _level(line) -> Optional[str]:
    """HORIZONTAL / VERTICAL for a line that is exactly that, else None."""
    ux, uy = _direction(line)
    return "HORIZONTAL" if abs(uy) < 1e-6 else "VERTICAL" if abs(ux) < 1e-6 else None


def line_auto_relations(sketch, line, hint=None) -> List[Spec]:
    """Relations for a line just drawn (Fusion/SolidWorks inference): level or upright, joined to what its ends were
    snapped to, square to the line it starts from, smooth out of an arc, held at the origin or on an axis. `hint` is a line the cursor touched while drawing: a line
    drawn parallel or square to it keeps that."""
    from omacad.model.sketch_solver import curve_relation, solver_arc
    eid = line.entity_id
    specs: List[Spec] = []
    level = _level(line)
    if level:
        specs.append((level, [eid], []))
    ux, uy = _direction(line)
    axis_done = None
    for pname in ("p1", "p2"):
        p = getattr(line, pname)
        ground = ground_relation(sketch, line, pname)
        hit = next(((o, n) for o in sketch.entities if o is not line and isinstance(o, SketchLine)
                    for n in ("p1", "p2") if _near(p, getattr(o, n))), None)
        curve = None if hit else curve_relation(sketch, line, pname)     # an end on a circle or arc stays there (#221)
        if hit is not None:
            other, oname = hit
            specs.append(("COINCIDENT", [eid, other.entity_id], [pname, oname]))
            ox, oy = _direction(other)
            if level is None and _level(other) is None and abs(ux * ox + uy * oy) < SQUARE \
                    and not any(s[0] in ("PERPENDICULAR", "PARALLEL") for s in specs):
                specs.append(("PERPENDICULAR", [other.entity_id, eid], []))
            if ground and ground[0] == "ORIGIN" and oname not in _on_grounded(sketch, other.entity_id):
                specs.append(ground)
            continue
        if curve is not None:
            specs.append(curve)
            arc = sketch.get_entity(curve[1][1]) if curve[0] == "ARC_END" else None
            if arc is not None and solver_arc(arc):
                cx, cy = arc.get_circle_params()[0]
                radius = math.dist(p, (cx, cy)) or 1.0
                if abs(((p[0] - cx) * ux + (p[1] - cy) * uy) / radius) < 1e-3:       # leaves the arc smoothly
                    specs.append(("TANGENT", [eid, arc.entity_id], []))
            continue
        for spec in point_relations(sketch, line, pname):
            if spec[0] in ("ON_U_AXIS", "ON_V_AXIS"):
                along = "HORIZONTAL" if spec[0] == "ON_U_AXIS" else "VERTICAL"
                if level == along and axis_done:       # the line lies along the axis: one end already holds it there
                    continue
            specs.append(spec)
        if ground:
            axis_done = ground[0]
    if hint is not None and hint is not line and level is None and not any(s[0] in ("PERPENDICULAR", "TANGENT") for s in specs):
        hx, hy = _direction(hint)
        if abs(ux * hy - uy * hx) < SQUARE:
            specs.append(("PARALLEL", [hint.entity_id, eid], []))
        elif abs(ux * hx + uy * hy) < SQUARE:
            specs.append(("PERPENDICULAR", [hint.entity_id, eid], []))
    return specs


def rect_auto_relations(sketch, lines, clicked, center=None) -> List[Spec]:
    """Relations for a rectangle just drawn: the corners that were clicked keep what they were snapped to, and a
    rectangle drawn from its centre stays centred on the point the centre was placed on."""
    ids = {l.entity_id for l in lines}
    seats = {}                               # (line id, end) -> the sharp corner of a rounded one
    for arc in sketch.entities:
        info = getattr(arc, "fillet_info", None)
        corner = sketch.sharp_corner(arc) if info else None
        if corner is not None and info["line_a"] in ids and info["line_b"] in ids:
            seats[(info["line_a"], info["end_a"])] = seats[(info["line_b"], info["end_b"])] = corner
    skip = ids | {g for a in sketch.entities for g in (getattr(a, "fillet_info", None) or {}).get("guides", ())}
    specs: List[Spec] = []
    for uv in clicked:
        for line in lines:
            corner = seats.get((line.entity_id, "p1"), line.p1)
            if _near(corner, uv):
                specs += point_relations(sketch, line, "p1", skip=skip, uv=corner)
                break
    if center is not None and len(lines) == 4:
        pair = [lines[0].entity_id, lines[2].entity_id]             # opposite corners
        if math.hypot(*center) < AT:
            specs.append(("CENTERED", pair, ["p1", "p1"]))
        else:
            hit = joined_point(sketch, center, skip)
            if hit is not None:
                specs.append(("CENTERED", pair + [hit[0].entity_id], ["p1", "p1", hit[1]]))
    return specs


def shape_auto_relations(sketch, ent) -> List[Spec]:
    """Relations for the centre(s) of a circle, arc, slot or ellipse just drawn."""
    if isinstance(ent, SketchSlot):
        specs: List[Spec] = []
        axis = SketchLine("axis", ent.center1, ent.center2)
        level = _level(axis)
        if level:
            specs.append((level, [ent.entity_id], []))
        first = point_relations(sketch, ent, "center1")
        specs += first
        for spec in point_relations(sketch, ent, "center2"):
            along = {"ON_U_AXIS": "HORIZONTAL", "ON_V_AXIS": "VERTICAL"}.get(spec[0])
            if along and along == level and any(s[0] in GROUND for s in first):
                continue
            specs.append(spec)
        return specs
    if isinstance(ent, (SketchCircle, SketchEllipse, SketchArc, SketchPoint)):
        return point_relations(sketch, ent, "p" if isinstance(ent, SketchPoint) else "center")
    return []


def release_ground(sketch, ids) -> int:
    """Drops the relations to the origin (or a centre point) that no longer hold for moved elements; how many."""
    from omacad.model.sketch_solver import relation_holds
    ids = set(ids)
    gone = [c for c in sketch.constraints if c.ctype in GROUND + ("CENTERED",) and set(c.refs) & ids
            and not relation_holds(sketch, c.ctype, c.refs, c.pts)]
    sketch.constraints = [c for c in sketch.constraints if not any(c is g for g in gone)]
    return len(gone)


# ---- Relations the user asks for on a selection ------------------------------------------------------------------

# every kind the user can pick, in the order it is offered
PICKABLE = ("HORIZONTAL", "VERTICAL", "COINCIDENT", "PARALLEL", "PERPENDICULAR", "EQUAL", "TANGENT", "CONCENTRIC",
            "MIDPOINT", "SYMMETRIC", "CENTER", "ORIGIN", "FIX")


def _is_round(ent) -> bool:
    from omacad.model.sketch_solver import solver_arc
    return isinstance(ent, SketchCircle) or solver_arc(ent)


def _centre_name(ent) -> str:
    return "p" if isinstance(ent, SketchPoint) else "center"


def selection_relations(sketch, ctype: str, selected, order=None, rect_group=None) -> List[Spec]:
    """The relations `ctype` means for the selected elements; [] when it does not fit them. `order` is the ids in the
    order they were picked, `rect_group(sketch, line)` finds the four sides of a rectangle (for CENTER)."""
    from omacad.model.sketch_solver import (coincident_curve_spec, coincident_spec, midpoint_spec, point_on_line_at,
                                            symmetric_spec)
    sel = [e for e in selected if not getattr(e, "fillet_info", None)]
    if len(sel) != len(list(selected)) or not sel:
        return []
    ids = [e.entity_id for e in sel]
    lines = [e for e in sel if isinstance(e, SketchLine)]
    circles = [e for e in sel if isinstance(e, SketchCircle)]
    arcs = [e for e in sel if isinstance(e, SketchArc)]
    points = [e for e in sel if isinstance(e, SketchPoint)]
    straight = [e for e in sel if isinstance(e, (SketchLine, SketchSlot, SketchEllipse))]     # an axis counts as a line
    rounds = [e for e in sel if _is_round(e)]
    n = len(sel)
    if ctype in ("HORIZONTAL", "VERTICAL"):
        return [(ctype, [e.entity_id], []) for e in straight] if len(straight) == n else []
    if ctype in ("PARALLEL", "PERPENDICULAR"):
        return [(ctype, [ids[0], i], []) for i in ids[1:]] if len(straight) == n >= 2 else []
    if ctype == "EQUAL":
        fits = n >= 2 and (len(lines) == n or len(rounds) == n)
        return [(ctype, [ids[0], i], []) for i in ids[1:]] if fits else []
    if ctype == "TANGENT":
        if n == 2 and rounds and len(rounds) + len(lines) == 2:
            pair = lines + rounds
            return [(ctype, [pair[0].entity_id, pair[1].entity_id], [])]
        return []
    if ctype == "CONCENTRIC":
        fits = n >= 2 and all(_is_round(e) or isinstance(e, SketchEllipse) for e in sel)
        return [(ctype, [ids[0], i], []) for i in ids[1:]] if fits else []
    if ctype == "COINCIDENT" and n == 2:
        if len(points) == 2:
            return [(ctype, ids, ["p", "p"])]
        if len(points) == 1:
            other = next(e for e in sel if e is not points[0])
            p = points[0]
            if isinstance(other, SketchLine):
                end = min(("p1", "p2"), key=lambda k: math.dist(p.p, getattr(other, k)))
                if point_on_line_at(p.p, other, max(1.0, 0.25 * math.dist(other.p1, other.p2))):
                    return [("POINT_ON_LINE", [p.entity_id, other.entity_id], ["p"])]
                return [(ctype, [p.entity_id, other.entity_id], ["p", end])]
            if isinstance(other, SketchCircle):
                away = math.dist(p.p, other.center)
                if away < other.radius / 2.0:
                    return [(ctype, [p.entity_id, other.entity_id], ["p", "center"])]
                return [("POINT_ON_CIRCLE", [other.entity_id, p.entity_id], ["p"])]
            return []
        if len(lines) == 2:
            return [coincident_spec(*lines)]
        if len(lines) == 1 and len(circles) + len(arcs) == 1:
            spec = coincident_curve_spec(lines[0], (circles + arcs)[0])
            return [spec] if spec else []
        return []
    if ctype == "MIDPOINT" and n == 2 and lines:
        if points:
            return [(ctype, [points[0].entity_id, lines[0].entity_id], ["p"])]
        return [midpoint_spec(lines, circles)] if len(lines) + len(circles) == 2 else []
    if ctype == "SYMMETRIC":
        axis_id = order[-1] if order else None
        centred = [e for e in sel if _is_round(e) or isinstance(e, SketchPoint)]
        if n == 3 and len(centred) == 2 and len(lines) == 1 and type(centred[0]) is type(centred[1]):
            a, b = centred
            return [(ctype, [a.entity_id, b.entity_id, lines[0].entity_id], [_centre_name(a), _centre_name(b)])]
        spec = symmetric_spec(lines, [], axis_id=axis_id) if len(lines) == n == 3 else None
        return [spec] if spec else []
    if ctype == "CENTER" and n == 8 and len(lines) == 8 and rect_group is not None:
        group_a = rect_group(sketch, lines[0])
        rest = [l for l in lines if group_a is None or l.entity_id not in group_a]
        group_b = rect_group(sketch, rest[0]) if rest else None
        if group_a and group_b and not set(group_a) & set(group_b) and set(ids) == set(group_a) | set(group_b):
            return [(ctype, group_a + group_b, [])]
        return []
    if ctype == "ORIGIN" and n == 1 and not getattr(sel[0], "projected", False):
        names = [k for k in point_names(sel[0]) if not (isinstance(sel[0], SketchCircle) and k != "center")]
        if isinstance(sel[0], (SketchCircle, SketchEllipse)) or (_is_round(sel[0]) and "center" in names):
            names = ["center"]
        if names:
            return [(ctype, ids, [min(names, key=lambda k: math.hypot(*point_of(sel[0], k)))])]
        return []
    if ctype == "FIX":
        fits = all(isinstance(e, (SketchLine, SketchSlot, SketchEllipse, SketchPoint)) or _is_round(e) for e in sel)
        return [(ctype, [i], []) for i in ids] if fits else []
    return []


def has_relation(sketch, spec: Spec) -> bool:
    ctype, refs, pts = spec
    unordered = ctype in ("PARALLEL", "PERPENDICULAR", "EQUAL", "TANGENT", "CONCENTRIC")
    for c in sketch.constraints:
        if c.ctype != ctype:
            continue
        if unordered:
            if set(c.refs) == set(refs):
                return True
        elif list(c.refs) == list(refs) and (not pts or list(c.pts) == list(pts) or ctype == "CENTER"):
            return True
    return False


def fitting_relations(sketch, selected, rect_group=None) -> List[str]:
    """The kinds of relation that fit the selected elements and are not there already (Shapr3D/SolidWorks: only what
    can be used is offered)."""
    selected = list(selected)
    out = []
    for ctype in PICKABLE:
        specs = selection_relations(sketch, ctype, selected, rect_group=rect_group)
        if specs and not all(has_relation(sketch, s) for s in specs):
            out.append(ctype)
    ids = {e.entity_id for e in selected}
    if len(selected) == 1:           # a level line cannot also be upright
        level = {c.ctype for c in sketch.constraints if c.ctype in ("HORIZONTAL", "VERTICAL") and set(c.refs) == ids}
        if level:
            out = [c for c in out if c not in ("HORIZONTAL", "VERTICAL")]
    return out
