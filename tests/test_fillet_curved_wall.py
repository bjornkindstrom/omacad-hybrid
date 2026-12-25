"""Fillet/chamfer on an outside edge where a flat cut meets a round wall (report 20261225-165859)."""
import math
from pathlib import Path

import manifold3d as m3d
import numpy as np
import pytest
from shapely.geometry import Polygon

from omacad.io.exporter import Exporter
from omacad.model.curved_wall_round import curved_wall_tool
from omacad.model.features.base import Body

REPORT = Path(__file__).parent / "data" / "fillet_beside_round_hole.omacad"
R, H, TOP, CX, CY = 7.5, 5.0, 10.0, 10.0, 12.0       # a round groove, its centre 2 mm above the block's top
CORNER = np.array([CX - math.sqrt(R * R - (CY - TOP) ** 2), TOP])


def _grooved_block():
    block = m3d.Manifold.cube((30.0, TOP, H)).translate((-5.0, 0.0, 0.0))
    turn = math.degrees(math.atan2(*(CORNER - (CX, CY))[::-1]))      # a corner of the facets lies on the edge
    return block - m3d.Manifold.cylinder(H + 2, R, circular_segments=720).rotate((0, 0, turn)).translate((CX, CY, -1.0))


def _edges(solid):
    body = Body("b", "b", solid)
    body.update_render_mesh()
    return body.edges


def _groove_edge(solid):
    edge = min((e for e in _edges(solid) if e.kind == "line"),
               key=lambda e: max(np.linalg.norm(p[:2] - CORNER) for p in (e.p0, e.p1)))
    assert edge.convex and np.linalg.norm(edge.p0[:2] - CORNER) < 1e-3
    return edge


def _segment(chord):
    """Area between the groove's wall and a chord of it."""
    a = 2.0 * math.asin(chord / (2.0 * R))
    return R * R * (a - math.sin(a)) / 2.0


def _angle(p, a, b):
    u, v = a - p, b - p
    return math.acos(float(u @ v) / float(np.linalg.norm(u) * np.linalg.norm(v)))


def test_fillet_beside_a_round_wall_takes_exactly_the_corner():
    solid, r = _grooved_block(), 1.0
    ball = np.array([CX - math.sqrt((R + r) ** 2 - (CY - TOP + r) ** 2), TOP - r])
    on_top, wall = ball + (0.0, r), np.array([CX, CY]) + (ball - (CX, CY)) * R / (R + r)
    exact = (Polygon([CORNER, on_top, ball, wall]).area - r * r * _angle(ball, on_top, wall) / 2.0
             - _segment(np.linalg.norm(wall - CORNER)))
    tool = curved_wall_tool(solid, _groove_edge(solid), r, "fillet")
    assert (solid ^ tool).volume() / H == pytest.approx(exact, abs=1e-3)


def test_chamfer_beside_a_round_wall_ends_on_the_wall():
    solid, size = _grooved_block(), 1.0
    a = 2.0 * math.asin(size / (2.0 * R))
    spoke = CORNER - (CX, CY)
    wall = np.array([CX, CY]) + np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]) @ spoke
    exact = Polygon([CORNER, CORNER - (size, 0.0), wall]).area - _segment(size)
    tool = curved_wall_tool(solid, _groove_edge(solid), size, "chamfer")
    assert (solid ^ tool).volume() / H == pytest.approx(exact, abs=1e-3)


def test_flat_walls_keep_the_ordinary_tool():
    cube = m3d.Manifold.cube((10.0, 10.0, 10.0))
    lines = [edge for edge in _edges(cube) if edge.kind == "line"]
    assert len(lines) == 12
    assert all(curved_wall_tool(cube, edge, 2.0, "fillet") is None for edge in lines)


def test_a_wall_too_thin_for_the_ball_keeps_the_ordinary_tool():
    solid = _grooved_block()
    thin = solid.trim_by_plane((0.0, 1.0, 0.0), TOP - 1.2)          # 1.2 mm left below the top: no room for radius 1
    edge = _groove_edge(solid)
    alone = thin.trim_by_plane((-1.0, 0.0, 0.0), -5.0)              # nothing of it holds the ball
    assert curved_wall_tool(solid, edge, 1.0, "fillet") is not None
    assert curved_wall_tool(alone, edge, 1.0, "fillet") is None
    assert curved_wall_tool(thin, edge, 1.0, "fillet") is None


@pytest.mark.parametrize("kind, turn", [("fillet", 15.0), ("chamfer", 75.0)])
def test_the_report_has_no_shards_beside_the_holes(kind, turn):
    doc = Exporter.load_project(str(REPORT))
    step = doc.timeline.features[-1]
    step.kind = kind
    doc.timeline.clear_cache()
    doc.timeline.recompute(doc)
    solid = next(iter(doc.bodies.values())).manifold
    assert step.skipped == 0 and solid.status().name == "NoError" and len(solid.decompose()) == 1
    (ring,) = solid.slice(12.5).to_polygons()
    pts = np.asarray(Polygon(ring).simplify(1e-3).exterior.coords)[:-1]
    ahead, back = np.roll(pts, -1, axis=0) - pts, pts - np.roll(pts, 1, axis=0)
    cross = back[:, 0] * ahead[:, 1] - back[:, 1] * ahead[:, 0]
    turns = np.degrees(np.abs(np.arctan2(cross, np.einsum("ij,ij->i", back, ahead))))
    mouths = pts[:, 1] > 4.0                    # where the cuts open the holes; a shard folds back on itself
    assert turns[mouths].max() < turn
