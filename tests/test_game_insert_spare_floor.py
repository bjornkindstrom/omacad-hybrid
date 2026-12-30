"""Game Insert: the floor beside tokens in holes of their own shape is opened too (report 20261230-103925)."""
import manifold3d as m3d
import pytest

from omacad.model.game_insert import design, pack, solids
from omacad.model.game_insert import plan as P

# the token of the report: three hexagons in a bend, 56 x 25 mm
BEND = [[-0.49, -0.072], [-0.5, -0.088], [-0.498, -0.363], [-0.262, -0.503], [-0.239, -0.5], [0.001, -0.365], [0.227, -0.493],
        [0.261, -0.503], [0.5, -0.36], [0.499, -0.079], [0.251, 0.069], [0.244, 0.361], [0.006, 0.503], [-0.242, 0.366], [-0.25, 0.071]]
FLOOR = P.SLIDE_FLOOR                 # of a tray that clicks


def tray_of(reach="front", **values):
    """(plan, solid, w, d) of a tray with one pile of them."""
    plan = {**P.default_plan(), "top": 10.0, **values}
    cell = {**P.new_cell("stack", name="Bend", shape="own", w=56.0, count=6, piles=1), "outline": BEND, "play": 0.7, "reach": reach}
    tray = P.new_tray(plan, "Tray", [cell])
    design.start(tray)
    assert pack.arrange(plan, 300) is None
    place = plan["places"][0]
    return plan, solids.build(plan)[0].solid, place["w"], place["d"]


@pytest.mark.parametrize("reach", design.SIDES)
def test_the_floor_beside_the_token_is_open(reach, monkeypatch):
    plan, solid, w, d = tray_of(reach)
    monkeypatch.setattr(solids, "_spare_floor", lambda *_: m3d.CrossSection())
    solids._tray.cache_clear()
    before = solids.build(plan)[0].solid
    solids._tray.cache_clear()
    holes = before.slice(FLOOR / 2) - solid.slice(FLOOR / 2)
    assert holes.area() > 150
    assert before.volume() - solid.volume() == pytest.approx(holes.area() * FLOOR, rel=1e-3)         # only the floor
    assert len(solid.decompose()) == 1
    wide = holes.offset(solids.LEDGE - 0.05, m3d.JoinType.Round, 2.0, 48)
    assert (wide - before.slice(FLOOR / 2)).area() < 0.01                       # an edge is left beside notches and other holes
    assert (wide ^ before.slice(FLOOR + 0.1)).area() < 0.01                     # and under all walls


def test_the_choices_for_floor_holes_count_here_too():
    full, half, none, off = (tray_of(**v)[1].volume() for v in ({}, {"open": 50.0}, {"open": 0.0}, {"light": False}))
    assert full < half < none == pytest.approx(off)
