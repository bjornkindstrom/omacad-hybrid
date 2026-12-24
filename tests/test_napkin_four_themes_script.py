"""The user script with four themed strips per name: the same four colours everywhere, and strips that fit the rings
of servettring_namnspar.py."""
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.scripting.runner import run_script

FOLDER = Path.home() / ".config/omacad/scripts"
SCRIPT, RING_SCRIPT = FOLDER / "servettring_fyra_teman.py", FOLDER / "servettring_namnspar.py"
pytestmark = pytest.mark.skipif(not SCRIPT.exists() or not RING_SCRIPT.exists(), reason="the user scripts are not installed")
GROUNDS = {"Jul": "Vit", "Nyår": "Mörkgrön", "Fest": "Röd", "Kalas": "Guld"}
RGB = {"Guld": (0.83, 0.66, 0.22), "Vit": (0.96, 0.96, 0.94), "Mörkgrön": (0.05, 0.30, 0.12), "Röd": (0.85, 0.08, 0.08)}


def run(script, **values):
    QApplication.instance() or QApplication([])          # the letters come from Qt
    doc = Document()
    run_script(doc, script, values)
    return doc, {b.name: b for b in doc.bodies.values()}


def test_each_name_gets_four_strips_that_all_use_the_four_colours():
    doc, bodies = run(SCRIPT, names="Bo, Eva")
    colour = {n: tuple(doc.body_colors[b.body_id][:3]) for n, b in bodies.items()}
    gold = colour["Servettring fyra teman 1 (Guld)"]
    assert colour["Servettring fyra teman 2 (Guld)"] == gold and len(set(colour.values())) == 4
    for name in ("Bo", "Eva"):
        cards = [f"{name} – {theme}" for theme in GROUNDS]
        assert len({colour[c] for c in cards}) == 4                   # four different backgrounds
        for card in cards:
            used = {c for n, c in colour.items() if n.startswith(card)}
            assert used == set(colour.values()) and gold in used
    for name, rgb in colour.items():                                  # the name says which filament the part needs
        ground = GROUNDS.get(name.split(" – ")[-1])                   # a strip itself has no colour in its name
        assert rgb == RGB[ground or name.rsplit("(", 1)[1].rstrip(")")]


def test_strips_and_ring_are_those_of_the_ring_script():
    size = {"height": 24.0, "wall": 1.6, "card_t": 0.6, "text_layers": 2}
    _, new = run(SCRIPT, names="Eva", **size)
    _, old = run(RING_SCRIPT, names="Eva", **size)
    a, b = new["Servettring fyra teman (Guld)"].manifold, old["Servettring namnspår"].manifold
    assert a.volume() == pytest.approx(b.volume(), rel=1e-6)
    assert a.bounding_box()[5] == pytest.approx(b.bounding_box()[5])

    def dims(body):
        box = body.manifold.bounding_box()
        return [box[i + 3] - box[i] for i in range(3)]
    for theme in GROUNDS:
        assert dims(new[f"Eva – {theme}"]) == pytest.approx(dims(old["Textremsa Eva"]), abs=1e-4)


def test_two_equal_colours_are_refused():
    with pytest.raises(Exception, match="fyra olika färger"):
        run(SCRIPT, names="Eva", accent="Guld")
