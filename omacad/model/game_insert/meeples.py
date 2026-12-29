"""Figures and odd pieces as they are drawn: meeples with the sizes that were measured, lying in their compartment.

Only pictures: `pieces` says how they lie, and `plan` and `design` give them the room for it."""
import math
from functools import lru_cache
from typing import List, NamedTuple, Tuple

import manifold3d as m3d
import numpy as np

from omacad.model.game_insert import figures
from omacad.model.game_insert import plan as P

HALF = [(0.17, 0.19), (0.36, 0.12), (0.50, 0.03), (0.50, -0.12), (0.42, -0.16), (0.27, -0.14), (0.31, -0.25), (0.46, -0.44),
        (0.44, -0.50), (0.13, -0.50), (0.09, -0.45), (0.0, -0.32)]      # right side below the head: arm, leg, between the legs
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


def lay(cell, wide: float, deep: float, high: float) -> List[Lying]:
    """All of them, as low as they can lie in this room and spread out over it. In a room that is too small: as many as fit."""
    size, count = sizes(cell), min(int(cell["count"]), MOST)
    got = figures.fitting(size, count, wide, deep, high)
    if got is None:
        fits = lambda some: some and figures.fitting(size, some, wide, deep, high)
        low, most = 0, count
        while most - low > 1:
            middle = (low + most) // 2
            low, most = (middle, most) if fits(middle) else (low, middle)
        got = fits(low)
        if not got:
            return []
    out, x0, y0 = [], -wide / 2, deep / 2
    for block in got.blocks:
        w, d = figures.extent(block, size)
        w = w + wide - got.w if got.along == "x" and block is got.blocks[-1] else w if got.along == "x" else wide
        d = d + deep - got.d if got.along == "y" and block is got.blocks[-1] else d if got.along == "y" else deep
        up, floor = size[block.axes[2]], block.across * block.deep
        out += [Lying(x0 + w * (i % block.across + 0.5) / block.across, y0 - d * (i // block.across % block.deep + 0.5) / block.deep,
                      i // floor * (up + figures.OVER) + up / 2, block.axes) for i in range(block.count)]
        x0, y0 = (x0 + w + figures.GAP, y0) if got.along == "x" else (x0, y0 - d - figures.GAP)
    return out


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
    return well.width - P.PIECE_EDGE, well.depth - P.PIECE_EDGE, P.headroom(plan, tray, h) - 0.5
