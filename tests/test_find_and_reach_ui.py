"""Command search (S), Repeat Last (.), Look At (N), Isolate (Shift+I) and Select Other (O)."""
import os

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.test_press_pull_and_solid_bar_ui import escape, top_face, window     # noqa: F401

# These read what OpenGL drew; CI runs the suite offscreen, without it.
needs_gl = pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") == "offscreen", reason="needs OpenGL")


def search_box(w):
    w.command_actions["command_search"].trigger()
    return w._command_search


def rows(box):
    return [box.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(box.list.count())]


def two_bodies(w):
    """A small box in front of the first one, seen from the front."""
    first = next(iter(w.doc.bodies.values()))
    w.doc.add_box(20, 10, 10)
    second = list(w.doc.bodies.values())[-1]
    w.viewport.set_view("FRONT")
    w.viewport.zoom_fit()
    w.viewport.camera_ease.stop()
    return first.body_id, second.body_id


def test_type_and_enter_runs_a_command(window):
    box = search_box(window)
    assert box.isVisible()
    QTest.keyClicks(box.edt, "fil")
    assert rows(box)[0] == "fillet"
    box.edt.setText("box")
    QTest.keyClick(box.edt, Qt.Key.Key_Return)
    dlg = window.inspector.current_tool_dlg
    assert not box.isVisible() and "Box" in dlg.windowTitle()


def test_search_lists_recent_first_and_only_what_works_here(window):
    window.ribbon._emit_command("shell")
    window.inspector.current_tool_dlg.reject()
    box = search_box(window)
    assert rows(box)[0] == "shell" and "trim" not in [t.cid for t in box._usable()]
    box.edt.setText("qqqq")
    QTest.keyClick(box.edt, Qt.Key.Key_Return)
    assert rows(box) == [None] and box.isVisible()
    box.hide()
    window.start_sketch_on_plane("XY")
    usable = [t.cid for t in box._usable()]
    assert "trim" in usable and "shell" not in usable


def test_repeat_last_starts_the_same_tool(window):
    window.ribbon.recent_commands = ()
    window.command_actions["repeat_last"].trigger()
    assert "no command" in window.status_label.text()
    window.ribbon._emit_command("box")
    window.command_actions["repeat_last"].trigger()               # the panel is still open
    assert "open tool" in window.status_label.text()
    window.inspector.current_tool_dlg.reject()
    window.ribbon._emit_command("look_at")                         # looking around does not count
    window.command_actions["repeat_last"].trigger()
    assert "Box" in window.inspector.current_tool_dlg.windowTitle()


def test_look_at_the_selected_face(window):
    vp = window.viewport
    side = next(f for f in next(iter(window.doc.bodies.values())).faces if f.normal[0] > 0.9)
    vp.select_face(side.body_id, side)
    window.command_actions["look_at"].trigger()
    assert (vp.azimuth, vp.elevation) == pytest.approx((90.0, 0.0))
    assert np.allclose(vp.target, np.asarray(side.tris).reshape(-1, 3).mean(axis=0), atol=1e-3)
    vp.clear_face_selection()
    vp.hover_face = top_face(window)
    vp.look_at_selection()
    assert vp.elevation == pytest.approx(89.9)
    vp.hover_face = None
    assert vp.look_at_selection() is False


def test_isolate_makes_the_rest_faint_and_click_through(window):
    vp, doc = window.viewport, window.doc
    first, second = two_bodies(window)
    doc.select_body(None)
    vp.toggle_isolate()
    assert not vp.ghosted_body_ids                                  # nothing was selected
    doc.select_body(second)
    window.command_actions["isolate"].trigger()
    assert vp.ghosted_body_ids == {first}
    assert not doc.bodies[first].pickable and doc.bodies[second].pickable
    assert vp.sketch_status_chip()[0].startswith("Isolated")
    doc.select_body(None)
    doc.add_cylinder(3, 5)                                          # rebuilt and new bodies: only the old one stays faint
    assert [b.ghost for b in doc.bodies.values()] == [True, False, False]
    if os.environ.get("QT_QPA_PLATFORM") != "offscreen":            # drawing needs OpenGL
        vp.grabFramebuffer()
    escape(vp)
    assert not vp.ghosted_body_ids and all(b.pickable for b in doc.bodies.values())


def test_isolate_ends_when_the_solid_bodies_go(window):
    vp, doc = window.viewport, window.doc
    _, second = two_bodies(window)
    doc.select_body(second)
    vp.toggle_isolate()
    doc.undo()
    assert not vp.ghosted_body_ids and all(b.pickable for b in doc.bodies.values())


def test_isolate_is_not_saved(window):
    vp, doc = window.viewport, window.doc
    first, second = two_bodies(window)
    before = repr(doc.bodies[first])
    doc.select_body(second)
    vp.toggle_isolate()
    assert "ghost" not in repr(doc.bodies[first]) and "ghost" not in before


def test_select_other_reaches_the_far_side(window):
    vp = window.viewport
    vp.set_view("FRONT")
    vp.camera_ease.stop()
    body = next(iter(window.doc.bodies.values()))
    x, y = vp.world_to_screen(np.asarray(body.render_mesh.vertices).reshape(-1, 3).mean(axis=0))
    texts = [t[0] for t in vp.things_under(x, y)]
    assert texts == [f"Front face · {body.name}", f"Back face · {body.name}", f"Body · {body.name}"]
    menu = vp.show_select_other(x, y)
    back = menu.actions()[1]
    back.hovered.emit()
    assert vp.hover_face.normal[1] > 0.9 and vp.hover_through         # shows through the front
    back.trigger()
    menu.close()
    assert len(vp.selected_faces) == 1 and vp.selected_faces[0][1].normal[1] > 0.9 and vp.hover_face is None
    assert not vp.hover_through
    menu = vp.show_select_other(x, y)
    menu.actions()[2].trigger()
    menu.close()
    assert window.doc.selected_body_ids and not vp.selected_faces


def test_select_other_names_a_hole(window):
    vp, doc = window.viewport, window.doc
    p = np.asarray(top_face(window).tris).reshape(-1, 3)
    middle = (p.min(axis=0) + p.max(axis=0)) / 2
    doc.add_hole([{"origin": middle.tolist(), "normal": [0, 0, 1]}], diameter=6.0, through=True)
    vp.set_view("FRONT")
    vp.camera_ease.stop()
    x, y = vp.world_to_screen(middle - [0, 0, 10])
    texts = [t[0].split(" · ")[0] for t in vp.things_under(x, y)]
    assert texts == ["Front face", "Hole ø6", "Back face", "Body"]


def test_select_other_away_from_the_model(window):
    assert window.viewport.show_select_other(2.0, 2.0) is None
    assert "pointer" in window.status_label.text()


@needs_gl
def test_a_hidden_face_is_lit_through_the_model(window):
    vp = window.viewport
    vp.set_view("FRONT")
    vp.camera_ease.stop()
    body = next(iter(window.doc.bodies.values()))
    x, y = vp.world_to_screen(np.asarray(body.render_mesh.vertices).reshape(-1, 3).mean(axis=0))
    back = next(t for t in vp.things_under(x, y) if t[0].startswith("Back"))
    colour = lambda: vp.grabFramebuffer().pixelColor(int(x * vp.devicePixelRatioF()), int(y * vp.devicePixelRatioF())).getRgb()[:3]
    vp._light_up("", "", None)
    before = colour()
    vp._light_up(*back[1:])
    assert max(abs(a - b) for a, b in zip(before, colour())) > 30
    vp._light_up("", "", None)
    assert colour() == before


def test_browser_lets_go_of_a_body_that_is_no_longer_selected(window):
    tree = window.browser.tree
    first, second = two_bodies(window)
    marked = lambda: {window.browser._item_key(i)[1] for i in tree.selectedItems() if window.browser._item_key(i)[0] == "body"}
    window.doc.select_body(first)
    window.doc.select_body(second)
    assert marked() <= {second}
    window.doc.select_body(None)
    assert not marked()
