"""A printed square with dots to lay beside a token in a photo: the dots say how the camera was held and how large everything is.

Sizes are in mm from the square's outer corner, x along one arm and y along the other, y downwards as in a picture."""
import math
from pathlib import Path
from typing import List, NamedTuple, Optional, Sequence

import manifold3d as m3d
import numpy as np

from omacad.model.game_insert import trace

ARM, WIDE, THICK = 94.0, 14.0, 2.0      # length, width and thickness; about as thick as a token of cardboard
EDGE, STEP, MANY = 7.0, 16.0, 5         # the first dot from the outer edges, from dot to dot, and dots on each arm besides that in the corner
DOT, HIGH = 6.0, 0.4                    # their diameter and height: two layers in another colour
PALE, DARK = (0.95, 0.95, 0.93), (0.08, 0.08, 0.09)
FREE, BEYOND = 2.5, 5.0                 # of the picture: from the arms' inner edge, where shadows lie, to a little outside their ends
FINE = 12.0                             # pixels for each mm in the corrected photo, at most
LOOK = 1000                             # largest side of the picture that dots are looked for in
OFF = 0.06                              # a dot is at most this part of a step from where it should be
RULE = 60.0                             # mm, the lines that keep the size of the photo


def spots() -> np.ndarray:
    """The middle of each dot: the corner's, then those along x, then those along y."""
    along = [EDGE + STEP * (i + 1) for i in range(MANY)]
    return np.array([(EDGE, EDGE)] + [(v, EDGE) for v in along] + [(EDGE, v) for v in along])


# ---- to print -------------------------------------------------------------------------------------------------------
def solids() -> List[tuple]:
    """[(name, solid, colour)]: the square, and the dots on top of it. With one nozzle the colour is changed once, at height THICK."""
    arms = m3d.CrossSection.square([ARM, WIDE]) + m3d.CrossSection.square([WIDE, ARM])
    plate = arms.offset(-1.5, m3d.JoinType.Round, 2.0, 32).offset(1.5, m3d.JoinType.Round, 2.0, 32).extrude(THICK)
    dot = m3d.Manifold.cylinder(HIGH, DOT / 2, DOT / 2, 64)
    dots = m3d.Manifold.batch_boolean([dot.translate([x, y, THICK]) for x, y in spots().tolist()], m3d.OpType.Add)
    return [("Photo square", plate, PALE), ("Photo square dots", dots, DARK)]


def save(path) -> Path:
    from omacad.io.exporter import Exporter
    from omacad.model.document import Document
    doc, first = Document(), None
    for name, solid, color in solids():
        mesh = solid.to_mesh64()
        feature = doc.import_mesh(name, np.asarray(mesh.vert_properties, dtype=float)[:, :3].tolist(), np.asarray(mesh.tri_verts, dtype=int).tolist())
        body = feature.created_body_id
        doc.set_body_color(body, [*color, 1.0])
        if first:
            doc.set_print_part(body, first)
        first = first or body
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not Exporter.export_all_to_3mf(doc, str(path)):
        raise OSError(f"Could not write {path}")
    return path


# ---- found in a photo -----------------------------------------------------------------------------------------------
class Found(NamedTuple):
    matrix: np.ndarray      # from the picture to mm
    dots: np.ndarray        # in the picture, in the order of `spots`
    off: float              # mm that the worst of them is from its place
    slant: float            # degrees, about how far from straight above the camera was


def _blobs(dark: np.ndarray) -> np.ndarray:
    """[x, y, area] of everything in the picture that is about round."""
    high, wide = dark.shape
    change = np.diff(np.pad(dark, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    row, a = np.nonzero(change == 1)
    b = np.nonzero(change == -1)[1]
    if not len(row):
        return np.empty((0, 3))
    n, low, up = len(row), row * (wide + 2) + a, row * (wide + 2) + b
    first = np.searchsorted(up, low + wide + 2, side="right")       # the runs in the next row that touch this one
    last = np.searchsorted(low, up + wide + 2, side="left")
    many = np.maximum(last - first, 0)
    i = np.repeat(np.arange(n), many)
    j = np.repeat(first - np.concatenate([[0], np.cumsum(many)[:-1]]), many) + np.arange(many.sum())
    group = np.arange(n)
    while True:                                                     # each takes the lowest number among those it touches
        before = group.copy()
        least = np.minimum(group[i], group[j])
        np.minimum.at(group, group[i], least)
        np.minimum.at(group, group[j], least)
        group = group[group]
        if (group == before).all():
            break
    long, y = (b - a).astype(float), row + 0.5
    total = lambda v: np.bincount(group, v, n)
    area = total(long)
    keep = (area >= 30) & (area <= 0.01 * high * wide)
    area = np.where(keep, area, 1.0)
    x, y1 = total(long * (a + b) / 2) / area, total(long * y) / area
    xx = total((b.astype(float) ** 3 - a.astype(float) ** 3) / 3) / area - x * x
    yy = total(long * (y * y + 1 / 12)) / area - y1 * y1
    xy = total(long * y * (a + b) / 2) / area - x * y1
    flat = np.sqrt(np.maximum(xx * yy - xy * xy, 1e-9))             # of an ellipse the area is 4 pi times this
    longest = (xx + yy) / 2 + np.sqrt(((xx - yy) / 2) ** 2 + xy * xy)
    keep &= (np.abs(area / (4 * math.pi * flat) - 1) < 0.06) & (longest / flat < 2.2)
    return np.column_stack([x, y1, area])[keep]


def _round_things(grey: np.ndarray) -> np.ndarray:
    """[x, y, area] of dots darker than what is around them. They are looked for at many levels: light is seldom even."""
    low, high = np.percentile(grey, [1, 99])
    out = []
    for level in np.linspace(low, high, 16)[1:-1]:
        for one in _blobs(grey < level):
            same = next((o for o in out if math.dist(o[:2], one[:2]) < 0.25 * math.sqrt(one[2])), None)
            if same is None:
                out.append([*one, 1])
            elif one[2] > same[2] * 0.5:                            # the mean of them all
                k = same[3]
                same[:3] = [(v * k + w) / (k + 1) for v, w in zip(same[:3], one)]
                same[3] = k + 1
    return np.array([o[:3] for o in out if o[3] >= 2]).reshape(-1, 3)


def _chain(q: np.ndarray, area: np.ndarray, start: int, second: int) -> Optional[List[int]]:
    """The dots of an arm from the corner's on: each about as far on as the one before."""
    out = [start, second]
    while len(out) <= MANY:
        way = q[out[-1]] - q[out[-2]]
        near = np.linalg.norm(q - q[out[-1]] - way, axis=1)
        k = int(np.argmin(near))
        if near[k] > 0.2 * np.linalg.norm(way) or k in out or not 0.5 < area[k] / area[out[-1]] < 2.0:
            return None
        out.append(k)
    return out


def _homography(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The 3 x 3 matrix that takes the points a to b, as near as it can."""
    def unit(q):
        m, k = q.mean(axis=0), math.sqrt(2) / np.linalg.norm(q - q.mean(axis=0), axis=1).mean()
        return np.array([[k, 0, -k * m[0]], [0, k, -k * m[1]], [0, 0, 1]])
    s, t = unit(a), unit(b)
    rows = []
    for (x, y), (u, v) in zip(trace.moved(s, a), trace.moved(t, b)):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    h = np.linalg.svd(np.array(rows))[2][-1].reshape(3, 3)
    h = np.linalg.inv(t) @ h @ s
    return h / h[2, 2]


def _sharper(grey: np.ndarray, x: float, y: float, r: float) -> tuple:
    """The middle of a dot, each pixel counted for as dark as it is."""
    high, wide = grey.shape
    x0, x1 = max(0, int(x - 1.5 * r)), min(wide, int(x + 1.5 * r) + 2)
    y0, y1 = max(0, int(y - 1.5 * r)), min(high, int(y + 1.5 * r) + 2)
    part = grey[y0:y1, x0:x1]
    v, u = np.mgrid[y0:y1, x0:x1] + 0.5
    away = np.hypot(u - x, v - y)
    ink, paper = np.median(part[away < 0.5 * r]), np.median(part[(away > 1.25 * r) & (away < 1.5 * r)])
    if paper - ink < 10:
        return x, y
    weight = np.clip((paper - part) / (paper - ink) * 1.4 - 0.2, 0, 1) * (away < 1.3 * r)
    return float((weight * u).sum() / weight.sum()), float((weight * v).sum() / weight.sum())


def _slant(matrix: np.ndarray, wide: int, high: int) -> float:
    """About how far from straight above, from how much the scale differs from one way to the other in the middle of the token's place."""
    back = np.linalg.inv(matrix)
    at = np.array([[50.0, 50.0], [51.0, 50.0], [50.0, 51.0]])
    m, a, b = np.array(trace.moved(back, at))
    size = np.linalg.svd(np.column_stack([a - m, b - m]), compute_uv=False)
    return math.degrees(math.acos(min(1.0, size[1] / size[0])))


def find(rgb: np.ndarray) -> Optional[Found]:
    """The square in a photo. All its dots must be seen. None: it is not there."""
    grey = rgb.astype(float).mean(axis=2)
    by = max(1, math.ceil(max(grey.shape) / LOOK))
    h, w = (n // by * by for n in grey.shape)
    small = grey[:h, :w].reshape(h // by, by, w // by, by).mean(axis=(1, 3))
    for one, full in ((small, grey), (255 - small, 255 - grey)):    # or pale dots on a dark square
        things = _round_things(one)
        if len(things) <= 2 * MANY:
            continue
        got = _square(things[:, :2] * by, things[:, 2] * by * by, full)
        if got:
            return got
    return None


def _square(q: np.ndarray, area: np.ndarray, grey: np.ndarray) -> Optional[Found]:
    true, best = spots(), None
    for c in range(len(q)):
        away = np.linalg.norm(q - q[c], axis=1)
        alike = (area / area[c] > 0.5) & (area / area[c] < 2.0) & (away > 0) & (away < 8 * math.sqrt(area[c]))
        arms = [got for k in np.nonzero(alike)[0] if (got := _chain(q, area, c, int(k)))]
        for a in arms:
            for b in arms:
                u, v = q[a[1]] - q[c], q[b[1]] - q[c]
                if u[0] * v[1] - u[1] * v[0] < 0.4 * np.linalg.norm(u) * np.linalg.norm(v):     # y is a quarter turn from x, never mirrored
                    continue
                dots = q[[c, *a[1:], *b[1:]]]
                off = np.linalg.norm(np.array(trace.moved(_homography(dots, true), dots)) - true, axis=1).max()
                if off < OFF * STEP and (best is None or off < best[0]):
                    best = off, dots, math.sqrt(area[c] / math.pi)
    if best is None:
        return None
    dots = np.array([_sharper(grey, x, y, best[2]) for x, y in best[1]])
    matrix = _homography(dots, true)
    off = np.linalg.norm(np.array(trace.moved(matrix, dots)) - true, axis=1).max()
    return Found(matrix, dots, float(off), _slant(matrix, *grey.shape[::-1])) if off < OFF * STEP else None


def flatten(rgb: np.ndarray, found: Found) -> tuple:
    """(picture, lines): the token's place in the square as seen from straight above, turned as little as possible, and two lines
    [(x0, y0, x1, y1, mm)] that say how large it is."""
    low, high = WIDE + FREE, ARM + BEYOND
    size = high - low
    a, b = found.dots[0], found.dots[MANY]
    k = min(FINE, max(4.0, math.dist(a, b) / (STEP * MANY)))        # as fine as the photo is
    n = int(round(size * k))
    k = n / size
    quarter = int(round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) / 90.0)) % 4
    u, v = np.meshgrid(np.arange(n) + 0.5, np.arange(n) + 0.5)
    at = np.column_stack([u.ravel() / k + low, v.ravel() / k + low])
    x, y = np.array(trace.moved(np.linalg.inv(found.matrix), at)).T.reshape(2, n, n) - 0.5
    tall, wide = rgb.shape[:2]
    x, y = np.clip(x, 0, wide - 1.001), np.clip(y, 0, tall - 1.001)
    i, j = x.astype(int), y.astype(int)
    fx, fy = (x - i)[..., None], (y - j)[..., None]
    out = (rgb[j, i] * (1 - fx) + rgb[j, i + 1] * fx) * (1 - fy) + (rgb[j + 1, i] * (1 - fx) + rgb[j + 1, i + 1] * fx) * fy
    out = np.rot90(np.rint(out).astype(np.uint8), -quarter)
    edge, a, b = n - 1.5 * k, (n - RULE * k) / 2, (n + RULE * k) / 2
    return np.ascontiguousarray(out), [(a, edge, b, edge, RULE), (edge, a, edge, b, RULE)]
