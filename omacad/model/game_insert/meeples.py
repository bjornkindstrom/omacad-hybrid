"""Figures and odd pieces as they are drawn: meeples with the sizes that were measured, lying in their compartment.

Only pictures: how much room they get is worked out in `plan` and `design` from their sizes and number."""
import itertools
import math
from functools import lru_cache
from typing import List, NamedTuple, Tuple

import manifold3d as m3d
import numpy as np

from omacad.model.game_insert import plan as P

HALF = [(0.17, 0.19), (0.36, 0.12), (0.50, 0.03), (0.50, -0.12), (0.42, -0.16), (0.27, -0.14), (0.31, -0.25), (0.46, -0.44),
        (0.44, -0.50), (0.13, -0.50), (0.09, -0.45), (0.0, -0.32)]      # right side below the head: arm, leg, between the legs
SPACE = 0.6                 # mm between two of them
MOST = 150                  # more are not drawn


class Lying(NamedTuple):
    """One piece in a compartment: its middle, and which of its own sides (0 width, 1 height, 2 depth) lies along x, y and z."""
    x: float
    y: float
    z: float
    axes: Tuple[int, int, int]


@lru_cache(maxsize=1)
def outline() -> tuple:
    """A meeple seen from the front, 1 wide and 1 high around the middle, counterclockwise."""
    head = [(0.2 * math.sin(a), 0.31 + 0.19 * math.cos(a)) for a in np.linspace(0.0, 2.1, 9)]
    right = head + HALF
    ring = np.array(right + [(-x, y) for x, y in reversed(right) if x > 1e-9])
    for _ in range(2):                                      # rounded corners
        after = np.roll(ring, -1, axis=0)
        ring = np.stack([0.8 * ring + 0.2 * after, 0.2 * ring + 0.8 * after], axis=1).reshape(-1, 2)
    low, high = ring.min(axis=0), ring.max(axis=0)
    ring = (ring - (low + high) / 2) / (high - low)         # the measured sizes are its widest
    return tuple(map(tuple, ring[::-1].tolist()))


def sizes(cell) -> Tuple[float, float, float]:
    """Width, height and depth of one that stands."""
    return cell["w"], cell["l"], cell["h"]


def lay(cell, wide: float, deep: float, high: float, flat: bool = False) -> List[Lying]:
    """They lie side by side and in layers around the middle of a room: flat when all can, else as most of them fit.
    `flat`: rather some of them with the face up, to be known from above, than all of them."""
    size, count = sizes(cell), min(int(cell["count"]), MOST)
    best = None
    for axes in sorted(itertools.permutations(range(3)), key=lambda a: size[a[2]]):
        a, b, c = (size[i] for i in axes)
        nx, ny, nz = (int((room + SPACE + 1e-6) / (one + SPACE)) for room, one in ((wide, a), (deep, b), (high, c)))
        fits = min(count, nx * ny * nz)
        rank = flat and axes[2] == 2, fits, -c
        if fits and (best is None or rank > best[0]):
            best = rank, axes, nx, ny
    if best is None:
        return []
    (_, fits, _), axes, nx, ny = best
    nx = min(nx, fits)
    ny = min(ny, math.ceil(fits / nx))
    up = size[axes[2]]
    return [Lying(wide * ((i % nx + 0.5) / nx - 0.5), deep * (0.5 - (i // nx % ny + 0.5) / ny),
                  i // (nx * ny) * (up + SPACE / 4) + up / 2, axes) for i in range(fits)]


@lru_cache(maxsize=256)
def _one(size, axes) -> m3d.Manifold:
    w, h, d = size
    turn = np.zeros((3, 4))
    for to, own in enumerate(axes):
        turn[to, own] = 1.0
    return m3d.CrossSection([outline()]).scale([w, h]).extrude(d).translate([0, 0, -d / 2]).transform(turn)


def colors(plan, tray, many: int, copy_no: int = 0) -> List[Tuple[float, float, float]]:
    """One for each of `many` pieces: the player's own in a tray of their own, else they are shared out among the players."""
    rgb = P.players_rgb(plan)
    if tray["per_player"]:
        return [rgb[copy_no % len(rgb)]] * many
    return [rgb[i * len(rgb) // many if many >= len(rgb) else i] for i in range(many)]


def solids(plan, tray, cell, room, copy_no: int = 0) -> List[Tuple[m3d.Manifold, tuple]]:
    """[(pieces of one colour, the colour)] in a room of this size, around its middle and from z = 0."""
    size, lying, out = tuple(map(float, sizes(cell))), lay(cell, *room), {}
    for piece, color in zip(lying, colors(plan, tray, len(lying), copy_no)):
        out.setdefault(color, []).append(_one(size, piece.axes).translate([piece.x, piece.y, piece.z]))
    return [(m3d.Manifold.compose(some), color) for color, some in out.items()]


def seen_from_above(cell, piece: Lying) -> List[Tuple[float, float]]:
    """The outline of one piece around its middle."""
    size, (a, b, up) = sizes(cell), piece.axes
    if up != 2:                                             # it stands, or lies on its side
        x, y = size[a] / 2, size[b] / 2
        return [(-x, -y), (x, -y), (x, y), (-x, y)]
    return [(p[a] * size[a], p[b] * size[b]) for p in outline()]


def room(plan, tray, well: P.Well, h: float) -> Tuple[float, float, float]:
    """What is free for them in a compartment of a tray that is `h` high."""
    return well.width - 2.0, well.depth - 2.0, P.headroom(plan, tray, h) - 0.5
