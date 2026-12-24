"""Restart with a new version: the work survives the restart, and a new commit is noticed."""
import subprocess

from omacad import session
from omacad.io.exporter import Exporter
from omacad.model.document import Document


def test_session_round_trip_keeps_document_and_open_sketch(tmp_path):
    d = Document()
    sk = d.start_sketch("XY")
    sk.add_rounded_rect((0, 0), (30, 20), 3.0)
    file = tmp_path / "session.json"
    session.save(d, "/tmp/x.omacad", {"azimuth": 12.0}, file)

    data = session.load(file)
    assert data["path"] == "/tmp/x.omacad" and data["camera"] == {"azimuth": 12.0}
    d2 = Document()
    Exporter.apply_dict(d2, data["document"])
    assert d2.active_sketch is not None and d2.active_sketch.sketch_id == sk.sketch_id
    assert len(d2.active_sketch.entities) == len(sk.entities)


def test_missing_or_broken_session_is_none(tmp_path):
    assert session.load(tmp_path / "none.json") is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert session.load(bad) is None


def test_code_version_follows_the_app_code_only(tmp_path):
    def commit(file, text):
        path = tmp_path / file
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        for a in (["add", file], ["commit", "-q", "-m", text]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)
    assert session.code_version(tmp_path) is None            # not a checkout
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True, capture_output=True)
    commit("omacad/a.py", "one")
    assert session.code_version(tmp_path) is None            # not Omacad's checkout
    commit("app.py", "one")
    v1 = session.code_version(tmp_path)
    commit("omacad.md", "diary")
    assert v1 and session.code_version(tmp_path) == v1
    commit("omacad/a.py", "two")
    assert session.code_version(tmp_path) not in (None, v1)


def test_restart_waits_for_an_open_tool(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from omacad.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    win = MainWindow()
    versions, restarts, reason = ["v1"], [], [None]
    monkeypatch.setattr(session, "code_version", lambda root: versions[-1])
    monkeypatch.setattr(win, "restart_app", lambda: restarts.append(1))
    monkeypatch.setattr(win, "_busy_reason", lambda: reason[0])
    win.start_restart_watch(interval_ms=10 ** 6)
    try:
        win._check_code_version()
        assert win._restart_timer.isActive()                 # same version: keeps watching
        versions.append("v2")
        reason[0] = "Finish the tool"
        win._check_code_version()
        assert win._restart_timer.isActive()                 # a tool is open: later
        reason[0] = None
        win._check_code_version()
        assert not win._restart_timer.isActive()             # announced
        reason[0] = "Finish the tool"
        win._restart_if_idle()
        assert win._restart_timer.isActive() and not restarts
        reason[0] = None
        win._restart_if_idle()
        assert restarts == [1]
    finally:
        win._restart_timer.stop()
        win.close()
