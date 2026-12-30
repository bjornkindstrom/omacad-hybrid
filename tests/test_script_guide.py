"""A script's own window with one step at a time (GUIDE), and Convert to step-by-step guide… for older scripts."""
import ast
import json
from pathlib import Path

import pytest

from omacad.model.document import Document
from omacad.scripting.guide import add_guide, applies, steps_of
from omacad.scripting.loader import read_info
from omacad.scripting.runner import check_report, run_script

PARAMS = '''PARAMS = [
    {"name": "width", "type": "float", "default": 40.0, "min": 5.0, "max": 200.0, "unit": "mm"},
    {"name": "height", "type": "float", "default": 20.0, "min": 5.0, "max": 200.0, "unit": "mm"},
    {"name": "lid", "type": "choice", "default": "None", "choices": ["None", "Flat", "Round"]},
    {"name": "lid_text", "type": "str", "default": ""},
    {"name": "wall", "type": "float", "default": 2.0, "min": 0.4, "max": 5.0},
    {"name": "secret", "type": "bool", "default": False},
]
'''
RUN = '''
def run(ctx, params):
    if params["width"] > 150:
        raise ValueError("too wide")
    if params["height"] > 100:
        params["height"] = ctx.adjust("height", 100.0, "higher than the printer")
    b = ctx.box(params["width"], 10, params["height"])
    ctx.group(ctx.name, [b])
    ctx.dimension("width", (0, 0, 0), (params["width"], 0, 0))
    ctx.dimension("height", (0, 0, 0), (0, 0, params["height"]))
    ctx.log("made")
'''
GUIDE = '''GUIDE = [
    {"title": "The size", "text": "Measure it.", "params": ["width", "height"], "more": ["wall"],
     "picture": {"shapes": [("M90 60h200v110H90z", "#c49662"), "M110 80h160v70H110z"],
                 "sizes": [{"param": "width", "from": (110, 185), "to": (270, 185)}]}},
    {"title": "The lid", "params": ["lid", "lid_text"], "only": {"lid_text": {"lid": ["Flat", "Round"]}}, "view_from": (0, -1, 0)},
    {"title": "Secrets", "params": ["secret"], "when": {"lid": ["Round"]}},
]
PICTURES = {"lid": {"Flat": "M4 21V9h16v12z", "Round": "M4 21a8 8 0 0 1 16 0z"}}
PRESETS = [{"label": "Wide", "values": {"width": 90.0}}]
'''


@pytest.fixture
def script(tmp_path):
    def make(guide=GUIDE, name="thing.py", params=PARAMS):
        path = tmp_path / "scripts" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f'NAME = "Thing"\n{params}{guide}{RUN}', encoding="utf-8")
        return path
    return make


@pytest.fixture
def window(script, tmp_path):
    from PySide6.QtWidgets import QApplication

    from omacad.ui.script_guide import ScriptGuide
    QApplication.instance() or QApplication([])
    made = []

    def make(path=None, values=None, **more):
        w = ScriptGuide(read_info(path or script()), values or {}, folder=tmp_path / "kept", **more)
        made.append(w)
        return w
    yield make
    for w in made:
        w.timer.stop()
        w.deleteLater()


def titles(w):
    return [w.pages[i].title for i in w.steps()]


# ---- the script's side -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("wrong, says", [
    ('GUIDE = [{"title": "A", "params": ["nothing"]}]', "unknown parameter 'nothing'"),
    ('GUIDE = [{"title": "A", "params": ["width"]}, {"title": "B", "more": ["width"]}]', "already in a step"),
    ('GUIDE = [{"title": "A"}]', "asks for nothing"),
    ('GUIDE = [{"title": "A", "params": ["width"], "when": {"lid": ["Square"]}}]', "can never be 'Square'"),
    ('GUIDE = [{"title": "A", "params": ["width"], "only": {"lid": {"secret": [True]}}}]', "parameters of this step"),
    ('GUIDE = [{"title": "A", "params": ["width"], "picture": {"shapes": ["<svg/>"]}}]', "SVG path data"),
    ('GUIDE = [{"title": "A", "params": ["width"], "picture": {"sizes": [{"param": "width", "from": (1, 2), "to": 3}]}}]', "2 numbers"),
    ('GUIDE = [{"titel": "A", "params": ["width"]}]', "must be a dict"),
])
def test_a_wrong_guide_says_what_to_correct(script, wrong, says):
    assert says in read_info(script(wrong + "\n")).error


def test_steps_come_from_the_guide_or_the_setting_buttons(script):
    assert [s["title"] for s in steps_of(read_info(script()))] == ["The size", "The lid", "Secrets"]
    info = read_info(script('GUIDE = [{"title": "A", "params": ["width"]}]\n'))
    assert steps_of(info)[-1]["title"] == "Other settings" and "secret" in steps_of(info)[-1]["more"]
    groups = 'GROUPS = [{"label": "Lid", "params": ["lid", "lid_text"]}, {"label": "Rest", "params": ["wall", "secret"]}]\n'
    info = read_info(script(groups))
    assert [s["title"] for s in steps_of(info)] == ["The most important", "Lid", "Rest"] and not info.guide
    assert steps_of(read_info(script(""))) == []
    assert applies({"lid": ["Flat"], "secret": [False]}, {"lid": "Flat", "secret": False}) and not applies({"lid": ["Flat"]}, {"lid": "None"})


def test_the_test_report_asks_for_a_guide(script):
    ok, text = check_report(script())
    assert ok and "Guide: 3 steps (The size, The lid, Secrets)" in text and "hint" not in text
    assert "hint: 6 parameters are easier" in check_report(script(""))[1]


def test_the_ai_is_told_to_make_a_guide(tmp_path, script):
    from omacad.feedback import PROMPT
    from omacad.scripting.prompt import build_convert_prompt, build_modify_prompt, build_prompt
    for agent in (True, False):
        assert "step-by-step guide" in build_prompt("a box", tmp_path, "box.py", agent) and "### Step-by-step guide" in build_prompt("a box", tmp_path, "b.py", agent)
    path = script()
    assert "`GUIDE`" in build_modify_prompt("x", tmp_path, path, path, True)
    for agent in (True, False):
        text = build_convert_prompt(path, path.with_name("old"), agent)
        assert "exactly the same model" in text and ("def run(ctx, params)" in text) and ("--check-script" in text) >= agent
    assert "GUIDE.md" in PROMPT.format(note="n", folder="f", root="r")


# ---- the window --------------------------------------------------------------------------------------------------------
def test_one_step_at_a_time_and_only_what_matters(window):
    w = window()
    assert titles(w) == ["What do you want to make?", "The size", "The lid", "Finish"] and w.btn_next.text() == "Start →"
    w.next()
    assert w.page.title == "The size" and w.page.shown == ["width", "height"]
    w.show_more(True)
    assert w.page.shown == ["width", "height", "wall"]
    w.show_more(False)
    w.next()
    assert w.page.shown == ["lid"]
    lid = w.fields["lid"]
    lid.tiles["Round"].click()                              # picture buttons
    assert w.values["lid"] == "Round" and w.page.shown == ["lid", "lid_text"] and titles(w)[3] == "Secrets"
    w.next()
    w.next()
    assert w.page is w.finish and not w.btn_next.isVisibleTo(w)
    w.btn_back.click()
    assert w.page.title == "Secrets"


def test_the_model_and_its_sizes_follow(window):
    w = window()
    w.start({"width": 90.0})                                # the preset
    assert w.values["width"] == 90.0 and w.parts[0][0].volume() == pytest.approx(90 * 10 * 20)
    assert "90.0 × 10.0 × 20.0 mm" in w.lbl_status.text() and "made" in w.lbl_status.text()
    assert sorted(d.key for d in w.dimensions()) == ["height", "width"]
    w.fields["height"].setValue(150.0)
    assert w.timer.isActive()
    w.refresh()
    assert w.values["height"] == 100.0 == w.fields["height"].value() and "higher than the printer" in w.lbl_status.text()
    w.fields["width"].setValue(180.0)
    w.refresh()
    assert "too wide" in w.lbl_status.text() and not w.finish.btn_put.isEnabled() and not w.dimensions()
    assert w.parts[0][0].volume() == pytest.approx(90 * 10 * 100)      # the last one that worked is still there
    w.undo()
    assert w.values["width"] == 90.0 and w.finish.btn_put.isEnabled()
    w.undo()
    assert w.values["height"] == 20.0
    w.redo()
    assert w.values["height"] == 100.0
    w.go(2)
    assert w.dimensions() == []                             # this step asks for no size
    w.type_dimension("width")
    assert w.page.title == "The size"


def test_nothing_typed_is_lost_and_setups_are_kept(window, script):
    path = script()
    w = window(path)
    assert w.kept() == []
    w.next()
    w.fields["width"].setValue(77.0)
    w.reject()                                              # closed before the preview came
    w = window(path)
    assert w.kept()[0][0] == "draft" and w.btn_next.text() == "Go on →"
    w.next()
    assert w.values["width"] == 77.0
    w.finish.edt_name.setText("Mine <1>")
    w.save_setup()
    assert "Replace" in w.finish.btn_save.text()
    w = window(path, last={"values": {"width": 12.0}, "name": "Old"})
    assert [k[0] for k in w.kept()] == ["draft", "last", "saved"]
    w.start_page.lst.setCurrentRow(2)
    w.go_on()
    assert w.values["width"] == 77.0 and w.name() == "Mine <1>"
    w.start_page.lst.setCurrentRow(2)
    w.remove_setup()
    assert w.setups.names() == []


def test_what_is_in_the_model_is_changed_there(window, script):
    path, doc = script(), Document()
    run_script(doc, path, {"width": 30.0}, name="First")
    group = doc.object_groups[0]["id"]
    w = window(path, doc=doc)
    assert w.kept()[0][:2] == ("model", group)
    w.go_on()
    assert w.values["width"] == 30.0 and w.group_id == group and w.finish.btn_put.text() == "Change it in the model"
    w.fields["width"].setValue(60.0)
    w.finish.edt_name.setText("Second")
    w.put()
    assert w.result() == 1 and w.group_id == group
    steps = len(doc.undo_stack)
    assert doc.edit_script_group(group, w.values, w.name(), w.last_changed)
    assert [b.manifold.volume() for b in doc.bodies.values()] == [pytest.approx(60 * 10 * 20)] and len(doc.object_groups) == 1
    assert len(doc.undo_stack) == steps + 1
    with pytest.raises(ValueError, match="too wide"):
        doc.edit_script_group(group, {**w.values, "width": 160.0})
    assert [b.manifold.volume() for b in doc.bodies.values()] == [pytest.approx(60 * 10 * 20)]
    doc.undo()
    assert [b.manifold.volume() for b in doc.bodies.values()] == [pytest.approx(30 * 10 * 20)]


def test_it_is_printed_without_the_model(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    w = window()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "out"), ""))
    w.print_menu().actions()[-1].trigger()
    assert (tmp_path / "out.3mf").stat().st_size > 500


def test_the_window_and_the_panel_open_each_other(script, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from omacad.ui import script_guide, scripts_ui
    from omacad.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    win, path, seen = MainWindow(), script(), []
    monkeypatch.setattr(win, "confirm_script_trust", lambda _p: True)
    monkeypatch.setattr(script_guide.ScriptGuide, "_save_draft", lambda self: None)

    def guide(self):
        seen.append("guide")
        self.start({"width": 33.0})
        if len(seen) == 1:
            self.to_panel()
            return 0
        self.put()
        return 1

    def panel(self):
        seen.append(("panel", self.values()["width"]))
        self._to_guide()
        return 0
    monkeypatch.setattr(script_guide.ScriptGuide, "exec", guide)
    monkeypatch.setattr(scripts_ui.ScriptParamsDialog, "exec", panel)
    assert win.run_user_script(path)
    assert seen == ["guide", ("panel", 33.0), "guide"]
    assert [b.manifold.volume() for b in win.doc.bodies.values()] == [pytest.approx(33 * 10 * 20)]


# ---- older scripts ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("extra", ["", 'EASY_PARAMS = ["width", "lid"]\n',
                                   'GROUPS = [{"label": "Lid", "params": ["lid", "lid_text"]}, {"label": "Rest", "params": ["wall", "secret"]}]\n'])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_converting_adds_steps_and_changes_nothing_else(script, extra, newline):
    path = script("# å – kept\n" + extra)
    old = path.read_text(encoding="utf-8").replace("\n", newline).encode()
    path.write_bytes(old)
    kept = add_guide(path)
    assert kept.read_bytes() == old and kept.suffix != ".py"
    info = read_info(path)
    assert info.guide and not info.error
    assert sorted(n for s in info.guide for n in s["params"] + s["more"]) == sorted(p.name for p in info.params)
    new = path.read_bytes()
    assert (b"\r\n" in new) == (newline == "\r\n") and (newline == "\n" or new.count(b"\n") == new.count(b"\r\n"))
    trees = [[ast.dump(n) for n in ast.parse(t).body] for t in (old, new)]
    assert [n for n in trees[1] if n not in trees[0]] == [n for n in trees[1] if "'GUIDE'" in n] and len(trees[1]) == len(trees[0]) + 1
    with pytest.raises(ValueError, match="already"):
        add_guide(path)


def test_a_script_that_cannot_be_converted_is_left_alone(script):
    path = script("", params="PARAMS = []\n")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="no settings"):
        add_guide(path)
    assert path.read_bytes() == before and len(list(path.parent.iterdir())) == 1


@pytest.mark.parametrize("how, agent", [("now", None), ("ai", True), ("ai", False), ("", None)])
def test_the_menu_line_converts(script, monkeypatch, how, agent):
    from PySide6.QtWidgets import QApplication, QMenu

    from omacad import ai_agents
    from omacad.scripting import folder
    from omacad.ui.main_window import MainWindow
    from omacad.ui.script_menus import add_convert
    from omacad.ui.settings import get_settings
    QApplication.instance() or QApplication([])
    path, win, started, boxes = script(""), MainWindow(), [], []
    get_settings().set("scripts_folder", str(path.parent))
    get_settings().set("trusted_scripts", folder.trust({}, path))
    monkeypatch.setattr(win, "_ask_convert", lambda _name: how)
    monkeypatch.setattr(win, "_agent_name", lambda: "Test" if agent else None)
    monkeypatch.setattr(win, "_copied_box", lambda *a: boxes.append(a))
    monkeypatch.setattr(ai_agents, "launch", lambda text, _folder: started.append(text) or True)
    menu = QMenu()
    assert add_convert(menu, path).isEnabled()
    win.manage_user_script("convert", str(path))
    assert bool(read_info(path).guide) == bool(how)
    assert (len(started), len(boxes)) == (int(bool(agent)), int(agent is False))
    assert folder.is_trusted(get_settings().get("trusted_scripts"), path)
    assert add_convert(menu, path).isEnabled() == (not how)
    if agent:
        assert "exactly the same model" in next((path.parent / ".omacad-ai").glob("PROMPT-*.md")).read_text()


def test_the_box_with_a_sliding_lid_has_a_guide(window):
    path = Path(__file__).parents[1] / "omacad" / "scripting" / "examples" / "sliding_lid_box.py"
    w = window(path)
    w.start(w.info.presets[0]["values"])
    assert "sleeves" in w.page.shown and len(w.info.guide) == 4
    size = {d.key: d for d in w.dimensions()}
    assert sorted(size) == ["depth", "height", "width"]
    for d in size.values():                                 # drawn as long as they say
        a, b = d.places[0]
        assert sum((b - a) ** 2) ** 0.5 == pytest.approx(d.value)
    json.dumps(w.values)
