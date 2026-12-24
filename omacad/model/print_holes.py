"""Hole sizes for screws and heat-set inserts in 3D-printed parts, and the drop shape that lets a lying hole print
without support. The sizes are starting points: `extra` widens them for a printer that makes holes too small."""
import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

SCREW, HEAD, FLAT_HEAD, INSERT = "screw", "head", "flat_head", "insert"
FITS = ((SCREW, "Screw"), (HEAD, "Sunk head"), (FLAT_HEAD, "Flat head"), (INSERT, "Heat insert"))


@dataclass(frozen=True)
class ScrewSize:
    clearance: float                 # ISO 273 medium: the screw goes through freely
    head: float                      # cap head ISO 4762, diameter ...
    head_height: float               # ... and height
    flat_head: float                 # countersunk head, widest diameter (90 degrees)
    insert_hole: Optional[float] = None      # common brass inserts: hole diameter ...
    insert_length: float = 0.0               # ... and insert length


SIZES = {
    "M2": ScrewSize(2.4, 3.8, 2.0, 4.4, 3.2, 3.0),
    "M2.5": ScrewSize(2.9, 4.5, 2.5, 5.5),
    "M3": ScrewSize(3.4, 5.5, 3.0, 6.8, 4.0, 5.7),
    "M4": ScrewSize(4.5, 7.0, 4.0, 9.4, 5.7, 8.1),
    "M5": ScrewSize(5.5, 8.5, 5.0, 11.2, 6.5, 9.5),
}
HEAD_PLAY = 0.5                      # added to the head's diameter
HEAD_SUNK = 0.3                      # how far a sunk head lies below the surface
INSERT_BELOW = 1.0                   # room under an insert for melted plastic

LYING = math.cos(math.radians(45.0))       # a drill axis nearer to the build plate than 45 degrees lies down


def sizes_for(fit: str) -> List[str]:
    return [name for name, s in SIZES.items() if fit != INSERT or s.insert_hole]


def hole_values(fit: str, size: str, extra: float = 0.0) -> dict:
    """The Hole step's values for one fit and size; `extra` is added to every diameter."""
    s = SIZES[size]
    r = lambda x: round(x + extra, 3)
    if fit == INSERT:
        return {"hole_type": "simple", "diameter": r(s.insert_hole), "through": False,
                "depth": round(s.insert_length + INSERT_BELOW, 3), "tip": "flat"}
    values = {"hole_type": "simple", "diameter": r(s.clearance), "through": True}
    if fit == HEAD:
        values.update(hole_type="counterbore", cb_diameter=r(s.head + HEAD_PLAY), cb_depth=round(s.head_height + HEAD_SUNK, 3))
    elif fit == FLAT_HEAD:
        values.update(hole_type="countersink", cs_diameter=r(s.flat_head), cs_angle=90.0)
    return values


def recognise(values: dict, extra: float = 0.0) -> Optional[Tuple[str, str]]:
    """(fit, size) whose measures these are, or None: hand-made sizes never carry a screw's name."""
    for fit, _ in FITS:
        for size in sizes_for(fit):
            wanted = hole_values(fit, size, extra)
            if all(abs(values.get(k, 0.0) - v) < 1e-6 if isinstance(v, float) else values.get(k) == v for k, v in wanted.items()):
                return fit, size
    return None


def lies_down(normal) -> bool:
    """Whether a hole along `normal` has a roof that hangs over when printed standing on XY."""
    length = math.sqrt(sum(float(c) ** 2 for c in normal))
    return length > 0 and abs(float(normal[2])) / length < LYING


def drop_outline(radius: float, segments: int = 64) -> List[Tuple[float, float]]:
    """A circle whose top is a 45 degree roof (up = +y), counter-clockwise from the right-hand roof foot."""
    k = segments // 8                                  # the roof's feet, at 45 and 135 degrees, are points of the circle
    out = [(radius * math.cos(2 * math.pi * i / segments), radius * math.sin(2 * math.pi * i / segments))
           for i in range(3 * k, segments + k + 1)]
    return out + [(0.0, radius * math.sqrt(2.0))]
