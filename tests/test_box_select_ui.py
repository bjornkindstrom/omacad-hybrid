"""Box selection in the 3D view (Ctrl+drag or B), Undo History (Ctrl+H) and a status line the Browser never covers."""
import os

import numpy as np
import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QMenu

from omacad.ui.viewport.box_select_mixin import segments_touch
from tests.test_press_pull_and_solid_bar_ui import click, escape, mouse, on_edge, window     # noqa: F401

# These read what OpenGL drew; CI runs the suite offscreen, without it.
needs_gl = pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") == "offscreen", reason="needs OpenGL")

CTRL = Qt.KeyboardModifier.ControlModifier


def drag(vp, a, b, mods=CTRL):
    vp.mousePressEvent(mouse(vp, QEvent.Type.MouseButtonPress, *a, mods=mods))
    vp.mouseMoveEvent(mouse(vp, QEvent.Type.MouseMove, *b, mods=mods))
    vp.mouseReleaseEvent(mouse(vp, QEvent.Type.MouseButtonRelease, *b, mods=mods))


def outline(vp, body):
    screen, _ = vp.project_points(np.asarray(body.render_mesh.vertices).reshape(-1, 3))
    return screen.min(axis=0), screen.max(axis=0)


def open_menu(vp):
    return next((m for m in vp.findChildren(QMenu) if m.isVisible()), None)


def choose(vp, start):
    menu = open_menu(vp)
    act = next(a for a in menu.actions() if a.text().startswith(start))
    text = act.text()
    act.trigger()
    menu.close()
    menu.deleteLater()
    return text


def around(window, margin=15):
    lo, hi = outline(window.viewport, next(iter(window.doc.bodies.values())))
    return tuple(lo - margin), tuple(hi + margin)


def test_segments_against_a_box():
    a = [(0, 0), (-5, 5), (-5, -5), (2, 2), (12, 0)]
    b = [(1, 1), (15, 5), (-1, 20), (3, 3), (12, 9)]
    assert segments_touch(a, b, (0, 0, 10, 10)).tolist() == [True, True, False, True, False]


def test_a_box_around_everything(window):
    vp = window.viewport
    drag(vp, *around(window))
    texts = [a.text() for a in open_menu(vp).actions()]
    assert texts[:3] == ["Edges (9)", "Flat faces (3)", "Bodies (1)"]
    assert "Edges (12)" in texts and "Flat faces (6)" in texts                    # hidden ones too
    choose(vp, "Edges")
    assert len(vp.selected_edges) == 9 and vp.solid_bar.isVisible()
    window.prompt_press_pull()
    assert type(window.inspector.current_tool_dlg).__name__ == "RoundEdgesDialog" and len(vp.selected_edges) == 9


def test_to_the_left_takes_what_it_touches(window):
    vp = window.viewport
    x, y = on_edge(window)
    drag(vp, (x - 6, y - 6), (x + 6, y + 6))
    assert open_menu(vp) is None                                                 # nothing is inside so small a box
    drag(vp, (x + 6, y + 6), (x - 6, y - 6))
    assert choose(vp, "Edges") == "Edges (1)"
    assert len(vp.selected_edges) == 1


def test_a_box_within_one_face_touches_that_face(window):
    vp = window.viewport
    lo, hi = around(window, 0)
    face = max(next(iter(window.doc.bodies.values())).faces, key=lambda f: f.origin[2] * f.normal[2])
    x, y = vp.world_to_screen(np.asarray(face.tris).reshape(-1, 3).min(axis=0) * 0.6 + np.asarray(face.tris).reshape(-1, 3).max(axis=0) * 0.4)
    drag(vp, (x + 5, y + 5), (x - 5, y - 5))
    assert choose(vp, "Flat faces") == "Flat faces (1)"
    assert vp.selected_faces[0][1].normal[2] > 0.9


def test_ctrl_click_and_plain_drag_are_as_before(window):
    vp = window.viewport
    x, y = on_edge(window)
    drag(vp, (x, y), (x, y))
    assert len(vp.selected_edges) == 1 and vp._rubber is None
    azimuth = vp.azimuth
    drag(vp, (30, 700), (130, 700), mods=Qt.KeyboardModifier.NoModifier)
    assert vp.azimuth != azimuth and open_menu(vp) is None


def test_b_arms_one_box_and_escape_lets_go(window):
    vp = window.viewport
    window.command_actions["box_select"].trigger()
    assert vp.box_armed
    escape(vp)
    assert not vp.box_armed
    window.command_actions["box_select"].trigger()
    drag(vp, *around(window), mods=Qt.KeyboardModifier.NoModifier)
    choose(vp, "Bodies")
    assert len(window.doc.selected_body_ids) == 1 and not vp.box_armed


def test_an_open_fillet_gets_the_edges(window):
    vp = window.viewport
    window.ribbon._emit_command("fillet")
    drag(vp, *around(window))
    assert open_menu(vp) is None and len(vp.selected_edges) == 9
    vp.edge_xray = True
    drag(vp, *around(window))
    assert len(vp.selected_edges) == 12


def test_holes_in_the_box(window):
    vp, doc = window.viewport, window.doc
    body = next(iter(doc.bodies.values()))
    top = max(body.faces, key=lambda f: f.origin[2] * f.normal[2])
    p = np.asarray(top.tris).reshape(-1, 3)
    lo, hi = p.min(axis=0), p.max(axis=0)
    doc.add_hole([{"origin": q.tolist(), "normal": [0, 0, 1]} for q in (lo + [12, 12, 0], hi - [12, 12, 0])],
                 diameter=8.0, through=True)
    drag(vp, *around(window))                                                    # only their rims can be seen, that is enough
    texts = [a.text() for a in open_menu(vp).actions()]
    assert texts.index("Holes and round faces (2)") < texts.index("Hidden ones too")
    assert choose(vp, "Holes") == "Holes and round faces (2)"
    assert len(vp.selected_faces) == 2 and vp.selection_context() == "curved_face"


def test_undo_history_menu_goes_straight_there(window):
    doc = window.doc
    doc.add_cylinder(3, 5)
    doc.add_sphere(4)
    window.command_actions["undo_history"].trigger()
    menu = next(m for m in window.findChildren(QMenu) if m.isVisible())
    texts = [a.text() for a in menu.actions()]
    assert texts == ["Start", "Box", "Cylinder", "Sphere   (now)"]
    menu.actions()[1].trigger()
    menu.close()
    assert len(doc.bodies) == 1
    assert doc.undo_history()[1] == 1 and "Box" in window.status_label.text()
    menu = window.show_undo_history()
    assert [a.text() for a in menu.actions()][2:] == ["Cylinder   (undone)", "Sphere   (undone)"]
    menu.actions()[3].trigger()
    menu.close()
    assert len(doc.bodies) == 3


@needs_gl
def test_the_browser_never_covers_the_status_lines(window):
    vp = window.viewport
    for i in range(12):
        window.doc.add_box(3 + i, 3, 3)
    window.browser.tree.expandAll()
    vp._on_viewport_resized(vp.size())
    QApplication.processEvents()
    panel = window.browser.geometry()
    for text in ("Ready.", "Hole: click to place points on the selected plane. " * 3):
        vp.hud_status.setText(text)
        vp.grabFramebuffer()
        rect = vp._status_text_rect
        assert rect.left() > panel.right() or rect.top() >= panel.bottom()


@needs_gl
def test_the_isolated_chip_can_be_clicked(window):
    vp, doc = window.viewport, window.doc
    doc.add_cylinder(3, 5)
    doc.select_body(next(iter(doc.bodies)))
    vp.toggle_isolate()
    vp.grabFramebuffer()
    at = vp._status_chip_rect.center()
    click(vp, at.x(), at.y())
    assert not vp.ghosted_body_ids
