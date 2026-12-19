"""Setting buttons: GROUPS in a script, the user's own arrangement, the panel and the editor."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from omacad.scripting.groups import SETTING, layout_for, normalise, save_layout
from omacad.scripting.loader import read_info
from omacad.ui.main_window import MainWindow
from omacad.ui.script_groups import ScriptGroupsDialog
from omacad.ui.scripts_ui import ScriptParamsDialog
from omacad.ui.settings import get_settings
from test_panel_rule import _cut

PARAMS = ('NAME = "House"\nPARAMS = [{"name": "size", "default": 10.0, "min": 1, "max": 99}, {"name": "roof", "default": 5.0, "min": 1, "max": 9.0}, '
          '{"name": "tiles", "type": "bool", "default": True}, {"name": "doors", "type": "int", "default": 1, "min": 0, "max": 9}, '
          '{"name": "width", "default": 20.0, "min": 1, "max": 99}, {"name": "seed", "type": "int", "default": 3, "min": 0, "max": 99}]\n')
GROUPS = 'GROUPS = [{"label": "Roof", "params": ["roof", "tiles"]}, {"label": "Walls", "params": ["width", "doors"]}]\n'
RUN = "def run(ctx, params): pass\n"


@pytest.fixture
def win():
    QApplication.instance() or QApplication([])
    w = MainWindow()
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def _script(tmp_path, extra=GROUPS):
    path = tmp_path / "house.py"
    path.write_text(PARAMS + extra + RUN, encoding="utf-8")
    return path


def _shown(dlg):
    QApplication.processEvents()
    return [n for n, (_, w) in dlg.fields.items() if w.isVisible()]


def _press(dlg, label):
    next(b for b, _ in dlg.sections if b.property("group_label") == label).click()


@pytest.mark.parametrize("groups, message", [
    ('GROUPS = "Roof"\n', "must be a list"),
    ('GROUPS = [{"label": "Roof", "params": ["missing"]}]\n', "unknown parameter 'missing'"),
    ('GROUPS = [{"label": "A", "params": ["roof"]}, {"label": "B", "params": ["roof"]}]\n', "already in a group"),
    ('GROUPS = [{"label": "Roof"}]\n', "'label' and 'params'"),
])
def test_bad_groups_say_what_is_wrong(tmp_path, groups, message):
    assert message in read_info(_script(tmp_path, groups)).error


def test_no_setting_is_lost_when_the_script_changes():
    saved = {"top": ["gone"], "groups": [{"label": "Roof", "params": ["roof", "old"]}, {"label": "Roof", "params": ["b"]},
                                         {"label": "Empty", "params": ["old2"]}], "hidden": ["seed", "roof"]}
    assert normalise(saved, ["size", "roof", "b", "seed"]) == {
        "top": ["size"], "groups": [{"label": "Roof", "params": ["roof"]}, {"label": "Roof 2", "params": ["b"]}],
        "hidden": ["seed"]}


def test_a_button_shows_its_settings_under_it_and_closes_the_other(win, tmp_path):
    dlg = ScriptParamsDialog(read_info(_script(tmp_path)), {"roof": 7.0}, win)
    win.dock(dlg)
    assert _shown(dlg) == ["size", "seed"]
    _press(dlg, "Roof")
    assert _shown(dlg) == ["size", "seed", "roof", "tiles"]
    btn, body = dlg.sections[0]
    other, other_body = dlg.sections[1]
    assert btn.y() == other.y() and body.y() >= btn.geometry().bottom()
    assert dlg.focusWidget() is dlg.fields["roof"][1]                   # ready to type
    assert _cut(dlg) == []
    _press(dlg, "Walls")
    assert _shown(dlg) == ["size", "seed", "width", "doors"] and not btn.isChecked() and other.isChecked()
    _press(dlg, "Walls")
    assert _shown(dlg) == ["size", "seed"]
    seen = []
    dlg.changed.connect(lambda: seen.append(dlg.last_changed))
    dlg.fields["width"][1].setValue(25.0)                                # closed groups still count
    assert seen == ["width"] and dlg.values()["width"] == 25.0 and dlg.values()["roof"] == 7.0
    dlg.reject()


@pytest.mark.parametrize("groups", ["", GROUPS])
def test_easy_and_advanced_switch_in_a_docked_panel(win, tmp_path, groups):
    """Number fields get sliders (and share rows) when docked; the switch then stopped with an error and did nothing."""
    path = _script(tmp_path, groups + 'EASY_PARAMS = ["width", "size"]\n')
    dlg = ScriptParamsDialog(read_info(path), {}, win)
    win.dock(dlg)
    dlg.fields["roof"][1].setValue(6.0)
    dlg.edt_name.setText("Mine")
    dlg.mode.setCurrentText("Easy")
    if groups:
        assert [b.property("group_label") for b, _ in dlg.sections] == ["Walls"]
        _press(dlg, "Walls")
    assert sorted(_shown(dlg)) == ["size", "width"]
    assert dlg.values()["roof"] == 6.0 and dlg.name() == "Mine" and _cut(dlg) == []
    dlg.mode.setCurrentText("Advanced")
    assert dlg.values()["roof"] == 6.0 and dlg.fields["roof"][1].value() == 6.0
    assert len(_shown(dlg)) == (4 if groups else 6) and dlg.edt_name.isVisible()
    assert any(getattr(c, "omacad_pair", False) for c in dlg.findChildren(QWidget))     # still two per row
    dlg.reject()


def test_an_ampersand_in_a_name_is_shown(win, tmp_path):
    path = tmp_path / "amp.py"
    path.write_text('PARAMS = [{"name": "a", "label": "Roof & tower", "type": "bool", "default": True}]\n'
                    'GROUPS = [{"label": "Top & more", "params": ["a"]}]\n'
                    'PRESETS = [{"label": "Big & tall", "values": {"a": True}}]\n' + RUN, encoding="utf-8")
    dlg = ScriptParamsDialog(read_info(path), {}, win)
    btn, body = dlg.sections[0]
    assert btn.text().startswith("Top && more") and dlg.preset_buttons[0].text() == "Big && tall"
    assert body.layout().labelForField(dlg.fields["a"][1]).text() == "Roof && tower"
    dlg.deleteLater()


def test_adjusted_values_reach_hidden_settings(win, tmp_path):
    info = read_info(_script(tmp_path))
    save_layout(info, {"top": ["size"], "groups": [], "hidden": ["roof"]})
    dlg = ScriptParamsDialog(info, {"roof": 4.0}, win)
    win.dock(dlg)
    assert "roof" not in dlg.fields and dlg.values()["roof"] == 4.0
    dlg.set_values({"roof": 8.0})
    assert dlg.values()["roof"] == 8.0
    dlg.reject()


def test_the_users_arrangement_is_saved_outside_the_script_and_can_be_reset(tmp_path):
    path = _script(tmp_path)
    info, source = read_info(path), path.read_text(encoding="utf-8")
    mine = {"top": ["seed", "size"], "groups": [{"label": "All", "params": ["roof", "tiles", "width"]}], "hidden": ["doors"]}
    save_layout(info, mine)
    assert layout_for(info) == mine and path.read_text(encoding="utf-8") == source
    save_layout(info, None)
    assert get_settings().get(SETTING) == {} and [g["label"] for g in layout_for(info)["groups"]] == ["Roof", "Walls"]


def test_the_editor_moves_reorders_and_removes(tmp_path):
    QApplication.instance() or QApplication([])
    info = read_info(_script(tmp_path))
    dlg = ScriptGroupsDialog(info, layout_for(info))
    roof, walls = dlg.groups
    assert not any(roof.list.item(i).flags() & Qt.ItemFlag.ItemIsDropEnabled for i in range(2))   # a drop never replaces
    roof.list.item(1).setSelected(True)
    dlg.move_items(roof, dlg.hidden)
    new = dlg.add_group("Random")
    dlg.top.list.item(1).setSelected(True)
    dlg.move_items(dlg.top, new)
    dlg.move_group(new, -1)
    dlg.remove_group(walls)
    assert dlg.layout_data() == {"top": ["size", "width", "doors"], "hidden": ["tiles"], "groups": [
        {"label": "Roof", "params": ["roof"]}, {"label": "Random", "params": ["seed"]}]}
    dlg.btn_reset.click()
    assert normalise(dlg.layout_data(), list(dlg.params)) == layout_for(info)
    dlg.deleteLater()


def test_a_drag_between_boxes_moves_the_setting(tmp_path):
    """The same drop Qt makes for a mouse drag: the source's data dropped on the other list."""
    app = QApplication.instance() or QApplication([])
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QDropEvent
    info = read_info(_script(tmp_path))
    dlg = ScriptGroupsDialog(info, layout_for(info))
    dlg.show()
    app.processEvents()
    roof, walls = dlg.groups
    mime = roof.list.model().mimeData([roof.list.model().index(0, 0)])
    target = walls.list.visualItemRect(walls.list.item(0)).center()      # right over an existing setting
    walls.list.dropEvent(QDropEvent(QPointF(target), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton,
                                    Qt.KeyboardModifier.NoModifier))
    assert sorted(walls.names()) == ["doors", "roof", "width"]
    dlg.close()
    dlg.deleteLater()


def test_saving_in_the_editor_updates_the_open_panel(win, tmp_path, monkeypatch):
    path = _script(tmp_path, "")
    dlg = ScriptParamsDialog(read_info(path), {}, win)
    win.dock(dlg)
    dlg.fields["size"][1].setValue(12.0)

    def edit(editor):
        new = editor.add_group("Roof")
        for i in (1, 2):
            editor.top.list.item(i).setSelected(True)
        editor.move_items(editor.top, new)
        return 1
    monkeypatch.setattr(ScriptGroupsDialog, "exec", edit)
    dlg.btn_groups.click()
    assert [b.property("group_label") for b, _ in dlg.sections] == ["Roof"]
    assert _shown(dlg) == ["size", "doors", "width", "seed"] and dlg.values()["size"] == 12.0 and _cut(dlg) == []
    dlg.reject()
