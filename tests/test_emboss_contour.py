"""Report 20261129-090455: attached wrapping from either side of a compound wall."""
from pathlib import Path

import numpy as np
import pytest

from omacad.io.exporter import Exporter
from omacad.model.document import Document
from omacad.model.sketch import SketchPlane
from omacad.model.features.emboss import EmbossFeature


@pytest.fixture(scope='module')
def reported():
    doc = Exporter.load_project(str(Path(__file__).parent / 'data' / 'emboss_front_back_contour.omacad'))
    doc.timeline.marker_index = 7
    doc.timeline.recompute(doc)
    for f in doc.timeline.features:
        if getattr(f, 'sketch', None):
            doc.sketches[f.sketch.sketch_id] = f.sketch
    return doc


@pytest.mark.parametrize('sketch_id,side', [('sketch_2', 1), ('sketch_3', -1)])
@pytest.mark.parametrize('depth', [-1., 1.])
def test_report_wraps_every_letter_on_the_near_wall(reported, sketch_id, side, depth):
    doc = reported
    sk = doc.sketches[sketch_id]
    ids = sk.text_profile_indices()
    feature = EmbossFeature('test', 'test', sketch_id, ids[0], depth, extra_profiles=ids[1:])
    tool = feature.build_solid(doc)
    body = doc.bodies['body_extrude_2'].manifold
    region = feature.region(doc, sk, ids)
    assert tool is not None
    assert len(tool.decompose()) == len(getattr(region, 'geoms', [region]))
    for letter in tool.decompose():
        assert (letter ^ body).volume() > 0.1
    assert len((body + tool).decompose()) == 1
    changed = (tool - body).volume() if depth > 0 else (tool ^ body).volume()
    assert changed == pytest.approx(region.area * abs(depth), rel=0.04)
    pts = np.asarray(tool.to_mesh().vert_properties)[:, :3]
    # The text bends round the ends, instead of staying on a plane or
    # landing on the opposite wall; its height remains unchanged.
    assert np.ptp(pts[:, 1]) > 35
    assert np.all(side * (pts[:, 1] - 25) > 0)
    assert (pts[:, 2].min(), pts[:, 2].max()) == pytest.approx(
        (sk.plane.origin[2] + region.bounds[1], sk.plane.origin[2] + region.bounds[3]), abs=1e-4)


@pytest.mark.parametrize('side', [-1, 1])
@pytest.mark.parametrize('inward', [False, True])
def test_cylinder_uses_nearest_side_regardless_of_plane_normal(side, inward):
    doc = Document()
    doc.add_cylinder(20., 40.)
    normal = np.array([float(side * (-1 if inward else 1)), 0., 0.])
    sk = doc.start_sketch_on_plane(SketchPlane.from_face(normal, [side * 30., 0., 0.]))
    anchor = (np.dot([0., 0., 20.], sk.plane.u_axis), np.dot([0., 0., 20.], sk.plane.v_axis))
    sk.add_text('HI', anchor, height=10., h_align='center', v_align='middle')
    doc.finish_sketch()
    ids = sk.text_profile_indices()
    feature = EmbossFeature('test', 'test', sk.sketch_id, ids[0], 1., extra_profiles=ids[1:])
    tool = feature.build_solid(doc)
    body = next(iter(doc.bodies.values())).manifold
    pts = np.asarray(tool.to_mesh().vert_properties)[:, :3]
    assert np.all(side * pts[:, 0] > 0)
    assert np.hypot(pts[:, 0], pts[:, 1]).max() == pytest.approx(21., abs=0.03)
    assert len((body + tool).decompose()) == 1


def test_saved_report_rebuilds_without_floating_letters():
    doc = Exporter.load_project(str(Path(__file__).parent / 'data' / 'emboss_front_back_contour.omacad'))
    assert not [(f.name, f.error) for f in doc.timeline.features if f.error]
    assert len(doc.bodies) == 1
    assert len(next(iter(doc.bodies.values())).manifold.decompose()) == 1
