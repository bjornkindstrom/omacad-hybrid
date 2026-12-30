"""Game Insert: a loose heap is drawn as mixed tokens, inside its compartment and light enough to draw."""
import pytest

pytest.importorskip("PySide6")

from omacad.model.game_insert import pack
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import box_view, heap_picture
from omacad.ui import turn_view


@pytest.mark.parametrize("size", ((26.0, 26.0, 1.0), (26.0, 26.0, 18.0), (90.0, 60.0, 3.0), (120.0, 80.0, 40.0), (280.0, 280.0, 60.0),
                                  (260.0, 26.0, 20.0)))
def test_a_heap_stays_in_its_room_and_is_light(size):
    w, d, high = size
    shown = heap_picture.heap(*size)
    tokens = [s for s, color in shown if color != heap_picture.CORE]
    assert len(tokens) >= 3 and sum(len(s.decompose()) for s in tokens) >= 8
    assert sum(s.num_tri() for s, _ in shown) < 8000
    for solid, _color in shown:
        x0, y0, z0, x1, y1, z1 = solid.bounding_box()
        assert x0 >= -w / 2 - 1e-3 and x1 <= w / 2 + 1e-3 and y0 >= -d / 2 - 1e-3 and y1 <= d / 2 + 1e-3
        assert z0 >= -1e-3 and z1 <= high + 1e-3
    assert heap_picture.heap(*size) is shown                        # made once, not at every change elsewhere


def test_a_loose_heap_in_the_preview_has_several_colours():
    plan = {**P.default_plan(), "box": [200.0, 200.0, 60.0], "top": 0.0}
    P.new_tray(plan, "Bits", [P.new_cell("loose", dl=1.5)])
    assert pack.arrange(plan, 300) is None
    placed = P.settle(plan)
    a = next(a for a in placed if a.tray["cells"])
    shown = [(s, c) for s, c, place in box_view.contents(plan, placed) if place == a.index]
    assert len({c for _s, c in shown}) >= 4
    for solid, _color in shown:
        x0, y0, z0, x1, y1, z1 = solid.bounding_box()
        assert x0 > a.x0 and y0 > a.y0 and x1 < a.x1 and y1 < a.y1 and a.z < z0 and z1 < a.z + a.place["h"]


def test_a_change_only_works_out_what_is_new():
    from PySide6.QtWidgets import QApplication
    from omacad.model.game_insert import solids
    app = QApplication.instance() or QApplication([])
    plan = {**P.default_plan(), "box": [200.0, 200.0, 60.0], "top": 0.0}
    P.new_tray(plan, "Bits", [P.new_cell("loose", dl=1.5)])
    assert pack.arrange(plan, 300) is None
    placed, parts, view = P.settle(plan), solids.build(plan), box_view.BoxView()

    def shown(**how):
        view.show_insert(plan, placed, parts, **how)
        return {(b.name, tuple(b.color)): b.render_mesh for b in view.doc.bodies.values()}
    first, again, lifted = shown(), shown(), shown(lift=1.0)
    assert len(first) >= 6 and all(again[k] is mesh for k, mesh in first.items())
    assert any(lifted[k] is not mesh for k, mesh in first.items())
    for body in view.doc.bodies.values():                           # drawn where it is, also after a move
        x0, y0, z0, x1, y1, z1 = body.manifold.bounding_box()
        assert body.render_mesh.bounds_min == pytest.approx((x0, y0, z0), abs=1e-3)
        assert body.render_mesh.bounds_max == pytest.approx((x1, y1, z1), abs=1e-3)
    assert len(view._meshes) <= turn_view.MESHES
    view.deleteLater()
    app.processEvents()
