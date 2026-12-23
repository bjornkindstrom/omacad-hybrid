"""The live script preview shows bodies in the colours the script gave them (it was one see-through blue solid, so a
text laid flush in a plate could not be seen)."""
import numpy as np
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from omacad.scripting.runner import preview_run

SCRIPT = '''
NAME = "Label"
PARAMS = [{"name": "color", "type": "bool", "default": True}]

def run(ctx, params):
    import manifold3d as m3d
    ink = m3d.Manifold.cube((10, 10, 1)).translate((5, 5, 1))
    c = params["color"]
    plate = ctx.solid(m3d.Manifold.cube((20, 20, 2)) - ink, "plate", color=(0.9, 0.05, 0.05) if c else None)
    ctx.solid(ink, "ink", part_of=plate, color=(0.05, 0.8, 0.05) if c else None)
    ctx.solid(m3d.Manifold.cube((5, 20, 2)).translate((22, 0, 0)), "plain")
'''


@pytest.fixture
def script(tmp_path):
    path = tmp_path / "label.py"
    path.write_text(SCRIPT)
    return path


def test_preview_run_returns_the_solids_by_color(script):
    solid, res = preview_run(script)
    volumes = {rgb: round(s.volume(), 6) for s, rgb in res.colored}
    assert volumes == {(0.9, 0.05, 0.05): 700.0, (0.05, 0.8, 0.05): 100.0, None: 200.0}
    assert solid.volume() == pytest.approx(1000.0)
    assert preview_run(script, {"color": False})[1].colored == []


def test_colored_preview_mesh_and_pixels(script):
    app = QApplication.instance() or QApplication([])
    from omacad.ui.main_window import MainWindow
    win = MainWindow()
    try:
        vp = win.viewport
        solid, res = preview_run(script)
        vp.set_preview(solid, colored=res.colored)
        mesh = vp.preview_mesh
        assert sum(count for _, count, _ in mesh.color_ranges) == len(mesh.vertices) == len(mesh.normals)
        assert np.allclose(mesh.bounds_max, (27, 20, 2))
        if app.platformName() not in ("offscreen", "minimal"):
            win.resize(900, 700)
            win.show()
            vp.azimuth, vp.elevation, vp.distance = 0.0, 89.0, 60.0
            vp.target = np.array([13.0, 10.0, 0.0], dtype=np.float32)
            for _ in range(30):
                app.processEvents()
            img = vp.grabFramebuffer().convertToFormat(QImage.Format.Format_RGB888)
            a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 3]
            a = a.reshape(img.height(), img.width(), 3).astype(int)
            red = (a[..., 0] > 2 * a[..., 1] + 40) & (a[..., 0] > 2 * a[..., 2] + 40)
            green = (a[..., 1] > 2 * a[..., 0] + 40) & (a[..., 1] > 2 * a[..., 2] + 40)
            assert red.sum() > 2000 and green.sum() > 700
        vp.set_preview(solid)
        assert vp.preview_mesh.color_ranges is None
    finally:
        win.close()
