"""Undo and redo keep the steps that did not change (and their checkpoints) instead of building the whole model again,
and give the same bodies as a build from nothing."""
from omacad.model.document import Document


def _doc():
    doc = Document()
    doc.add_box(20, 20, 10)
    doc.add_cylinder(4, 30)
    doc.timeline.recompute(doc)         # primitives in a new document have no checkpoints before the first rebuild
    return doc


def _volumes(doc):
    return {bid: round(b.manifold.volume(), 6) for bid, b in doc.bodies.items()}


def _fresh(doc):
    other = Document()
    from omacad.io.exporter import Exporter
    Exporter.apply_dict(other, doc.snapshot())
    return _volumes(other)


def test_undo_and_redo_build_only_the_changed_step():
    doc = _doc()
    first, second = doc.timeline.features
    solids = {bid: b.manifold for bid, b in doc.bodies.items()}
    doc.add_box(5, 5, 40)
    with_box = _volumes(doc)
    doc.undo()
    assert doc.timeline.features[0] is first and doc.timeline.features[1] is second
    assert all(doc.bodies[bid].manifold is m for bid, m in solids.items()) and len(doc.bodies) == 2
    doc.redo()
    assert _volumes(doc) == with_box == _fresh(doc)
    assert doc.timeline.features[0] is first


def test_undo_of_an_edit_rebuilds_from_that_step():
    doc = _doc()
    before = _volumes(doc)
    doc.edit_feature(0, length=50.0)
    assert _volumes(doc) != before
    doc.undo()
    assert _volumes(doc) == before == _fresh(doc)
    doc.redo()
    assert _volumes(doc) == _fresh(doc) != before


def test_a_changed_parameter_plane_or_owner_is_never_kept():
    doc = _doc()
    now = doc.snapshot()
    assert Document._unchanged_steps(now, doc.snapshot()) == 2
    for change in (lambda s: s["parameters"].append({"name": "w", "expr": "3", "comment": ""}),
                   lambda s: s["construction_planes"].update(p={"origin": [0, 0, 1]}),
                   lambda s: s["object_history"]["markers"].update(x="y"),
                   lambda s: s.update(active_sketch="sketch_1")):
        then = doc.snapshot()
        change(then)
        assert Document._unchanged_steps(now, then) == 0
    then = doc.snapshot()
    then["object_history"]["owners"][doc.timeline.features[1].feature_id] = "object_other"
    assert Document._unchanged_steps(now, then) == 1


def test_a_failed_operation_still_rebuilds_everything():
    """The step objects may be half changed after an error, so nothing is kept then."""
    doc = _doc()
    first = doc.timeline.features[0]
    doc.restore(doc.snapshot())
    assert doc.timeline.features[0] is not first
