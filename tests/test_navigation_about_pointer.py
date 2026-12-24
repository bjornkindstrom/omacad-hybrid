"""The wheel zooms towards the pointer and a drag orbits about the point under it: that point stays put on screen."""
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.ui import settings as settings_module


@pytest.fixture
def view(monkeypatch):
    QApplication.instance() or QApplication([])
    from omacad.ui.viewport.viewport import Viewport3D
    doc = Document()
    vp = Viewport3D(doc)
    vp.resize(1000, 700)
    doc.add_box(60, 40, 20)
    vp.on_document_changed()
    vp.zoom_fit()
    yield vp
    vp.deleteLater()


def setting(monkeypatch, **values):
    """Other values for this test only; the settings file is left alone."""
    manager = settings_module.get_settings()
    monkeypatch.setattr(manager, "get", lambda key, *default, get=manager.get: values[key] if key in values else get(key, *default))


def on_model(vp):
    """A point of the box that is seen well off the middle of the view, and where it is on screen."""
    body = next(iter(vp.doc.bodies.values()))
    top = max(body.faces, key=lambda f: f.normal[2])
    corner = np.asarray(top.tris, dtype=float).reshape(-1, 3)
    x, y = vp.world_to_screen(corner.mean(axis=0) + 0.8 * (corner[0] - corner.mean(axis=0)))
    point = vp._surface_under(x, y)
    assert point is not None and np.hypot(x - 500, y - 350) > 40
    return point, x, y


@pytest.mark.parametrize("projection", ["perspective", "orthographic"])
@pytest.mark.parametrize("factor", [0.9, 1.1])
def test_zoom_keeps_the_point_under_the_pointer(view, monkeypatch, projection, factor):
    setting(monkeypatch, view_projection=projection)
    point, x, y = on_model(view)
    before = view.distance
    for _ in range(12):
        view.zoom_at(x, y, factor)
    assert np.allclose(view.world_to_screen(point), (x, y), atol=0.5)
    assert (view.distance < before) == (factor < 1)


def test_zoom_in_reaches_a_surface_far_behind_the_view_centre(view):
    point, x, y = on_model(view)
    inv = np.linalg.inv(view.get_matrices()[1])
    view.target = (inv[:3, 3] - inv[:3, 2] * 6.0).astype(np.float32)      # the centre right in front of the eye
    view.distance = 6.0
    x, y = view.world_to_screen(point)
    for _ in range(60):
        view.zoom_at(x, y, 0.9)
    eye = np.linalg.inv(view.get_matrices()[1])[:3, 3]
    assert np.linalg.norm(eye - point) < 40
    assert np.allclose(view.world_to_screen(point), (x, y), atol=1.0)


def test_zoom_beside_the_model_and_in_a_sketch(view):
    view.zoom_at(5, 5, 0.9)
    assert np.isfinite(view.target).all()
    view.doc.start_sketch("XY")
    view.on_document_changed()
    view.azimuth, view.elevation = 0.0, 90.0
    uv = view.get_sketch_plane_uv(80, 90)
    view.zoom_at(80, 90, 0.8)
    assert np.allclose(view.get_sketch_plane_uv(80, 90), uv, atol=0.05)


def test_zoom_to_the_middle_when_switched_off(view, monkeypatch):
    setting(monkeypatch, zoom_to_cursor=False)
    target, distance = view.target.copy(), view.distance
    view.zoom_at(100, 100, 0.9)
    assert np.array_equal(view.target, target) and view.distance == pytest.approx(distance * 0.9)


def test_orbit_turns_about_the_point_under_the_pointer(view):
    point, x, y = on_model(view)
    view.begin_orbit(x, y)
    for _ in range(300):                       # a long drag must not drift
        view.orbit_by(3, 1)
    assert np.allclose(view.world_to_screen(point), (x, y), atol=0.5)


def test_orbit_beside_the_model_keeps_the_view_centre(view):
    target = view.target.copy()
    view.begin_orbit(3, 3)
    view.orbit_by(40, 10)
    assert np.array_equal(view.target, target)


def test_section_view_uses_what_is_left_of_the_body(view):
    view.azimuth, view.elevation = 0.0, 90.0       # from above
    body = next(iter(view.doc.bodies.values()))
    lo, hi = np.min([f.tris.min(axis=(0, 1)) for f in body.faces], axis=0), np.max([f.tris.max(axis=(0, 1)) for f in body.faces], axis=0)
    middle = (lo + hi) / 2
    x, y = view.world_to_screen(middle)
    assert view._surface_under(x, y)[2] == pytest.approx(hi[2], abs=1e-3)
    for flip in (False, True):
        view.section = {"normal": np.array([0.0, 0.0, 1.0]), "origin": middle, "offset": 0.0, "flip": flip}
        kept_top = view._section_keeps(np.array([*middle[:2], hi[2] - 0.1]))
        assert view._surface_under(x, y)[2] == pytest.approx(hi[2] if kept_top else middle[2], abs=1e-3)
