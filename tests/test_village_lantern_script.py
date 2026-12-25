"""The village lantern user script (report 20261225-100850): one button makes a new random village; the theme and the
lowest and highest house are the only values it leaves alone, and the village before it can be brought back."""
import json
from pathlib import Path

import numpy as np
import pytest
import shapely
import shapely.affinity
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
    assert ("Gavel" in [p.label for p in res.parts]) == there
    loaded = {**values, **res.adjusted}
    shown = preview_run(SCRIPT, loaded, changed="cur_side_win")[0].volume()
    without, res = preview_run(SCRIPT, {**loaded, "cur_side_win": False}, changed="cur_side_win")
    assert (without.volume() > shown + 1.0) if there else without.volume() == pytest.approx(shown)
    kept = preview_run(SCRIPT, {**loaded, "cur_side_win": False, **res.adjusted})[1].values
    assert kept["cur_side_win"] is False                 # saved with the house


def test_a_house_gets_the_glazing_bars_chosen_for_it_also_in_a_village_with_open_windows():
    """The village's "Genombrutna (öppna hål)" silently switched off the bars of every house."""
    base = {**STEP, "active_house": 2, "window_mode": "Genombrutna (öppna hål)"}
    empty, res = preview_run(SCRIPT, base)
    values = {**base, **res.adjusted}
    assert values["cur_mullion"] == "Inget (öppna hål)"
    volumes = {}
    for kind in ("Kors (4-rutig)", "Romber (diagonalt)", "Gotiskt Y-spröjs", "Täta småspröjs (6-rutig)"):
        solid, res = preview_run(SCRIPT, {**values, "cur_mullion": kind}, changed="cur_mullion")
        volumes[kind] = solid.volume() - empty.volume()
        assert res.values["cur_mullion"] == kind
    assert min(volumes.values()) > 1.0 and len({round(v, 2) for v in volumes.values()}) == 4


@pytest.mark.parametrize("shape", ["classic", "arched", "pointed", "lancet", "peaked", "tear", "round"])
@pytest.mark.parametrize("kind", ["cross", "diamond", "gothic_y", "grid6"])
def test_glazing_bars_are_whole_and_end_inside_the_frame(shape, kind):
    """The arms of the Y were missing, and the ends of the diagonal bars stuck out of the frame."""
    script = load_module(SCRIPT)
    w, h = 3.0, 5.0
    bars = script._window_mullions(0.0, 0.0, 0.0, w, h, kind=kind, shape=shape)
    opening = shapely.Polygon(script._window_opening_profile(0.0, 0.0, w, h, shape=shape))
    seen = shapely.union_all([shapely.Polygon(p) for p in bars.rotate((90, 0, 0)).project().to_polygons()
                              if shapely.Polygon(p).exterior.is_ccw])
    seen = shapely.affinity.scale(seen, 1, -1, origin=(0, 0)) if seen.bounds[1] < -1 else seen
    assert len(bars.decompose()) == 1
    assert opening.buffer(0.31, join_style=2).covers(seen)
    panes = [p for p in shapely.get_parts(opening.difference(seen)) if p.area > 0.02]
    assert len(panes) == {"cross": 4, "diamond": 4, "gothic_y": 3, "grid6": 6}[kind]


def test_mixed_glazing_bars_are_shown_as_mixed_and_follow_the_village():
    """The panel showed the ground floor's kind only, so choosing that kind for the whole house did nothing."""
    script = load_module(SCRIPT)
    values = resolve_values(read_info(SCRIPT).params, {})
    spec = next(s for s in script._village_specs(values) if s["primary_mull"] != s["upper_mull"])
    shown = {**values, **script._spec_to_cur_params(spec, values["house_depth"])}
    assert shown["cur_mullion"] == script.MIXED_MULL
    assert "upper_mull" not in script._cur_params_to_override(shown, spec)
    kind = script._KEY_TO_CUR_MULL[spec["primary_mull"]]
    assert script._cur_params_to_override({**shown, "cur_mullion": kind}, spec)["upper_mull"] == spec["primary_mull"]


def test_every_part_and_choice_of_a_house_has_a_picture():
    info = read_info(SCRIPT)
    script, params = load_module(SCRIPT), {p.name: p for p in info.params}
    for label, names in script.HOUSE_PARTS.items():
        assert label in info.pictures
        for name in names:
            assert params[name].type == "bool" and name in info.pictures or list(info.pictures[name]) == params[name].choices


ONE = {"build_mode": "Ett hus i taget (steg för steg)", "step_preview": "Bara aktuellt hus (framifrån)"}


@pytest.mark.parametrize("house, change", [
    (6, {"cur_role": "Stadsport / valvgång"}), (6, {"cur_role": "Rådhus med urtavla"}), (3, {"cur_turret": "Hörntorn – kupol"})])
def test_every_button_shown_for_a_house_changes_it(house, change):
    """Many did nothing: doors and signs on a town gate, roofs and towers on a landmark, stairs without a tower."""
    params = {p.name: p for p in read_info(SCRIPT).params}
    values = {**ONE, "active_house": house}
    values.update(preview_run(SCRIPT, values, changed="active_house")[1].adjusted)
    (name, choice), = change.items()
    solid, res = preview_run(SCRIPT, {**values, **change}, changed=name)
    values = res.values
    for part in res.parts:
        for n in part.names:
            for c in params[n].choices or [not values[n]]:
                if c != values[n] and c not in part.without.get(n, ()):
                    changed = preview_run(SCRIPT, {**values, n: c}, changed=n)[0].volume()
                    assert abs(changed - solid.volume()) > 0.02, (part.label, n, c)


def test_a_door_on_a_town_gate_makes_it_an_ordinary_house():
    """The door button was missing on a gate, as if the doors were gone."""
    script = load_module(SCRIPT)
    values = resolve_values(read_info(SCRIPT).params, {**ONE, "city_gate": True})
    gate = next(s["index"] for s in script._village_specs(values) if s["has_city_gate"]) + 1

    def step(old, name, value):
        res = preview_run(SCRIPT, {**old, name: value}, changed=name)[1]
        house = json.loads(res.values["houses_state"])["custom"].get(str(gate - 1), {})
        return {p.label: p.names for p in res.parts}, res.values, house

    parts, at_gate, _ = step(values, "active_house", gate)
    assert parts["Dörr"] == ["cur_door"] and at_gate["cur_door"] == "Ingen dörr"
    _, now, house = step(at_gate, "cur_door", "Dörr med sidomurar")
    assert now["cur_role"] == "Vanligt hus" and now["cur_door"] == "Dörr med sidomurar"
    assert (house["has_city_gate"], house["has_door"], house["stair_kind"]) == (False, True, "walled")
    _, now, house = step(now, "cur_flowers", not now["cur_flowers"])       # the next change keeps it so
    assert (house["has_city_gate"], house["has_door"]) == (False, True)
    _, now, house = step(now, "cur_role", "Stadsport / valvgång")          # and back again
    assert now["cur_door"] == "Ingen dörr" and (house["has_city_gate"], house["has_door"]) == (True, False)
    _, now, house = step(now, "cur_role", "Vanligt hus")
    assert now["cur_door"] == "Dörr med rak trappa" and house["has_door"]
    # chosen straight from the whole village
    _, now, house = step({**values, "build_mode": "Hela byn (automatisk)", "active_house": gate}, "cur_door", "Dörr med svängd trappa")
    assert now["cur_role"] == "Vanligt hus" and (house["has_city_gate"], house["stair_kind"]) == (False, "curved")


def test_the_first_change_to_a_house_leaves_the_rest_of_it_alone():
    """The panel's whole percent were saved, so every house in the ring moved a little; flat roofs changed height."""
    script, info = load_module(SCRIPT), read_info(SCRIPT)
    values = resolve_values(info.params, {})
    for style in ("Klassisk julby", "Harry Potter-stil", "Vikingaby"):
        values["village_style"] = style
        for spec in script._village_specs(values):
            shown = {**values, **script._spec_to_cur_params(spec, values["house_depth"])}
            saved = script._cur_params_to_override(shown, spec)
            assert saved["w_weight"] == spec["w_weight"]
            if spec["roof_shape"] in ("dome", "parapet"):
                assert saved["radial_ridge"] == spec["radial_ridge"]
            if spec["has_door"] and saved["stair_kind"] == spec["stair_kind"]:
                assert saved["stair_steps"] == spec["stair_steps"]
        assert script._cur_params_to_override({**shown, "cur_width_pct": 130.0}, spec)["w_weight"] == 1.3


def test_the_view_turns_to_the_house_being_made():
    """The camera stood still while the houses went round the ring: from house 5 on the changes were at the back."""
    for house in (1, 4, 8):
        res = preview_run(SCRIPT, {**ONE, "active_house": house, "step_preview": "Hela byn (alla hus)"}, changed="active_house")[1]
        front, top = np.array(res.view_from[:2]), np.array(res.toolbar_at[:2])
        assert front @ top / np.linalg.norm(front) / np.linalg.norm(top) == pytest.approx(1.0, abs=1e-6)
