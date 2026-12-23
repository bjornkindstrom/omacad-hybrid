"""The live script preview blocks the window while it runs, so it must wait until the typing in a text field stops."""
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omacad.scripting import runner
from omacad.scripting.loader import read_info

SCRIPT = """
NAME = "Tag"
PARAMS = [{"name": "names", "type": "str", "default": ""}, {"name": "round", "type": "bool", "default": False}]

def run(ctx, params):
    ctx.box(5, 5, 5)
"""


@pytest.fixture
def panel(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    from omacad.ui.main_window import MainWindow
    from omacad.ui.scripts_ui import ScriptParamsDialog
    path = tmp_path / "tag.py"
    path.write_text(SCRIPT)
    win = MainWindow()
    calls = []
    slow = [0.0]

    def preview(path, values, name, changed=None):
        calls.append(dict(values))
        time.sleep(slow[0])
        return None, runner.RunResult(name="Tag")
    monkeypatch.setattr(runner, "preview_run", preview)
    info = read_info(path)
    dlg = ScriptParamsDialog(info, {}, win)
    win._script_preview(dlg, path)
    for _ in range(5):
        app.processEvents()
    assert len(calls) == 1          # the first one comes at once
    yield win, dlg, calls, slow
    dlg.reject()
    dlg.deleteLater()
    win.doc.dirty = False
    win.close()
    win.deleteLater()


def test_typing_gives_one_preview_after_the_last_key(panel):
    win, dlg, calls, _ = panel
    edit = dlg.fields["names"][1]
    for letter in "Malou":
        QTest.keyClicks(edit, letter)
        QTest.qWait(300)            # slower than the old 150 ms delay
    assert len(calls) == 1
    QTest.qWait(win.PREVIEW_TYPING_MS + 200)
    assert len(calls) == 2 and calls[-1]["names"] == "Malou"


def test_other_values_stay_quick_unless_the_script_is_slow(panel):
    win, dlg, calls, slow = panel
    box = dlg.fields["round"][1]
    slow[0] = 0.6
    box.toggle()
    QTest.qWait(400)
    assert len(calls) == 2
    box.toggle()
    QTest.qWait(300)
    assert len(calls) == 2          # waits as long as the last one took
    QTest.qWait(1000)
    assert len(calls) == 3
