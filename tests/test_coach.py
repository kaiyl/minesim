from pathlib import Path

import pytest

from mine_explainer.coach import coach
from mine_explainer.context import load_profile
from mine_explainer.engine import rank_levers, run
from mine_explainer.validate import apply_overrides

PROFILE = Path(__file__).parent.parent / "profiles" / "underground_gold.yaml"


@pytest.fixture
def base():
    return load_profile(PROFILE)


def _coach(base, overrides, turn=0):
    p = apply_overrides(base, overrides)
    r = run(p)
    best = next((x for x in rank_levers(p) if x.net_per_year > 1), None)
    return {x.title: x.text for x in coach(base, p, overrides, r, run(base), best, turn)}


def test_baseline_invites_the_first_move(base):
    lines = _coach(base, {})
    assert list(lines) == ["What's going on", "What you changed", "Try this", "Mine fact"]
    assert "Move any slider" in lines["What you changed"]
    assert "trucks can't keep up" in lines["What's going on"]


def test_cutting_trucks_says_what_it_cost(base):
    lines = _coach(base, {"stages.hauling.truck_count": 2})
    assert lines["What you changed"].startswith("That cost")
    assert "Add one truck" in lines["Try this"]


def test_moving_the_bottleneck_is_celebrated(base):
    lines = _coach(base, {"stages.hauling.truck_count": 14})
    assert "You moved the bottleneck! It was hauling, now it's the mill." in lines["What you changed"]
    assert "The mill is full" in lines["What's going on"]


def test_a_change_off_the_bottleneck_teaches_the_lesson(base):
    lines = _coach(base, {"stages.milling.rated_tph": 300})
    assert "Gold didn't move at all." in lines["What you changed"]
    assert "the mill isn't the bottleneck" in lines["What you changed"]
    assert "only the bottleneck matters" in lines["What you changed"]


def test_mine_facts_rotate_and_fit_the_state(base):
    facts = {_coach(base, {}, turn)["Mine fact"] for turn in range(6)}
    assert len(facts) > 2
    assert any("85% full" in f for f in facts)
    short = {_coach(base, {"stages.loading.loader_count": 3}, t)["Mine fact"] for t in range(6)}
    assert any("Too many stopes for the loaders" in f for f in short)


def test_no_trucks_says_nothing_is_moving(base):
    assert "Nothing is moving" in _coach(base, {"stages.hauling.truck_count": 0})["What's going on"]


def test_making_things_worse_is_not_celebrated(base):
    lines = _coach(base, {"stages.loading.loader_count": 3})
    assert "🎉" not in lines["What you changed"]
    assert "You made a new bottleneck: stoping and mucking" in lines["What you changed"]
