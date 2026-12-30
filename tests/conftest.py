import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def cores_of_worker(cores, worker: int, workers: int) -> list:
    """The share of the processor cores one of several parallel test workers keeps to (at least two)."""
    size = max(2, len(cores) // workers)
    first = worker * size % len(cores)
    return [cores[(first + i) % len(cores)] for i in range(min(size, len(cores)))]


# Manifold starts one thread per core it may use. With a dozen pytest-xdist workers that was 200 threads on 16 cores,
# and tests of 8 s took 2 minutes. Must come before manifold3d is imported.
if os.environ.get("PYTEST_XDIST_WORKER", "").startswith("gw") and hasattr(os, "sched_setaffinity"):
    os.sched_setaffinity(0, cores_of_worker(sorted(os.sched_getaffinity(0)), int(os.environ["PYTEST_XDIST_WORKER"][2:]),
                                            int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1"))))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Tests never read or write the user's real settings (they also set the global curve smoothness)."""
    try:
        from omacad.ui import settings as settings_mod
    except Exception:   # CI installs only the modelling dependencies
        yield
        return
    monkeypatch.setattr(settings_mod, "_instance", settings_mod.SettingsManager(tmp_path / "settings.json"))
    settings_mod._instance._data["camera_animation"] = False   # tests read the camera at once (not saved to disk)
    settings_mod._instance._data["ui_animations"] = False      # and panels/buttons in their final state
    from omacad.model import solid_cache
    solid_cache.set_disk_dir(tmp_path / "solid_cache")         # never the user's cache, nothing kept between tests
    solid_cache.clear_memory()
    from omacad.model import quality
    quality.set_fast_view(False)    # exact volumes in tests: the model is built at the full curve smoothness
    yield
    quality.set_circle_segments(quality.DEFAULT_SEGMENTS)
    quality.set_fast_view(False)
    quality.set_interactive_mode(False)     # a test that ends mid-drag must not leave coarse curves for the next


@pytest.fixture(autouse=True, scope="session")
def never_ask_to_save():
    """Closing a test window with changes would open the modal "save changes?" box and hang the run: discard.
    Session-wide, because module-scoped window fixtures close their windows after per-test patches are undone.
    Tests of the question itself patch `_ask_save_changes` on MainWindow, which wins over this."""
    try:
        from omacad.ui.controllers.file_session import FileSessionMixin
    except Exception:   # CI installs only the modelling dependencies
        yield
        return
    original = FileSessionMixin._ask_save_changes
    FileSessionMixin._ask_save_changes = lambda self, name: "discard"
    yield
    FileSessionMixin._ask_save_changes = original


@pytest.fixture(autouse=True)
def no_unanswered_message_box(monkeypatch):
    """A message box nobody expected would wait forever for a click (it hung CI for hours): fail with its text instead.
    Tests that expect a box patch the same functions themselves, which wins over this."""
    try:
        from PySide6.QtWidgets import QMessageBox
    except Exception:
        yield
        return
    opened = []

    def refuse(kind):
        def box(parent=None, title="", text="", *args, **kwargs):
            opened.append(f"{kind}: {title}: {text}")
            return QMessageBox.StandardButton.NoButton
        return staticmethod(box)
    for kind in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, kind, refuse(kind))
    yield
    assert not opened, f"unexpected message box: {opened}"


@pytest.fixture(autouse=True, scope="module")
def close_windows_of_the_file():
    """Delete the windows a test file opened when it is done. They stayed alive for the rest of the run, and every
    theme switch in a later test restyled all of them: tests of 0.2 s took up to 2 minutes."""
    widgets = sys.modules.get("PySide6.QtWidgets")
    app = widgets.QApplication.instance() if widgets else None
    before = list(app.topLevelWidgets()) if widgets and isinstance(app, widgets.QApplication) else []
    yield
    widgets = sys.modules.get("PySide6.QtWidgets")
    app = widgets.QApplication.instance() if widgets else None
    if widgets is None or not isinstance(app, widgets.QApplication):
        return
    from PySide6.QtCore import QEvent
    from shiboken6 import isValid
    for w in app.topLevelWidgets():
        if isValid(w) and not any(w is b for b in before):
            w.close()
            if isValid(w):
                w.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    base = sys.modules.get("omacad.ui.dialogs.base")
    if base is not None and base.SIDE_HOST is not None:
        base.SIDE_HOST = None               # that main window is gone: a later file's dialog must not dock in it


def pytest_sessionfinish(session, exitstatus):
    """Close every window the tests left open while Qt is still fully alive: Python tearing down live widgets at
    interpreter exit can segfault after all tests have passed (seen in CI)."""
    try:
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication
    except Exception:
        return
    app = QApplication.instance()
    if app is None:
        return
    from omacad.ui.controllers.file_session import FileSessionMixin
    FileSessionMixin._ask_save_changes = lambda self, name: "discard"
    for w in app.topLevelWidgets():
        w.close()
        w.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
