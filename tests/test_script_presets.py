"""Tests for script PRESETS metadata and quick-apply buttons in ScriptParamsDialog."""
from omacad.scripting.loader import read_info
from omacad.ui.scripts_ui import ScriptParamsDialog


def test_presets_apply_values_and_emit_changed(tmp_path):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    path = tmp_path / "bauble.py"
    path.write_text(
        'NAME = "Bauble"\n'
        'PARAMS = [\n'
        '    {"name": "diameter", "type": "float", "default": 250.0, "min": 50.0, "max": 250.0},\n'
        '    {"name": "wall", "type": "float", "default": 3.0, "min": 1.0, "max": 6.0},\n'
        '    {"name": "hanger", "type": "choice", "default": "T-krok", "choices": ["T-krok", "Ingen"]},\n'
        ']\n'
        'EASY_PARAMS = ["diameter"]\n'
        'PRESETS = [\n'
        '    {"label": "Small 50 mm", "help": "50 mm ball", "values": {"diameter": 50, "wall": 2.0, "hanger": "Ingen"}},\n'
        '    {"label": "Large 250 mm", "values": {"diameter": 250.0, "wall": 3.0, "hanger": "T-krok"}},\n'
        ']\n'
        'def run(ctx, params): pass\n',
        encoding="utf-8",
    )
    info = read_info(path)
    assert not info.error
    assert [p["label"] for p in info.presets] == ["Small 50 mm", "Large 250 mm"]

    dlg = ScriptParamsDialog(info, {}, mode="Easy")
    assert [b.text() for b in dlg.preset_buttons] == ["Small 50 mm", "Large 250 mm"]
    assert dlg.preset_buttons[0].toolTip() == "50 mm ball"

    dlg.last_changed = "diameter"
    emitted = []
    dlg.changed.connect(lambda: emitted.append(True))

    dlg.preset_buttons[0].click()
    assert emitted == [True]
    assert dlg.last_changed is None
    assert dlg.values() == {"diameter": 50.0, "wall": 2.0, "hanger": "Ingen"}

    dlg.mode.setCurrentText("Advanced")
    assert dlg.fields["wall"][1].value() == 2.0
    assert dlg.fields["hanger"][1].currentData() == "Ingen"
    dlg.close()


def test_presets_reject_unknown_param(tmp_path):
    path = tmp_path / "bad_preset.py"
    path.write_text(
        'PARAMS = [{"name": "diameter", "default": 100.0}]\n'
        'PRESETS = [{"label": "Small", "values": {"missing": 50.0}}]\n'
        'def run(ctx, params): pass\n',
        encoding="utf-8",
    )
    info = read_info(path)
    assert "unknown parameter 'missing'" in info.error
