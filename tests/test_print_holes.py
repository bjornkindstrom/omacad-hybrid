"""Holes for printing: screw and insert sizes, and the drop shape of lying holes, as mesh and as exact body."""
import math

import manifold3d as m3d
import numpy as np
import pytest

from omacad.model.document import Document
from omacad.model.features.hole import HoleFeature, drop_tool, hole_profile
from omacad.model.print_holes import FITS, SIZES, hole_values, lies_down, recognise, sizes_for

DROP = (math.pi * 0.75 + 1.0)        # area of a drop of radius 1: three quarters of a circle and the roof's square
SHAPES = [dict(), dict(tip="angle"), dict(chamfer_depth=1.0), dict(hole_type="counterbore", cb_diameter=10.0, cb_depth=3.0),
          dict(hole_type="counterbore", cb_diameter=10.0, cb_depth=3.0, chamfer_depth=1.0),
          dict(hole_type="countersink", cs_diameter=10.0)]


def frustum(r1, r2, h):
    return h / 3.0 * (r1 * r1 + r1 * r2 + r2 * r2)


def volume(shape, r=2.5, depth=10.0):
    """The drop drill's volume below the surface."""
    v = r * r * depth
    kind = shape.get("hole_type", "simple")
    if shape.get("tip") == "angle":
        v += frustum(r, 0, r / math.tan(math.radians(59.0)))
    if kind == "counterbore":
        v += (25.0 - r * r) * 3.0
        if shape.get("chamfer_depth"):
            v += frustum(6.0, 5.0, 1.0) - 25.0
    elif kind == "countersink":
        v += frustum(5.0, r, 5.0 - r) - r * r * (5.0 - r)
    elif shape.get("chamfer_depth"):
        v += frustum(r + 1, r, 1.0) - r * r
    return v * DROP


@pytest.mark.parametrize("fit", [f for f, _ in FITS])
def test_sizes_are_recognised_again(fit):
    for size in sizes_for(fit):
        values = hole_values(fit, size, 0.2)
        assert recognise(values, 0.2) == (fit, size)
        assert recognise({**values, "diameter": values["diameter"] + 0.05}, 0.2) is None
        s = SIZES[size]
        assert values["diameter"] > float(size[1:])
        assert s.head > s.clearance and s.flat_head > s.clearance


def test_only_lying_holes_need_a_roof():
    assert lies_down((1, 0, 0)) and lies_down((0, -3, 1))
    assert not lies_down((0, 0, 1)) and not lies_down((0, 0, -2)) and not lies_down((0.5, 0, 1))


@pytest.mark.parametrize("shape", SHAPES)
def test_drop_drill_has_the_right_volume(shape):
    args = dict(kind=shape.get("hole_type", "simple"), diameter=5.0, depth=10.0,
                **{k: v for k, v in shape.items() if k != "hole_type"})
    tool = drop_tool(hole_profile(**args), 2.5, segments=512)
    below = tool.trim_by_plane((0, 0, -1), 0.0)
    assert below.volume() == pytest.approx(volume(shape), rel=2e-3)
    assert len(tool.decompose()) == 1


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("normal", [(1, 0, 0), (0, -1, 0)])
def test_lying_hole_in_a_body(shape, normal, exact, monkeypatch):
    from omacad.model import brep
    if exact and not brep.available():
        pytest.skip("no OpenCascade")
    monkeypatch.setattr(brep, "active", lambda: exact)
    doc = Document()
    doc.add_box(40, 40, 30)
    body = next(iter(doc.bodies.values()))
    assert (body.brep is not None) == exact
    lo, hi = np.array(body.manifold.bounding_box()).reshape(2, 3)
    origin = (lo + hi) / 2
    axis = int(np.argmax(np.abs(normal)))
    origin[axis] = hi[axis] if normal[axis] > 0 else lo[axis]
    before = body.manifold.volume()
    doc.add_hole([{"origin": origin.tolist(), "normal": list(normal)}], diameter=5.0, depth=10.0, teardrop=True, **shape)
    body = next(iter(doc.bodies.values()))
    assert (body.brep is not None) == exact          # not the mesh drill as a way out
    assert before - body.manifold.volume() == pytest.approx(volume(shape), rel=0.02)
    # the roof points up: material is gone right above the round part, and not below it
    inside = origin - np.array(normal, dtype=float) * 5.0
    probe = lambda dz: m3d.Manifold.cube((0.1, 0.1, 0.1), True).translate(tuple(inside + [0, 0, dz]))
    assert (body.manifold ^ probe(2.5 * 1.2)).is_empty()
    assert not (body.manifold ^ probe(-2.5 * 1.2)).is_empty()


def test_print_check_finds_no_overhang_in_a_drop_hole():
    from omacad.model.print_check import overhangs
    for teardrop, clean in ((False, False), (True, True)):
        tool = HoleFeature("h", "h", [{"origin": [0, 0, 0], "normal": [1, 0, 0]}], teardrop=teardrop, through=False)

        class Doc:
            bodies = {}
        solid = m3d.Manifold.cube((8, 40, 40), True).translate((-4, 0, 0)) - tool.tools(Doc)[0]
        mesh = solid.to_mesh()
        tris = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts)]
        steep = tris[overhangs(tris, 45.0)]
        steep = steep[steep[:, :, 2].min(axis=1) > -19.9]           # not the underside on the plate
        assert (len(steep) == 0) == clean


def test_vertical_hole_stays_round_and_old_files_too():
    point = [{"origin": [0, 0, 0], "normal": [0, 0, 1]}]

    class Doc:
        bodies = {}
    round_, drop = (HoleFeature("h", "h", point, teardrop=t).tools(Doc)[0].volume() for t in (False, True))
    assert round_ == drop
    saved = HoleFeature("h", "h", point, teardrop=True).to_dict()
    assert HoleFeature.from_dict(saved).teardrop is True
    del saved["teardrop"]
    assert HoleFeature.from_dict(saved).teardrop is False
