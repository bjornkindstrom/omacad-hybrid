"""A plain click selects a face or an edge, the bar beside it offers the tools that take it, and Q (Press Pull) starts
the one that fits: Extrude for a profile, Offset Face for a face or a hole, Fillet for edges."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from omacad.ui import commands


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    from omacad.ui.main_window import MainWindow
    w = MainWindow()
    w.resize(1500, 900)
    w.show()
    w.doc.add_box(60, 40, 20)
    w.viewport.zoom_fit()
    app.processEvents()
    w.viewport.camera_ease.stop()
    yield w
    dlg = w.inspector.current_tool_dlg
    if dlg is not None:
        dlg.reject()
    w.doc.is_dirty = False
    w.hide()
    w.deleteLater()
    app.processEvents()


def mouse(vp, kind, x, y, button=Qt.MouseButton.LeftButton, mods=Qt.KeyboardModifier.NoModifier):
    held = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else button
    return QMouseEvent(kind, QPointF(x, y), vp.mapToGlobal(QPointF(x, y)), button, held, mods)


def hover(vp, x, y):
    vp.mouseMoveEvent(mouse(vp, QEvent.Type.MouseMove, x, y, Qt.MouseButton.NoButton))


def click(vp, x, y, mods=Qt.KeyboardModifier.NoModifier):
    hover(vp, x, y)
    vp.mousePressEvent(mouse(vp, QEvent.Type.MouseButtonPress, x, y, mods=mods))
    vp.mouseReleaseEvent(mouse(vp, QEvent.Type.MouseButtonRelease, x, y, mods=mods))


def escape(vp):
    vp.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))


def top_face(w):
    return max(next(iter(w.doc.bodies.values())).faces, key=lambda f: f.origin[2] * f.normal[2])


def on_face(w):
    return w.viewport.world_to_screen(np.asarray(top_face(w).tris, dtype=float).reshape(-1, 3).mean(axis=0))


def on_edge(w, which=0):
    """The middle of a top edge that is not hidden."""
    vp = w.viewport
    body = next(iter(w.doc.bodies.values()))
    found = []
    for e in vp._edges_of_face(top_face(w), body):
        x, y = vp.world_to_screen((np.asarray(e.p0) + np.asarray(e.p1)) / 2)
        if vp._pick_edge(x, y, reach=4.0) is not None:
            found.append((x, y))
    return found[which]


def names(bar):
    return list(bar.buttons())


def test_click_on_a_face_shows_its_tools(window):
    vp = window.viewport
    click(vp, *on_face(window))
    assert len(vp.selected_faces) == 1 and not vp.selected_edges
    assert vp.solid_bar.isVisible()
    assert names(vp.solid_bar) == [commands.label(c) for c in commands.SELECTION_BAR["face"]]
    assert "press_pull" in window.ribbon.suggested and "create_sketch" in window.ribbon.suggested


def test_click_near_an_edge_selects_the_edge_and_shift_adds(window):
    vp = window.viewport
    click(vp, *on_edge(window))
    assert len(vp.selected_edges) == 1 and not vp.selected_faces
    assert names(vp.solid_bar) == ["Fillet", "Chamfer", "Select Similar"]
    click(vp, *on_edge(window, 1), mods=Qt.KeyboardModifier.ShiftModifier)
    assert len(vp.selected_edges) == 2
    click(vp, *on_face(window))
    assert not vp.selected_edges and len(vp.selected_faces) == 1


def test_double_click_on_an_edge_takes_the_outline(window):
    vp = window.viewport
    x, y = on_edge(window)
    click(vp, x, y)
    vp.mouseDoubleClickEvent(mouse(vp, QEvent.Type.MouseButtonDblClick, x, y))
    assert len(vp.selected_edges) == 4 and vp.solid_bar.isVisible()


def test_escape_and_empty_click_let_go(window):
    vp = window.viewport
    click(vp, *on_edge(window))
    escape(vp)
    assert not vp.selected_edges and not vp.solid_bar.isVisible()
    click(vp, *on_face(window))
    click(vp, 420, vp.height() - 90)
    assert not vp.selected_faces and not vp.solid_bar.isVisible()


def test_bar_follows_the_model_and_hides_while_turning(window):
    vp = window.viewport
    click(vp, *on_face(window))
    before = vp.solid_bar.anchor
    vp.zoom_at(vp.width() * 0.3, vp.height() * 0.3, 0.8)
    vp.solid_bar.refresh()
    assert vp.solid_bar.isVisible() and vp.solid_bar.anchor != before
    x, y = on_face(window)
    vp.mousePressEvent(mouse(vp, QEvent.Type.MouseButtonPress, x, y))
    vp.mouseMoveEvent(mouse(vp, QEvent.Type.MouseMove, x + 40, y))
    assert not vp.solid_bar.isVisible()
    vp.mouseReleaseEvent(mouse(vp, QEvent.Type.MouseButtonRelease, x + 40, y))
    assert vp.solid_bar.isVisible() and len(vp.selected_faces) == 1


def test_bar_can_be_switched_off(window, monkeypatch):
    from omacad.ui.settings import get_settings
    manager = get_settings()
    monkeypatch.setattr(manager, "get", lambda key, *default, get=manager.get: False if key == "solid_context_bar" else get(key, *default))
    click(window.viewport, *on_face(window))
    assert window.viewport.selected_faces and not window.viewport.solid_bar.isVisible()


def test_press_pull_on_a_face_moves_it(window):
    vp = window.viewport
    click(vp, *on_face(window))
    window.command_actions["press_pull"].trigger()
    dlg = window.inspector.current_tool_dlg
    assert type(dlg).__name__ == "OffsetFaceDialog" and len(dlg.faces) == 1
    assert not vp.solid_bar.isVisible()
    dlg.spn_dist.setValue(5.0)
    dlg.accept()
    assert next(iter(window.doc.bodies.values())).manifold.volume() == pytest.approx(60 * 40 * 25, rel=1e-3)


def test_press_pull_on_edges_rounds_all_of_them(window):
    vp = window.viewport
    click(vp, *on_edge(window))
    click(vp, *on_edge(window, 1), mods=Qt.KeyboardModifier.ShiftModifier)
    window.prompt_press_pull()
    assert type(window.inspector.current_tool_dlg).__name__ == "RoundEdgesDialog"
    assert len(vp.selected_edges) == 2
    steps = len(window.doc.timeline.features)
    window.inspector.current_tool_dlg.accept()
    assert len(window.doc.timeline.features) == steps + 1
    assert not vp.selected_edges
    window.doc.undo()
    assert len(window.doc.timeline.features) == steps


def test_press_pull_on_a_profile_extrudes(window):
    sk = window.doc.start_sketch("XY")
    sk.add_rect((100.0, 100.0), (120.0, 120.0))
    window.on_finish_sketch()
    window.doc.selected_profile = (sk.sketch_id, 0)
    window.prompt_press_pull()
    assert type(window.inspector.current_tool_dlg).__name__ == "ExtrudeDialog"


def test_press_pull_with_nothing_selected_waits_for_a_click(window):
    vp = window.viewport
    vp.underMouse = lambda: False
    window.prompt_press_pull()
    assert vp.press_pull_armed and window.inspector.current_tool_dlg is None
    escape(vp)
    assert not vp.press_pull_armed
    window.prompt_press_pull()
    click(vp, *on_edge(window))
    assert not vp.press_pull_armed
    assert type(window.inspector.current_tool_dlg).__name__ == "RoundEdgesDialog" and len(vp.selected_edges) == 1


def test_press_pull_takes_what_the_pointer_rests_on(window):
    vp = window.viewport
    vp.underMouse = lambda: True
    hover(vp, *on_face(window))
    window.prompt_press_pull()
    dlg = window.inspector.current_tool_dlg
    assert type(dlg).__name__ == "OffsetFaceDialog" and len(dlg.faces) == 1


def test_hole_starts_on_the_selected_face(window):
    vp = window.viewport
    click(vp, *on_face(window))
    vp.solid_bar.buttons()["Hole"].click()
    dlg = window.inspector.current_tool_dlg
    assert type(dlg).__name__ == "HoleDialog" and dlg.plane is not None
    assert np.allclose(dlg.plane.normal, top_face(window).normal) and vp.hole_place_mode


def test_a_chosen_edge_is_let_go_when_the_body_changes(window):
    vp = window.viewport
    click(vp, *on_edge(window))
    window.doc.undo()
    assert not window.doc.bodies and not vp.selected_edges and not vp.solid_bar.isVisible()


def test_another_tool_does_not_inherit_the_edges(window):
    vp = window.viewport
    click(vp, *on_edge(window))
    window.prompt_box()
    assert not vp.selected_edges and not vp.solid_bar.isVisible()


@pytest.mark.parametrize("cid", sorted({c for row in commands.SELECTION_BAR.values() for c in row}))
def test_every_bar_command_exists_and_has_help(cid):
    from omacad.ui import help_topics
    assert commands.get(cid).signal
    assert cid in str(vars(help_topics))
