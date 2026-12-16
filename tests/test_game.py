from pathlib import Path

from mine_explainer.context import load_profile
from mine_explainer.controls import from_widget, to_widget
from mine_explainer.engine import LEVERS, run
from mine_explainer.game import (
    GOAL_OZ,
    ICON,
    TRUCKS,
    Outcome,
    best_fix,
    fix,
    fixes_for,
    goal_line,
    goal_share,
    intro,
    limit,
    limit_line,
    move_line,
    moves_to_win,
    outcome,
    oz_a_day,
    win_line,
    won,
)
from mine_explainer.scene import FIX_NOTES, ORDER
from mine_explainer.validate import apply_overrides, get_param

PROFILE = Path(__file__).parent.parent / "profiles" / "underground_gold.yaml"
LOADERS, STOPES, TUNNELS = "stages.loading.loader_count", "stages.stoping.active_stopes", \
    "stages.development.rate_m_per_day"


HOIST = "stages.hoisting.rated_tph"


def lever(path):
    return next(x for x in LEVERS if x.path == path)


def test_a_new_mine_moves_no_ore_until_the_first_truck():
    base = load_profile(PROFILE)
    r = run(base)
    assert limit(r) == "hauling" and oz_a_day(r) == 0 and not won(r)
    assert "no trucks" in intro()
    out = outcome(base, {}, {TRUCKS: 1})
    assert "Gold is flowing, 417 oz a day" in move_line("Add one truck", out, first_truck=True)


def test_every_fix_lands_on_a_value_its_slider_can_show():
    base = load_profile(PROFILE)
    for x in LEVERS:
        f = fix(base, {TRUCKS: 1}, x)
        assert f is not None, x.label
        assert f.new == from_widget(x.path, to_widget(x.path, f.new)), x.label
        lo, hi = get_param(base, x.path).range
        assert lo <= f.new <= hi, x.label


def test_a_fix_stops_at_the_end_of_its_slider():
    base = load_profile(PROFILE)
    assert fix(base, {TRUCKS: 20}, lever(TRUCKS)) is None
    # 10% faster from 69 m/day would be 76, past the slider's 70.
    assert fix(base, {TRUCKS: 1, TUNNELS: 199}, lever(TUNNELS)).new == 200


def test_a_truck_costs_money_to_run():
    f = fix(load_profile(PROFILE), {TRUCKS: 1}, lever(TRUCKS))
    assert (f.old, f.new) == (1, 2) and f.cost_per_year > 0


def test_the_limit_line_says_when_the_red_moves():
    base = load_profile(PROFILE)
    none, one, three, four = (run(apply_overrides(base, {TRUCKS: n})) for n in (0, 1, 1, 2))
    assert limit_line(one) == "**The trucks can't keep up. Send down another.**"
    assert limit_line(one, before=none).startswith("**Closer, but there's still ore waiting for a ride.**")
    assert limit_line(four, before=three).startswith("**Ore's piling up in the stopes. Get another loader in there.**")


def test_a_move_off_the_red_adds_no_gold_and_says_what_it_costs():
    base = load_profile(PROFILE)
    # Two trucks leave hauling as the limit, so another stope just waits for a loader.
    out = outcome(base, {TRUCKS: 2}, {TRUCKS: 2, STOPES: 8})
    assert out.oz_per_day == 0 and out.cost_per_year > 0
    line = move_line("Mine one more stope at once", out)
    assert "added no gold" in line and "It costs $2.0M a year" in line


def test_a_move_that_loses_gold_says_so_rather_than_no_gold():
    line = move_line("Deploy your first truck", Outcome(-222, -268e6, 0))
    assert "lost gold" in line and "222 oz a day less" in line and "no gold" not in line


def test_a_move_on_the_red_says_what_it_earns():
    base = load_profile(PROFILE)
    out = outcome(base, {TRUCKS: 1}, {TRUCKS: 2})
    assert out.net_per_year > 0
    assert move_line("Add one truck", out).startswith("✅ **Add one truck.** +416 oz a day")


def test_one_truck_is_a_start_and_not_the_win():
    r = run(apply_overrides(load_profile(PROFILE), {TRUCKS: 1}))
    assert goal_line(r) == "**417 of 920 oz a day**" and not won(r)
    assert abs(goal_share(r) - 417 / GOAL_OZ) < 1e-9


def test_a_full_mill_only_wins_if_it_makes_enough_gold():
    base = load_profile(PROFILE)
    full = {TRUCKS: 3, LOADERS: 9, TUNNELS: 43, HOIST: 350, "stages.milling.rated_tph": 290}
    r = run(apply_overrides(base, full))
    assert won(r) and goal_line(r) == "**920 oz a day. Goal hit**"
    # The mill as built fills up just short of the goal.
    built = run(apply_overrides(base, {**full, "stages.milling.rated_tph": 260}))
    assert built.bottleneck == "milling" and not won(built)
    # A mill turned right down is full straight away, which isn't an achievement.
    small = run(apply_overrides(base, {**full, "stages.milling.rated_tph": 130}))
    assert small.bottleneck == "milling" and not won(small)


def test_fixing_the_red_each_move_reaches_the_gold_goal():
    base = load_profile(PROFILE)
    # The count fix for each limit: the move a new player is most likely to make.
    first = {"hauling": TRUCKS, "loaders": LOADERS, "stopes": STOPES, "development": TUNNELS,
             "hoisting": HOIST, "milling": "stages.milling.rated_tph"}
    full_game = {TRUCKS: 3, LOADERS: 9, TUNNELS: 43, HOIST: 350, "stages.milling.rated_tph": 290}
    overrides, gold, history, reds = {}, [], [], []
    for _ in range(60):
        r = run(apply_overrides(base, overrides))
        gold.append(oz_a_day(r))
        if not won(r) and reds[-1:] != [r.bottleneck]:
            reds.append(r.bottleneck)
        if won(r):
            break
        f = fix(base, overrides, lever(first[limit(r)]))
        assert f is not None, limit(r)
        overrides[f.lever.path] = f.new
        history.append({"after": dict(overrides)})
    assert won(r)
    # The bar only ever goes up, and the game is long enough to teach the idea but not a chore.
    assert gold == sorted(gold)
    # Hauling comes back once the loaders speed up, and the mill is last. The profile is tuned for this.
    assert reds == ["hauling", "stoping", "hauling", "development", "hoisting", "milling"]
    assert len(history) == 7 == moves_to_win(base, history)
    assert overrides == full_game
    # Playing on doesn't change how long the win took.
    assert moves_to_win(base, [*history, {"after": {**overrides, TRUCKS: 4}}]) == 7
    assert moves_to_win(base, history[:6]) is None


def test_following_the_hint_reaches_the_goal():
    base = load_profile(PROFILE)
    overrides, reds = {TRUCKS: 1.0}, []
    for _ in range(30):
        r = run(apply_overrides(base, overrides))
        if won(r):
            break
        if reds[-1:] != [r.bottleneck]:
            reds.append(r.bottleneck)
        f = best_fix(base, overrides, r)
        assert f is not None, limit(r)
        overrides[f.lever.path] = f.new
    assert won(r)
    assert reds == ["hauling", "stoping", "hauling", "development", "hoisting", "milling"]


def test_the_win_line_counts_the_moves():
    assert "920 oz a day in 7 moves" in win_line(7)
    assert "moves" not in win_line(1) and "moves" not in win_line(None)


def test_every_stage_has_fixes_and_every_fix_has_an_icon_and_a_pop_up():
    assert all(1 <= len(fixes_for(k)) <= 2 for k in [*ORDER, "loaders", "stopes"] if k != "stoping")
    assert {x.path for x in LEVERS} == set(ICON) == set(FIX_NOTES)


def test_playing_on_after_the_win_keeps_bringing_the_trucks_back():
    # The sliders go far enough that a big mine outgrows its trucks, instead of getting stuck behind a full mill.
    base = load_profile(PROFILE)
    overrides = {TRUCKS: 4.0, LOADERS: 20.0, STOPES: 36.0, TUNNELS: 70.0, HOIST: 570.0, "stages.milling.rated_tph": 400.0}
    for _ in range(250):
        r = run(apply_overrides(base, overrides))
        f = best_fix(base, overrides, r)
        if f is None:
            break
        overrides[f.lever.path] = f.new
    assert overrides[TRUCKS] >= 10 and oz_a_day(r) > 4000
