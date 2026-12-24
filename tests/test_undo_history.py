"""Undo History: going straight to a state gives the same as undoing or redoing step by step."""
import pytest

from omacad.model.document import Document


def built():
    doc = Document()
    doc.add_box(20, 20, 10)
    doc.add_cylinder(4, 30)
    sk = doc.start_sketch("XY")
    before = sk.to_dict()
    sk.add_rect((0, 0), (5, 5))
    doc.record_sketch_change(sk, before)
    doc.finish_sketch()
    doc.add_sphere(6)
    doc.add_box(5, 5, 5)
    return doc


def shape(doc):
    return doc.snapshot(), sorted(round(b.manifold.volume(), 6) for b in doc.bodies.values())


def test_every_state_is_reached_from_every_other():
    doc = built()
    names, now = doc.undo_history()
    assert now == len(names) - 1 and names[0] == "Start" and names[1:3] == ["Box", "Cylinder"]
    states = {now: shape(doc)}
    while doc.undo_stack:
        doc.undo()
        states[len(doc.undo_stack)] = shape(doc)
    for goal in [now, 0, 2, now - 1, 1, now, 3, 0, now]:
        doc.go_to_undo_step(goal)
        assert doc.undo_history() == (names, goal)
        assert shape(doc) == states[goal], goal


def test_mixed_with_single_steps():
    doc = built()
    names, now = doc.undo_history()
    last = shape(doc)
    doc.go_to_undo_step(1)
    assert len(doc.bodies) == 1
    doc.redo()
    assert doc.undo_history() == (names, 2) and len(doc.bodies) == 2
    for _ in range(now - 2):
        doc.redo()
    assert shape(doc) == last


def test_a_new_change_drops_the_undone_steps():
    doc = built()
    doc.go_to_undo_step(1)
    doc.add_cone(3, 1, 5)
    names, now = doc.undo_history()
    assert names == ["Start", "Box", "Cone"] and now == 2


def test_steps_in_a_row_are_one_rebuild(monkeypatch):
    doc = Document()
    for i in range(6):
        doc.add_box(5 + i, 5, 5)
    calls = []
    real = doc.restore
    monkeypatch.setattr(doc, "restore", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    doc.go_to_undo_step(1)
    assert len(calls) == 1 and len(doc.bodies) == 1
    doc.go_to_undo_step(99)                       # past the end: as far as it goes
    assert len(doc.bodies) == 6
