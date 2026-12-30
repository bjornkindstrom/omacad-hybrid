"""Trays that take 1/2 or 1/3 of the height, for a box where more trays will come on top."""
import pytest

from omacad.model.game_insert import pack, rescue, tokens
from omacad.model.game_insert import plan as P

# the box and the token of the report: 290 x 290 x 65 mm with 15 mm of boards
HEIGHT = 65.0 - 15.0 - 0.5


def plan_of(share, *trays, **values):
    plan = {**P.default_plan(), "compact": False, "share": share, **values}
    for i, cells in enumerate(trays):
        P.new_tray(plan, f"Tray {i}", list(cells))
    return plan


def arranged(plan):
    tokens.lay_out(plan)
    assert pack.arrange(plan) is None
    placed = P.settle(plan)
    assert [c.text for c in P.checks(plan, placed) if c.level != "note"] == []
    return [a for a in placed if not a.tray["spacer"]]


def pile(**values):
    return P.new_cell("stack", **{"shape": "hex", "w": 56.0, "count": 20, **values})


@pytest.mark.parametrize("lids", ("slide", "press"))
@pytest.mark.parametrize("share", (1, 2, 3))
def test_a_tray_takes_its_share_of_the_height(share, lids):
    plan = plan_of(share, [pile()], lids=lids)
    (tray,) = arranged(plan)
    assert tray.place["h"] == pytest.approx(HEIGHT / share, abs=0.011)
    left = [c.text for c in P.checks(plan) if "left for more trays" in c.text]
    assert len(left) == (share > 1)


@pytest.mark.parametrize("lids", ("slide", "press"))
@pytest.mark.parametrize("share", (2, 3))
def test_that_many_trays_go_on_top_of_each_other(share, lids):
    """In a box with a floor for one of them."""
    plan = plan_of(share, *[[pile()] for _ in range(share)], lids=lids)
    one = arranged(plan_of(share, [pile()], lids=lids))[0].place
    plan["box"] = [one["w"] + 2.5, one["d"] + 2.5, 65.0]
    trays = arranged(plan)
    assert sorted(a.place["level"] for a in trays) == list(range(share))
    assert max(a.top for a in trays) <= HEIGHT + 0.01
    assert all(a.place["h"] >= HEIGHT / share - 0.02 for a in trays)


def test_one_that_is_too_high_takes_two_parts_and_says_so():
    plan = plan_of(3, [pile(piles=1, count=12)], [pile()])       # 24 mm of tokens in one pile, and 16.5 mm is a third
    high, low = arranged(plan)
    assert high.place["h"] == pytest.approx(2 * HEIGHT / 3, abs=0.011) and low.place["h"] == pytest.approx(HEIGHT / 3, abs=0.011)
    told = [c for c in P.checks(plan) if "higher than 1/3" in c.text]
    assert [c.places for c in told] == [(high.index,)]


def test_many_kinds_in_one_tray_are_laid_out_for_the_share():
    cells = [pile(), pile(shape="round", w=30.0), P.new_cell("loose", dl=0.5)]
    (tray,) = arranged(plan_of(2, cells))
    assert tray.place["h"] == pytest.approx(HEIGHT / 2, abs=0.011)


def test_small_trays_and_older_plans_do_not_know_of_it():
    assert P.share({**P.default_plan(), "share": 3}) == 1
    old = plan_of(1, [pile()])
    del old["share"]
    assert arranged(old)[0].place == arranged(plan_of(1, [pile()]))[0].place


def test_a_heap_too_large_for_the_floor_takes_one_share_more():
    (tray,) = arranged(plan_of(3, [P.new_cell("loose", dl=1.0)], box=[80.0, 80.0, 65.0]))
    assert tray.place["h"] == pytest.approx(2 * HEIGHT / 3, abs=0.011)


def test_the_whole_height_is_offered_when_the_shares_do_not_fit():
    plan = plan_of(3, *[[P.new_cell("loose", dl=0.8)] for _ in range(3)], box=[110.0, 110.0, 65.0])
    tokens.lay_out(plan)
    assert "whole height" in pack.arrange(plan)
    way = rescue.ways(plan)[0]
    assert "whole height" in way.text and P.share(way.plan) == 1 and P.share(plan) == 3
