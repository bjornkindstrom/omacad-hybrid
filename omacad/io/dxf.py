"""A sketch as DXF (R12, the version every laser cutter, plotter and CAD program reads), in mm."""
import math
from typing import List

from omacad.model.sketch import SketchArc, SketchCircle, SketchLine, SketchPoint


def _entity(kind: str, *pairs) -> List[str]:
    out = ["0", kind, "8", "0"]
    for code, value in pairs:
        out += [str(code), f"{value:.6f}" if isinstance(value, float) else str(value)]
    return out


def _polylines(entity) -> List[tuple]:
    """[(points, closed)] of the chains an entity's short lines form."""
    chains: List[list] = []
    for a, b in entity.to_lines():
        if chains and math.dist(chains[-1][-1], a) < 1e-6:
            chains[-1].append(b)
        else:
            chains.append([a, b])
    result = []
    for pts in chains:
        closed = len(pts) > 3 and math.dist(pts[0], pts[-1]) < 1e-6
        result.append((pts[:-1] if closed else pts, closed))
    return result


def sketch_to_dxf(sketch) -> str:
    """Lines, circles and arcs stay exact; other curves become polylines. Construction geometry and points stay out."""
    body: List[str] = []
    for e in sketch.entities:
        if e.is_construction or isinstance(e, SketchPoint):
            continue
        circle = e.get_circle_params() if isinstance(e, SketchArc) else None
        if isinstance(e, SketchLine):
            body += _entity("LINE", (10, float(e.p1[0])), (20, float(e.p1[1])), (11, float(e.p2[0])), (21, float(e.p2[1])))
        elif isinstance(e, SketchCircle):
            body += _entity("CIRCLE", (10, e.center[0]), (20, e.center[1]), (40, e.radius))
        elif circle:
            (cx, cy), radius = circle[0], circle[1]
            start, end = (math.degrees(math.atan2(p[1] - cy, p[0] - cx)) % 360.0 for p in (e.p_start, e.p_end))
            cross = ((e.p_mid[0] - e.p_start[0]) * (e.p_end[1] - e.p_start[1])
                     - (e.p_mid[1] - e.p_start[1]) * (e.p_end[0] - e.p_start[0]))
            if cross < 0:                       # DXF arcs always run counter-clockwise
                start, end = end, start
            body += _entity("ARC", (10, cx), (20, cy), (40, radius), (50, start), (51, end))
        else:
            for points, closed in _polylines(e):
                body += _entity("POLYLINE", (66, 1), (70, int(closed)))
                for u, v in points:
                    body += _entity("VERTEX", (10, float(u)), (20, float(v)))
                body += ["0", "SEQEND"]
    if not body:
        return ""
    head = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1009", "9", "$INSUNITS", "70", "4", "0", "ENDSEC"]
    return "\n".join([*head, "0", "SECTION", "2", "ENTITIES", *body, "0", "ENDSEC", "0", "EOF"]) + "\n"
