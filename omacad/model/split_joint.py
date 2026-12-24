"""Pins or a dovetail between the two halves of a Split Body, so that a model too big for the printer goes together again.

`plan` decides where they sit from the whole body, once, and `halves` cuts the body with them. The plan is saved in the
step: both halves keep the same places, also when only one of them is changed later."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import manifold3d as m3d
import numpy as np

from omacad.model import quality
from omacad.model.features.lip_joint import plane_frame

PINS, LOOSE, DOVETAIL = "pins", "loose", "dovetail"
DEFAULTS = {"style": PINS, "on": "back", "diameter": 5.0, "count": 2, "width": 0.0, "depth": 8.0, "clearance": 0.15}
WALL = 1.6            # mm of material kept around a hole or beside a dovetail
END_GAP = 0.5         # a hole is this much deeper than its pin
MOUTH = 0.4           # chamfer at the mouth of a hole: a squashed first layer does not keep the halves apart
FLARE = float(np.tan(np.radians(15.0)))
PIN_SPACE = 4.0       # between loose pins, which stand ready to print beside the model


class NoRoom(ValueError):
    """The joint does not fit in the cut; the message says what to change."""


def _segments() -> int:
    return max(24, min(96, int(quality.circle_segments())))


def _cylinder(radius: float, z0: float, z1: float, end_radius: Optional[float] = None) -> m3d.Manifold:
    low, high = min(z0, z1), max(z0, z1)
    r_end = radius if end_radius is None else end_radius
    r0, r1 = (radius, r_end) if z1 > z0 else (r_end, radius)
    return m3d.Manifold.cylinder(high - low, r0, r1, _segments()).translate((0.0, 0.0, low))


def _pin(radius: float, z0: float, z1: float, both_ends: bool = False) -> m3d.Manifold:
    """A pin from z0 to z1 with a chamfered tip at z1 (and at z0)."""
    s = 1.0 if z1 > z0 else -1.0
    tip = min(0.6, radius / 3.0)
    start = z0 + s * tip if both_ends else z0
    parts = [_cylinder(radius, start, z1 - s * tip), _cylinder(radius, z1 - s * tip, z1, radius - tip)]
    if both_ends:
        parts.append(_cylinder(radius, start, z0, radius - tip))
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def _hole(joint: Dict[str, Any], side: float) -> m3d.Manifold:
    """The hole for a pin on the side of the cut z = 0 that `side` (+1 or -1) says."""
    r = joint["diameter"] / 2.0 + joint["clearance"]
    return (_cylinder(r, -side * 0.01, side * (joint["depth"] + END_GAP))
            + _cylinder(r + MOUTH, -side * 0.01, side * MOUTH, r))


def _tongue_side(joint) -> float:
    """The side of the cut that pins or tongue reach into: away from the half they sit on (the front half is +z)."""
    return 1.0 if joint["on"] == "back" else -1.0


# ---- Where ---------------------------------------------------------------------------------------------------
def _room_for_pins(local: m3d.Manifold, joint) -> m3d.CrossSection:
    """Where the middle of a pin can be: material all the way around it at every depth it reaches."""
    around = joint["diameter"] / 2.0 + joint["clearance"] + WALL
    reach = joint["depth"] + END_GAP + WALL
    side = _tongue_side(joint)
    heights = [side * z for z in np.linspace(0.01, reach, 9)]
    heights += [-z for z in heights] if joint["style"] == LOOSE else [-side * 0.5]
    room = None
    for z in heights:
        cut = local.slice(float(z)).offset(-around, m3d.JoinType.Round, 2.0, 32)
        room = cut if room is None else room ^ cut
        if room.is_empty():
            break
    return room


def _solid_around(local: m3d.Manifold, joint, spot) -> bool:
    """The exact check of a place found from nine slices: nothing of the body is missing around the pin."""
    r = joint["diameter"] / 2.0 + joint["clearance"] + 0.9 * WALL
    reach = joint["depth"] + END_GAP + 0.9 * WALL
    side = _tongue_side(joint)
    probe = _cylinder(r, -side * (reach if joint["style"] == LOOSE else 0.5), side * reach)
    return (probe.translate((spot[0], spot[1], 0.0)) - local).volume() < 1e-3 * probe.volume()


def _spots(local: m3d.Manifold, joint) -> List[List[float]]:
    from shapely import contains_xy
    from shapely.geometry import Polygon
    from shapely.ops import polylabel, unary_union
    room = _room_for_pins(local, joint)
    if room.is_empty() or room.area() < 1e-6:
        return []
    area = m3d_to_shapely(room, Polygon, unary_union)
    x0, y0, x1, y1 = area.bounds
    step = max((x1 - x0), (y1 - y0)) / 40.0 or 1.0
    xs, ys = np.meshgrid(np.linspace(x0, x1, max(2, int((x1 - x0) / step) + 1)),
                         np.linspace(y0, y1, max(2, int((y1 - y0) / step) + 1)))
    grid = np.column_stack([xs.ravel(), ys.ravel()])
    grid = grid[contains_xy(area, grid[:, 0], grid[:, 1])]
    pieces = list(getattr(area, "geoms", [area]))
    corners = np.vstack([np.asarray(p.exterior.coords) for p in pieces])
    points = np.round(np.vstack([grid, corners]), 4)
    biggest = max(pieces, key=lambda p: p.area)
    if joint["count"] == 1:
        middle = polylabel(biggest, tolerance=0.05) if biggest.area > 1e-3 else biggest.representative_point()
        points = np.vstack([[middle.x, middle.y], points])
        order = np.linalg.norm(points - points[0], axis=1)
    else:
        centre = np.array(area.centroid.coords[0])
        order = -np.linalg.norm(points - centre, axis=1)
    points = points[np.lexsort((points[:, 1], points[:, 0], np.round(order, 3)))]
    apart = joint["diameter"] + 2.0 * joint["clearance"] + WALL
    chosen: List[np.ndarray] = []
    away = np.full(len(points), np.inf)
    while len(chosen) < joint["count"] and len(points):
        k = int(np.argmax(away >= away.max() - 1e-6)) if chosen else 0
        if away[k] < apart:
            break
        spot = points[k]
        if _solid_around(local, joint, spot):
            chosen.append(spot)
            away = np.minimum(away, np.linalg.norm(points - spot, axis=1))
        else:
            keep = np.linalg.norm(points - spot, axis=1) > 0.2
            points, away = points[keep], away[keep]
    return [[float(p[0]), float(p[1])] for p in chosen]


def m3d_to_shapely(section: m3d.CrossSection, Polygon, unary_union):
    """The even-odd area of a cross section (its holes are clockwise loops)."""
    area = None
    for loop in sorted((Polygon(p).buffer(0) for p in section.to_polygons() if len(p) > 2), key=lambda p: -p.area):
        area = loop if area is None else area.symmetric_difference(loop)
    return area


def _slide(local: m3d.Manifold, joint) -> Dict[str, float]:
    """The dovetail runs the short way across the cut (or the long way with `turn`), in the middle of it."""
    from shapely.geometry import MultiPoint
    points = [p for loop in local.slice(_tongue_side(joint) * 0.01).to_polygons() for p in loop]
    if len(points) < 3:
        raise NoRoom("The plane does not cut the body.")
    box = np.asarray(MultiPoint(points).minimum_rotated_rectangle.exterior.coords)[:4]
    a, b = box[1] - box[0], box[2] - box[1]
    along, across = (a, b) if (np.linalg.norm(a) <= np.linalg.norm(b)) != bool(joint.get("turn")) else (b, a)
    span = float(np.linalg.norm(across))
    width = joint["width"] or span / 3.0
    flare = joint["depth"] * FLARE
    if width + 2.0 * (flare + joint["clearance"] + WALL) > span:
        raise NoRoom(f"The dovetail is too wide for the cut ({span:.1f} mm): lower its width or depth.")
    middle = box.mean(axis=0)
    return {"x": float(middle[0]), "y": float(middle[1]), "angle": float(np.degrees(np.arctan2(along[1], along[0]))),
            "width": float(width)}


def plan(source: m3d.Manifold, origin, normal, joint: Dict[str, Any]) -> Dict[str, Any]:
    """`joint` (see DEFAULTS) with its places in the cut. Raises NoRoom."""
    joint = {**DEFAULTS, **joint}
    if joint["depth"] <= 0 or joint["diameter"] <= 0 or joint["clearance"] < 0 or joint["count"] < 1:
        raise NoRoom("Diameter, depth and number of pins must be above 0.")
    _, to_local, _ = plane_frame(origin, normal)
    local = source.transform(to_local)
    if joint["style"] == DOVETAIL:
        joint["slide"] = _slide(local, joint)
    else:
        joint["spots"] = _spots(local, joint)
        if not joint["spots"]:
            raise NoRoom(f"No room for a {joint['diameter']:g} mm pin with {WALL:g} mm of material around it: "
                         "make it thinner or shorter, or use a lip joint.")
        if joint["style"] == LOOSE:
            x0, y0, z0, x1, y1, z1 = source.bounding_box()
            joint["beside"] = [float(x1 + 5.0 + joint["diameter"] / 2.0), float(y0 + joint["diameter"] / 2.0), float(z0)]
    halves(source, origin, normal, joint)        # raises when a half would fall apart
    return joint


# ---- The solids ----------------------------------------------------------------------------------------------
def _dovetail(joint, grow: float) -> m3d.Manifold:
    slide, depth, side = joint["slide"], joint["depth"], _tongue_side(joint)
    w = slide["width"] / 2.0
    low = w - 0.01 * FLARE
    profile = m3d.CrossSection([[(-low, -0.01), (low, -0.01), (w + depth * FLARE, depth), (-w - depth * FLARE, depth)]])
    if grow > 0:
        profile = profile.offset(grow, m3d.JoinType.Miter, 4.0)
    length = 1e4
    # profile (across, height) extruded along x: x' = along, y' = across, z' = height
    prism = m3d.Manifold.extrude(profile, length).translate((0.0, 0.0, -length / 2.0))
    prism = prism.transform([[0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]])
    if side < 0:
        prism = prism.mirror((0.0, 0.0, 1.0))
    return prism.rotate((0.0, 0.0, slide["angle"])).translate((slide["x"], slide["y"], 0.0))


def halves(source: m3d.Manifold, origin, normal, joint: Dict[str, Any]) -> Tuple[m3d.Manifold, m3d.Manifold]:
    """(front, back) of the body, the front on the side the normal points to, with the planned joint."""
    _, to_local, to_world = plane_frame(origin, normal)
    local = source.transform(to_local)
    front, back = local.trim_by_plane((0.0, 0.0, 1.0), 0.0), local.trim_by_plane((0.0, 0.0, -1.0), 0.0)
    pieces = len(front.decompose()), len(back.decompose())
    side = _tongue_side(joint)
    holder, other = (back, front) if side > 0 else (front, back)
    if joint["style"] != DOVETAIL and not all(_solid_around(local, joint, spot) for spot in joint["spots"]):
        raise NoRoom("A pin no longer has material around it. Edit the Split Body step to place the pins again.")
    if joint["style"] == DOVETAIL:
        holder = holder + (local ^ _dovetail(joint, 0.0))
        other = other - _dovetail(joint, joint["clearance"])
    else:
        at = lambda solid: [solid.translate((x, y, 0.0)) for x, y in joint["spots"]]
        add, cut = m3d.OpType.Add, m3d.OpType.Subtract
        other = m3d.Manifold.batch_boolean([other, *at(_hole(joint, side))], cut)
        if joint["style"] == LOOSE:
            holder = m3d.Manifold.batch_boolean([holder, *at(_hole(joint, -side))], cut)
        else:
            holder = m3d.Manifold.batch_boolean([holder, *at(_pin(joint["diameter"] / 2.0, -side * 0.5, side * joint["depth"]))], add)
    front, back = (other, holder) if side > 0 else (holder, other)
    if (len(front.decompose()), len(back.decompose())) != pieces:
        raise NoRoom("The joint would cut a piece loose: make it smaller, or move the plane.")
    return front.transform(to_world), back.transform(to_world)


def shown_half(source: m3d.Manifold, origin, normal, joint: Dict[str, Any]) -> m3d.Manifold:
    """The half that carries the pins or the tongue, for the preview (loose pins are shown in their holes)."""
    half = halves(source, origin, normal, joint)[0 if joint["on"] == "front" else 1]
    if joint["style"] != LOOSE:
        return half
    _, _, to_world = plane_frame(origin, normal)
    pin = _pin(joint["diameter"] / 2.0, -joint["depth"], joint["depth"], both_ends=True)
    return m3d.Manifold.compose([half, *(pin.translate((x, y, 0.0)).transform(to_world) for x, y in joint["spots"])])


def loose_pins(joint: Dict[str, Any]) -> Optional[m3d.Manifold]:
    """The separate pins, standing in a row beside the model."""
    if joint.get("style") != LOOSE:
        return None
    x, y, z = joint["beside"]
    pin = _pin(joint["diameter"] / 2.0, 0.0, 2.0 * joint["depth"], both_ends=True)
    step = joint["diameter"] + PIN_SPACE
    return m3d.Manifold.compose([pin.translate((x, y + i * step, z)) for i in range(len(joint["spots"]))])


def describe(joint: Dict[str, Any]) -> str:
    if joint["style"] == DOVETAIL:
        return f"dovetail {joint['slide']['width']:.1f} mm wide, {joint['depth']:g} mm deep"
    n = len(joint["spots"])
    return f"{n} {'loose ' if joint['style'] == LOOSE else ''}pin{'s' if n != 1 else ''} Ø{joint['diameter']:g} mm"
