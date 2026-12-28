#!/usr/bin/env python3
"""
Omacad - Native CAD for Omarchy
Entrypoint script.
"""

import sys
import os

# Ensure current directory is on PYTHONPATH
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtCore import QTimer

from omacad.ui.main_window import MainWindow


def selftest(out_file=None) -> int:
    """`Omacad.exe --selftest`: import everything the frozen app needs and check the bundled files, without a window.
    The release build runs this on Windows so a broken package is caught before anyone downloads it."""
    import importlib
    import pathlib
    def report(text: str) -> None:
        if out_file:      # the windowed Windows exe has no console, so the result goes to a file
            pathlib.Path(out_file).write_text(text, encoding="utf-8")
        else:
            print(text)

    try:
        _selftest_checks(importlib, pathlib)
    except Exception:
        import traceback
        report("selftest FAILED\n" + traceback.format_exc())
        return 1
    report("selftest ok")
    return 0


def _selftest_checks(importlib, pathlib) -> None:
    for mod in ("numpy", "manifold3d", "trimesh", "shapely", "python_solvespace", "PySide6.QtWidgets", "OpenGL.GL",
                "urllib.request", "ssl", "http.client", "email.message", "tomllib",
                "omacad.model.document", "omacad.io.exporter", "omacad.ui.theme", "omacad.rfc"):
        importlib.import_module(mod)
    from omacad.ui import theme
    assert len(theme.available_themes()) >= 10, "bundled themes are missing"
    assert (pathlib.Path(theme.THEMES_DIR).parent / "icon.svg").exists(), "assets are missing"
    from omacad.scripting import folder as script_folder
    assert script_folder.GUIDE.exists(), "the scripting guide (New Script with AI) is missing"
    assert list(script_folder.EXAMPLES.glob("*.py")), "the example scripts are missing"
    from omacad.hybrid_paths import STATE_DIR
    unpacked = getattr(sys, "_MEIPASS", None)
    assert not unpacked or pathlib.Path(unpacked) not in STATE_DIR.parents, "settings would be lost when the app closes"
    _selftest_brep()
    if sys.platform == "win32":
        from omacad import ai_agents
        ai_agents.selftest_windows()


def _selftest_brep() -> None:
    """B-rep bodies (OpenCascade) work in this build: a filleted box with the exact volume, meshed and exported."""
    import math
    import pathlib
    import tempfile
    from omacad.model import brep
    assert brep.available(), "OpenCascade is missing: " + brep.why_unavailable()
    was = brep.active()
    brep.set_enabled(True)
    try:
        from omacad.model.document import Document
        from omacad.io.exporter import Exporter
        doc = Document()
        doc.add_box(40, 30, 20)
        (body,) = doc.bodies.values()
        doc.add_fillet([e.ref() for e in body.edges], 3.0, "fillet")
        (body,) = doc.bodies.values()
        x, y, z, r = 34, 24, 14, 3.0
        exact = x * y * z + 2 * r * (x * y + y * z + x * z) + math.pi * r * r * (x + y + z) + 4 / 3 * math.pi * r ** 3
        assert body.is_brep and abs(brep.volume(body.brep) - exact) < 1e-6, "B-rep fillet gave the wrong volume"
        from omacad.model.brep import isolated
        assert not isolated.in_process(), "B-rep helper process did not start: " + isolated._no_helper
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "selftest.step"
            assert Exporter.export_all_to_step(doc, str(path)) and "CYLINDRICAL_SURFACE" in path.read_text(), \
                "exact STEP export failed"
    finally:
        brep.set_enabled(was)


def main():
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        sys.exit(selftest(sys.argv[i + 1] if len(sys.argv) > i + 1 else None))
    if "--check-script" in sys.argv:      # test-run a user script without a window (Scripts; the AI uses it too)
        from omacad.scripting.runner import check_script
        i = sys.argv.index("--check-script")
        out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv[:-1] else None
        sys.exit(check_script(sys.argv[i + 1], out) if len(sys.argv) > i + 1 else 2)
    if "--create-script-images" in sys.argv:
        from tools.create_script_images import main as create_images_main
        sys.exit(create_images_main([arg for arg in sys.argv[1:] if arg != "--create-script-images"]))
    # Set default OpenGL surface format with 4x MSAA anti-aliasing.
    # OpenGL 3.3 *Core* Profile: the viewport is modern GL only (VAO/VBO + GLSL 330), and Intel's
    # Windows driver gave GL_INVALID_OPERATION on every frame in the Compatibility Profile.
    fmt = QSurfaceFormat()
    fmt.setSamples(4)
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    QSurfaceFormat.setDefaultFormat(fmt)

    from omacad import applog
    applog.install()   # what the app prints and any error end up in problem reports

    # Initialize Qt Application
    app = QApplication(sys.argv)
    from omacad.ui.theme import BigIconStyle
    app.setStyle(BigIconStyle("Fusion"))  # larger menu/tree/tool icons
    app.setApplicationName("Omacad Hybrid")
    app.setOrganizationName("Omacad Hybrid")
    app.setDesktopFileName("omacad-hybrid")

    from omacad.ui import theme as _theme
    _theme.apply_saved_choice()   # a theme picked by hand in Settings, before any widget is styled

    # Create & Show Main Window
    window = MainWindow()
    
    window.show()
    from omacad import session
    from omacad.ui import busy_dialog
    busy_dialog.install(window)     # here, not in MainWindow: tests call the model on the main thread
    window.viewport.ASYNC_PREVIEW = True    # big previews read their mesh on a worker thread (latest one wins)
    window.start_autosave()
    if not getattr(sys, "frozen", False):
        window.start_restart_watch()    # running from source: a new version is picked up by itself
    from omacad.ui.settings import get_settings
    if get_settings().get("brep_bodies"):
        from omacad.model import brep
        brep.warm_up_later()        # OpenCascade loads while nobody waits for it, not on the first rebuild
    file_to_open = next((arg for arg in sys.argv[1:] if arg.endswith(".omacad") and os.path.exists(arg)), None)
    if session.RESUME_FLAG in sys.argv:
        window.restore_session()
    elif file_to_open:
        QTimer.singleShot(0, lambda: window.open_path(file_to_open))
    else:
        QTimer.singleShot(0, window.offer_autosave_resume)   # after a crash: get the unsaved work back
    from PySide6.QtWidgets import QLabel
    from omacad.viewport_accel import backend_name
    window.statusBar().addPermanentWidget(QLabel(f"Viewport picking: {backend_name().upper()}"))
    QTimer.singleShot(0, window.retry_requests)  # resume requests left by an interrupted upload
    request_retry_timer = QTimer(window)
    request_retry_timer.setInterval(5 * 60 * 1000)
    request_retry_timer.timeout.connect(window.retry_requests)
    request_retry_timer.timeout.connect(window.share_scripts)
    request_retry_timer.start()
    QTimer.singleShot(5000, window.share_scripts)  # new or changed own scripts go to the requests repo

    sys.exit(app.exec())


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()   # the frozen exe re-runs itself as the B-rep helper process (brep/isolated.py)
    main()
