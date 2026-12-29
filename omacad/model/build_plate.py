"""The printer's build plate: which sizes it takes, where it is drawn under the model, and where to cut a body too large.

A body is judged by its box the way it stands; it may be turned on the plate but not laid down."""
import math
from typing import Dict, List, Optional, Sequence, Tuple

# Printable size in mm (X, Y, Z) as the makers state it. The slicer may keep a strip free at an edge.
PRINTERS: Dict[str, Tuple[float, float, float]] = {
    "Bambu Lab A1, P1, X1 (256 mm)": (256.0, 256.0, 256.0),
    "Bambu Lab A1 mini": (180.0, 180.0, 180.0),
    "Prusa MK4": (250.0, 210.0, 220.0),
    "Prusa MINI": (180.0, 180.0, 180.0),
    "Creality Ender-3": (220.0, 220.0, 250.0),
}
BED = PRINTERS["Bambu Lab A1, P1, X1 (256 mm)"]
CUT_MARGIN = 10.0            # mm kept free when a cut is suggested, so that pins or a dovetail still have room
EPS = 1e-6

Box = Sequence[float]        # (x0, y0, z0, x1, y1, z1)


def printers_of(bed: Sequence[float], chosen: Optional[str] = None) -> List[str]:
    """The chosen printer when it has this size, else all printers of this size; none for a size of one's own."""
    names = [name for name, size in PRINTERS.items() if all(abs(a - b) < 1e-3 for a, b in zip(size, bed))]
    return [chosen] if chosen in names else names


def printer_label(bed: Sequence[float], chosen: Optional[str] = None) -> str:
    """Whose plate this is, as written on it."""
    return " / ".join(printers_of(bed, chosen)) or f"Own printer, {' × '.join(f'{v:g}' for v in bed)} mm"


def size_of(box: Box) -> List[float]:
    return [box[i + 3] - box[i] for i in range(3)]


def placement(size: Sequence[float], bed: Sequence[float]) -> Optional[str]:
    """How a body of this size goes on the plate: "straight", "quarter" (turned 90°), "slanted", or None (too large)."""
    (x, y, z), (bx, by, bz) = size, bed
    if z > bz + EPS:
        return None
    if x <= bx + EPS and y <= by + EPS:
        return "straight"
    if y <= bx + EPS and x <= by + EPS:
        return "quarter"
    p, q, a, b = max(x, y), min(x, y), max(bx, by), min(bx, by)
    # The longer side reaches past the plate: the smallest b that takes a p x q rectangle within the length a
    if q > b + EPS or p * p + q * q <= a * a:
        return None
    needed = (2 * p * q * a + (p * p - q * q) * math.sqrt(p * p + q * q - a * a)) / (p * p + q * q)
    return "slanted" if needed <= b + EPS else None


def union(boxes: Sequence[Box]) -> List[float]:
    return [min(b[i] for b in boxes) for i in range(3)] + [max(b[i] for b in boxes) for i in range(3, 6)]


def plate_place(boxes: Sequence[Box], bed: Sequence[float]) -> Tuple[float, float, float]:
    """The plate's centre: about the origin while the bodies lie on it there, else under their middle; always at the
    height of the lowest point."""
    if not boxes:
        return 0.0, 0.0, 0.0
    around = union(boxes)
    if all(around[i] >= -bed[i] / 2 - EPS and around[i + 3] <= bed[i] / 2 + EPS for i in (0, 1)):
        return 0.0, 0.0, around[2]
    return (around[0] + around[3]) / 2, (around[1] + around[4]) / 2, around[2]


def suggest_cut(box: Box, bed: Sequence[float]) -> Optional[Tuple[int, float]]:
    """(axis, position) of the first cut that brings a too large body nearer to fitting, None if it fits. The body is
    divided evenly along the side that is over the most: in the middle, or a third in when it takes three parts."""
    size = size_of(box)
    if placement(size, bed) is not None:
        return None
    turned = (bed[1], bed[0], bed[2])
    over = [[max(0.0, s - m) for s, m in zip(size, b)] for b in (bed, turned)]
    limits = min(zip(over, (bed, turned)), key=lambda o: (sum(v > EPS for v in o[0]), sum(o[0])))[1]    # fewest cuts
    axis = max(range(3), key=lambda i: size[i] / limits[i])
    room = max(limits[axis] - CUT_MARGIN, limits[axis] / 2)
    return axis, box[axis] + size[axis] / max(2, math.ceil(size[axis] / room - EPS))
