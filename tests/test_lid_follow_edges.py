"""A slip-over lid whose cavity follows a filleted or chamfered rim (report 20261213-123132)."""
import math
import pytest
import manifold3d as m3d
from omacad.io.exporter import Exporter
from omacad.model.features.lid import LidFeature

REPORT = "tests/data/lid_follow_box.omacad"   # 50 x 50 x 25 box, 2 mm wall, top edges rounded 1 mm, lid with barbs


def _box(kind):
    doc = Exporter.load_project(REPORT)
    fillet = next(f for f in doc.timeline.features if f.feature_type == "fillet")
    fillet.kind = kind
    doc.timeline.recompute(doc)
    return doc.bodies["body_box_1"].manifold


def _cavity_edge(lid, z):
    """x of the lid's inner wall in the middle of the +X side, at height z."""
    return (lid.slice(z) ^ m3d.CrossSection.square((10, 0.2)).translate((20, -0.1))).bounds()[0]


@pytest.mark.parametrize("kind", ["fillet", "chamfer"])
def test_cavity_follows_the_rim_with_the_clearance(kind):
    box = _box(kind)
    c = 0.25
    plain = LidFeature("l", "l", "b", clearance=c).build(box)
    lid = LidFeature("l", "l", "b", clearance=c, follow_edges=True).build(box)
    assert lid.status() == m3d.Error.NoError and len(lid.decompose()) == 1
    assert (lid ^ box).volume() == pytest.approx(0, abs=1e-9)
    assert lid.volume() > plain.volume() + 10            # the gap over the rounded rim is filled
    assert lid.bounding_box() == pytest.approx(plain.bounding_box())
    assert _cavity_edge(plain, 25.1) == pytest.approx(25 + c)
    # at height z the smooth cavity wall clears everything of the box above z - c by c, so the lid slides straight on
    for z in (24.90, 25.00, 25.10):
        d = z - c - 24                                    # height into the 1 mm rounding
        wall = 24 + (math.sqrt(1 - d * d) if kind == "fillet" else 1 - d)
        assert _cavity_edge(lid, z) == pytest.approx(wall + c, abs=0.01)
    assert _cavity_edge(lid, 22) == pytest.approx(25 + c)  # below the rounding the skirt is unchanged


def test_cavity_and_grip_transitions_are_smooth_without_staircase_terraces():
    """Regression for report 20261213-125229: neither the rim-following cavity nor the barbs/groove may leave
    horizontal staircase steps along sloped or curved transitions."""
    from omacad.model.kernel import CadKernel
    doc = Exporter.load_project(REPORT)
    feat = next(f for f in doc.timeline.features if f.feature_type == "lid")
    feat.follow_edges = True
    feat.groove = True
    doc.timeline.recompute(doc)
    box = doc.bodies["body_box_1"].manifold
    lid = doc.bodies["body_" + feat.feature_id].manifold
    assert (lid ^ box).volume() == pytest.approx(0, abs=1e-9)
    for solid, (lo, hi), allowed in (
        (lid, (24.26, 25.24), 0),   # rounded cavity curve has zero horizontal crease lines
        (lid, (20.45, 21.80), 0),   # barb lead-in ramp has zero intermediate step lines
        (lid, (21.90, 22.35), 0),   # barb 45-degree catch slope has zero intermediate step lines
        (box, (22.15, 22.60), 0),   # groove 45-degree ceiling slope has zero intermediate step lines
    ):
        segs = CadKernel.extract_render_mesh(solid).drawn_edges(False).reshape(-1, 2, 3)
        steps = [s for s in segs if abs(s[0, 2] - s[1, 2]) < 1e-4 and lo < s[0, 2] < hi]
        assert len(steps) == allowed


def test_follow_works_with_grips_and_old_lids_stay_straight():
    doc = Exporter.load_project(REPORT)
    feat = next(f for f in doc.timeline.features if f.feature_type == "lid")
    assert feat.follow_edges is False                       # saved before the option: unchanged shape
    feat.follow_edges = True
    doc.timeline.recompute(doc)
    lid = doc.bodies["body_" + feat.feature_id].manifold
    assert len(lid.decompose()) == 1
    assert _cavity_edge(lid, 25.1) < 25
    again = Exporter.load_project(REPORT)
    Exporter.apply_dict(again, Exporter.document_to_dict(doc))
    assert next(f for f in again.timeline.features if f.feature_type == "lid").follow_edges is True
