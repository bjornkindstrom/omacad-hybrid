"""The village lantern user script (report 20261225-100850): one button makes a new random village; the theme and the
lowest and highest house are the only values it leaves alone, and the village before it can be brought back."""
import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from omacad.scripting.loader import load_module, read_info, resolve_values
from omacad.scripting.runner import preview_run
from omacad.ui.scripts_ui import ScriptParamsDialog

SCRIPT = Path.home() / ".config/omacad/scripts/by_ljuslykta_hus.py"
pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="the user script is not installed")
ROLL, BACK = "🎲 Slumpa en ny by", "↩ Förra byn"


@pytest.fixture
def panel():
    QApplication.instance() or QApplication([])
    dlg = ScriptParamsDialog(read_info(SCRIPT), {"village_style": "Vikingaby", "min_height": 31.0, "height": 57.0})
    yield dlg
    dlg.close()


def press(dlg, label):
    """The button and the preview that follows it, as in the app."""
    next(b for b in dlg.preset_buttons if b.text() == label).click()
    solid, res = preview_run(SCRIPT, dlg.values(), changed=dlg.last_changed)
    dlg.set_values(res.adjusted)
    return solid, res


def test_the_button_keeps_theme_and_heights_and_the_preview_is_what_run_makes(panel):
    assert list(panel.fields)[:3] == ["village_style", "min_height", "height"]
    solid, _ = press(panel, ROLL)
    values = panel.values()
    assert (values["village_style"], values["min_height"], values["height"]) == ("Vikingaby", 31.0, 57.0)
    specs = load_module(SCRIPT)._village_specs(values)
    heights = [s["h_total"] for s in specs]
    assert min(heights) == pytest.approx(31.0) and max(heights) == pytest.approx(57.0)
    assert {s["house_style"] for s in specs} == {"viking"}
    assert len(solid.decompose()) == 1
    again, res = preview_run(SCRIPT, values)
    assert not res.adjusted                             # nothing is rolled a second time
    assert again.volume() == solid.volume()


def test_the_village_before_comes_back_with_its_own_houses(panel):
    own = json.dumps({"loaded": 0, "custom": {"0": {"custom_edited": True, "h_total": 44.0}}, "version": 2},
                     separators=(",", ":"))
    panel.set_values({"houses_state": own})
    before = panel.values()
    press(panel, ROLL)
    first = panel.values()
    press(panel, ROLL)
    assert panel.values()["seed"] != first["seed"] or panel.values() != first
    press(panel, BACK)
    assert panel.values() == first
    press(panel, BACK)
    after = panel.values()
    assert json.loads(after.pop("houses_state"))["custom"] == json.loads(before.pop("houses_state"))["custom"]
    assert after == before


@pytest.mark.parametrize("theme", read_info(SCRIPT).params[0].choices if SCRIPT.exists() else [])
def test_random_villages_vary_width_and_depth_within_the_theme(theme):
    import random
    script = load_module(SCRIPT)
    values = resolve_values(read_info(SCRIPT).params, {"village_style": theme, "min_height": 25.0, "height": 70.0})
    for seed in range(40):
        rolled = {**values, **script._random_village(values, random.Random(seed))}
        specs = script._village_specs(rolled)
        heights = [s["h_total"] for s in specs]
        assert min(heights) == pytest.approx(25.0) and max(heights) == pytest.approx(70.0)
        depths = [script._house_depth(s, rolled["house_depth"]) for s in specs]
        widths = [s["w_weight"] for s in specs]
        assert min(depths) >= 9.0 and max(depths) - min(depths) > 1.0
        assert max(widths) / min(widths) > 1.1
        key = script._style_key(theme)
        assert key == "mixed" or {s["house_style"] for s in specs} == {key}


STEP = {"build_mode": "Ett hus i taget (steg för steg)", "step_preview": "Husen hittills (1..aktuellt hus)"}


@pytest.mark.parametrize("arc, house, there", [(360.0, 3, False), (360.0, 1, False), (225.0, 3, False), (225.0, 1, True)])
def test_side_windows_are_only_where_the_finished_lantern_has_a_free_gable(arc, house, there):
    """Report 20261225-101430: the step preview cut windows in a gable that the next house then covers."""
    values = {**STEP, "arc_angle": arc, "active_house": house}
    _, res = preview_run(SCRIPT, values)
    assert ("Sidofönster" in [s.label for s in res.spots]) == there
    loaded = {**values, **res.adjusted}
    shown = preview_run(SCRIPT, loaded, changed="cur_side_win")[0].volume()
    without, res = preview_run(SCRIPT, {**loaded, "cur_side_win": False}, changed="cur_side_win")
    assert (without.volume() > shown + 1.0) if there else without.volume() == pytest.approx(shown)
    kept = preview_run(SCRIPT, {**loaded, "cur_side_win": False, **res.adjusted})[1].values
    assert kept["cur_side_win"] is False                 # saved with the house
