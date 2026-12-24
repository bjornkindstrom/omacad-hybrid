"""Select Similar: edges and faces alike on one body, for mesh bodies and exact ones."""
import numpy as np
import pytest
from shapely.geometry import Polygon

from omacad.model.document import Document
from omacad.model.sketch import SketchPlane
from omacad.model.similar import PARALLEL, POCKET, SAME_HEIGHT, SAME_SIZE, curved_surfaces, similar_edges, similar_faces


@pytest.fixture(params=[False, True], ids=["mesh", "exact"])
def plate(request, monkeypatch):
    """A 60 x 40 x 10 plate: four 5 mm through holes and a blind 8 mm one in the top, and a 12 x 8 x 4 pocket."""
    from omacad.model import brep
    if request.param and not brep.available():
        pytest.skip("no OpenCascade")
    monkeypatch.setattr(brep, "active", lambda: request.param)
    doc = Document()
    doc.add_box(60, 40, 10)
    body = next(iter(doc.bodies.values()))
    lo = np.array(body.manifold.bounding_box())[:3]
    at = lambda x, y: {"origin": (lo + [x, y, 10]).tolist(), "normal": [0, 0, 1]}
    doc.add_hole([at(5, 5), at(55, 5), at(5, 35), at(55, 35)], diameter=5.0, through=True)
    doc.add_hole([at(15, 20)], diameter=8.0, depth=6.0)
    sk = doc.start_sketch_on_plane(SketchPlane.from_face(
        np.array([0.0, 0.0, 1.0]), lo + [0, 0, 10]))
    u, v = sk.plane.world_to_uv(lo + [30, 15, 10])
    sk.add_rect((u, v), (u + 12, v + 8))
    doc.finish_sketch()
    size = [Polygon(p.exterior_pts, p.interior_holes).area for p in sk.profiles]       # the face's outline is there too
    doc.extrude_profile(sk.sketch_id, int(np.argmin(np.abs(np.array(size) - 96.0))), -4.0, "cut")
    return next(iter(doc.bodies.values()))


def edge(body, **want):
    return next(e for e in body.edges if all(abs(getattr(e, k) - v) < 1e-2 if isinstance(v, float) else getattr(e, k) == v
                                             for k, v in want.items()))


def test_rims_of_the_same_size(plate):
    found = similar_edges(edge(plate, kind="circle", radius=2.5), plate.edges)
    assert len(found[SAME_SIZE]) == 8 and {round(e.radius, 2) for e in found[SAME_SIZE]} == {2.5}


def test_straight_edges(plate):
    long = next(e for e in plate.edges if e.kind == "line" and abs(e.length - 60) < 1e-3)
    found = similar_edges(long, plate.edges)
    assert len(found[SAME_SIZE]) == 4
    assert len(found[PARALLEL]) == 8                      # and the pocket's four of 12 mm
    level = next(iter({round(float(e.p0[2]), 3) for e in [long]}))
    assert all(abs(float(e.polyline()[:, 2].mean()) - level) < 1e-3 for e in found[SAME_HEIGHT])


def test_hole_walls_of_the_same_size(plate):
    walls = curved_surfaces(plate)
    assert len(walls) == 5
    counts = sorted(len(similar_faces(tris, plate).get(SAME_SIZE, [None])) for _, tris in walls)
    assert counts == [1, 4, 4, 4, 4]


def test_flat_faces(plate):
    floor = min((f for f in plate.faces if f.normal[2] > 0.9 and abs(f.area - 96) < 0.5), key=lambda f: f.origin[2])
    found = similar_faces(floor, plate)
    assert len(found[PARALLEL]) == 4                      # top, bottom, both floors
    assert len(found[POCKET]) == 5
    side = next(f for f in plate.faces if abs(f.area - 600) < 1e-2)
    found = similar_faces(side, plate)
    assert len(found[SAME_SIZE]) == 2 and POCKET not in found


def test_a_blind_hole_with_its_bottom_is_a_pocket(plate):
    blind = next(tris for _, tris in curved_surfaces(plate) if SAME_SIZE not in similar_faces(tris, plate))
    found = similar_faces(blind, plate)[POCKET]
    assert len(found) == 2 and sum(hasattr(f, "normal") for f in found) == 1


def test_the_outside_of_a_plate_is_no_pocket(plate):
    top = max(plate.faces, key=lambda f: f.area * (f.normal[2] > 0.9))
    assert POCKET not in similar_faces(top, plate)


def test_an_outline_and_its_pieces_do_not_count_twice():
    from omacad.model.similar import pieces_only
    doc = Document()
    doc.add_box(30, 20, 10, outer_round=4.0)
    body = next(iter(doc.bodies.values()))
    edges = pieces_only(body.edges)
    kinds = [e.kind for e in edges]
    assert kinds.count("loop") == 0 or not any(k in ("line", "circle") for k in kinds)
    straight = next((e for e in edges if e.kind == "line" and abs(e.p0[2] - e.p1[2]) < 1e-6), None)
    if straight is not None:
        assert all(e.kind != "loop" for e in similar_edges(straight, body.edges)[SAME_HEIGHT])
