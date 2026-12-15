from pathlib import Path

import pytest

from mine_explainer.context import load_profile
from mine_explainer.engine import rank_levers, run
from mine_explainer.validate import apply_overrides

# A fixed mine for checking mechanics, so retuning the game's starting values doesn't move these tests.
PROFILE = Path(__file__).parent / "fixtures" / "mechanics_mine.yaml"


# The demo baseline starts with no trucks and slow tunnels. These tests check how a fully equipped mine behaves.
FULL_MINE = {"stages.hauling.truck_count": 10, "stages.hauling.cycle_min": 60,
             "stages.stoping.active_stopes": 24, "stages.loading.loader_count": 10,
             "stages.development.rate_m_per_day": 45}


def full_mine():
    return apply_overrides(load_profile(PROFILE), FULL_MINE)


@pytest.fixture
def profile():
    return full_mine()


def test_same_inputs_give_same_answer(profile):
    assert run(profile) == run(profile)


def test_hours_waterfall_adds_up(profile):
    steps = run(profile).hours
    assert steps[0].label == "Scheduled" and steps[-1].label == "Productive"
    assert sum(s.hours for s in steps[:-1]) == pytest.approx(steps[-1].hours)


def test_default_bottleneck_is_hauling(profile):
    r = run(profile)
    assert r.bottleneck == "hauling"
    assert r.stages[0].key == "hauling"
    assert r.stages[0].utilization == pytest.approx(1.0)


def test_bottleneck_moves_to_the_mill_after_adding_a_truck(profile):
    more_trucks = apply_overrides(profile, {"stages.hauling.truck_count": 12})
    assert run(more_trucks).bottleneck == "milling"


def test_improving_a_non_bottleneck_does_nothing(profile):
    bigger_mill = apply_overrides(profile, {"stages.milling.rated_tph": 400})
    assert run(bigger_mill).oz_per_year == pytest.approx(run(profile).oz_per_year)


def test_more_dilution_means_fewer_ounces(profile):
    base = run(profile)
    dirty = run(apply_overrides(profile, {"stages.stoping.dilution": 0.25}))
    assert dirty.oz_per_year < base.oz_per_year


def test_waste_competes_for_truck_capacity(profile):
    base = run(profile)
    more_waste = run(apply_overrides(profile, {"stages.development.waste_to_surface_fraction": 0.8}))
    assert more_waste.ore_milled_t < base.ore_milled_t


def test_slow_development_becomes_the_bottleneck(profile):
    slow = run(apply_overrides(profile, {"stages.development.rate_m_per_day": 30}))
    assert slow.bottleneck == "development"
    assert slow.ore_mined_t == pytest.approx(30 * 1000 / 8)
    assert slow.development_coverage == pytest.approx(1)


def test_levers_are_ranked_and_hauling_wins_first(profile):
    ranked = rank_levers(profile)
    deltas = [x.margin_delta_per_year for x in ranked]
    assert deltas == sorted(deltas, reverse=True)
    assert ranked[0].path.startswith("stages.hauling")
    mill = next(x for x in ranked if x.path == "stages.milling.rated_tph")
    assert mill.margin_delta_per_year == pytest.approx(0)


def test_cost_per_ounce_is_in_a_believable_band(profile):
    assert 900 < run(profile).cost_per_oz < 1600


def test_fewer_loaders_stretch_mucking_and_slow_stoping(profile):
    base = run(profile)
    short = run(apply_overrides(profile, {"stages.loading.loader_count": 4}))
    assert base.mucking.days == profile.stages.stoping.muck_days.value
    assert short.bottleneck == "stoping"
    assert short.mucking.days > base.mucking.days
    assert short.ore_mined_t < base.ore_mined_t


def test_extra_loaders_sit_idle_instead_of_speeding_up_mucking(profile):
    more = run(apply_overrides(profile, {"stages.loading.loader_count": 14}))
    assert more.mucking.days == profile.stages.stoping.muck_days.value
    assert more.mucking.idle > 3


def test_a_mine_that_moves_no_ore_reports_zero_gold_without_crashing(profile):
    r = run(apply_overrides(profile, {"stages.hauling.truck_count": 0}))
    assert r.ore_milled_t == 0 and r.oz_per_year == 0


def test_development_slows_to_what_the_trucks_can_carry(profile):
    one = run(apply_overrides(profile, {"stages.hauling.truck_count": 1}))
    d = profile.stages.development
    waste_up_per_t = (d.required_m_per_kt_ore.value / 1000 / (1 + profile.stages.stoping.dilution.value)
                      * d.waste_t_per_m.value * d.waste_to_surface_fraction.value)
    hauling = next(x for x in one.stages if x.key == "hauling")
    assert one.ore_milled_t == pytest.approx(hauling.capacity_t / (1 + waste_up_per_t))
    assert hauling.utilization == pytest.approx(1.0)
    assert one.development_required_m < d.rate_m_per_day.value / 10


def test_levers_are_ranked_by_net_after_their_cost(profile):
    ranked = [lv for lv in rank_levers(profile) if abs(lv.margin_delta_per_year) > 1]
    nets = [lv.net_per_year for lv in ranked]
    assert nets == sorted(nets, reverse=True)
    truck = next(lv for lv in ranked if lv.path == "stages.hauling.truck_count")
    assert truck.cost_per_year > 0
    assert truck.net_per_year == pytest.approx(truck.margin_delta_per_year - truck.cost_per_year)


def test_added_equipment_costs_money_and_removing_it_saves(profile):
    from mine_explainer.engine import change_cost
    truck = profile.lever_costs["stages.hauling.truck_count"].value
    assert change_cost(profile, {}) == 0
    assert change_cost(profile, {"stages.hauling.truck_count": 12}) == pytest.approx(2 * truck)
    assert change_cost(profile, {"stages.hauling.truck_count": 8}) == pytest.approx(-2 * truck)


def test_front_page_explanations_match_the_engine(profile):
    from mine_explainer.numbers import explain
    r = run(profile)
    why = explain(profile, r)
    assert f"{r.oz_recovered_per_day:,.0f} oz a day" in why["gold"][0]
    assert f"${round(r.cost_per_oz, -1):,.0f} an ounce" in why["cost"][0]
    assert "**Hauling**" in why["bottleneck"][0]


def test_demo_baseline_starts_with_no_trucks_so_nothing_moves():
    base = load_profile(PROFILE)
    r = run(base)
    assert base.stages.hauling.truck_count.value == 0 and base.stages.hauling.cycle_min.value == 20
    assert r.bottleneck == "hauling" and r.ore_milled_t == 0 and r.oz_per_year == 0
    # The mine still pays its fixed costs with no ore moving.
    assert r.margin_per_year < 0
    assert rank_levers(base)[0].path == "stages.hauling.truck_count"


def test_every_lever_the_recommendation_can_name_has_a_slider():
    from mine_explainer.controls import LEVER_PATHS
    from mine_explainer.engine import LEVERS
    assert all(lever.path in LEVER_PATHS for lever in LEVERS)


def test_every_secondary_input_sits_in_a_stage_group():
    from mine_explainer.controls import CONTROLS, SECONDARY
    in_groups = {path for _, _, controls in CONTROLS for path, *_ in controls}
    assert SECONDARY <= in_groups
    assert all(any(p not in SECONDARY for p, *_ in controls) for _, _, controls in CONTROLS)


def test_demo_adding_trucks_loaders_stopes_and_tunnels_in_turn_reaches_the_mill():
    base = load_profile(PROFILE)
    trucks, loaders, stopes, tunnels = 1, 3, 10, 35
    clicked = []
    for _ in range(60):
        r = run(apply_overrides(base, {"stages.hauling.truck_count": trucks, "stages.loading.loader_count": loaders,
                                       "stages.stoping.active_stopes": stopes,
                                       "stages.development.rate_m_per_day": tunnels}))
        if r.bottleneck == "development":
            tunnels += 1
            clicked.append("tunnel")
        elif r.bottleneck == "hauling":
            trucks += 1
            clicked.append("truck")
        elif r.bottleneck == "stoping" and r.mucking.limited_by == "loaders":
            loaders += 1
            clicked.append("loader")
        elif r.bottleneck == "stoping":
            stopes += 1
            clicked.append("stope")
        else:
            break
    assert (trucks, loaders, stopes, tunnels) == (4, 9, 20, 41)
    assert r.bottleneck == "milling"
    assert clicked[:4] == ["truck", "loader", "loader", "stope"]
    assert "tunnel" in clicked


def test_recommendation_always_names_a_lever_on_the_red_stage():
    from mine_explainer.engine import lever_stage, recommend
    p = load_profile(PROFILE)
    for _ in range(40):
        r = run(p)
        if r.bottleneck == "milling":
            break
        rec = recommend(p)
        if rec is None:
            break
        # Off the red stage only when nothing on it pays, like two stages nearly tied.
        on_red = [x for x in rank_levers(p) if lever_stage(x.path) == r.bottleneck]
        assert lever_stage(rec.path) == r.bottleneck or all(x.net_per_year <= 1 for x in on_red), (r.bottleneck, rec.label)
        p = apply_overrides(p, {rec.path: rec.new_value})
    assert run(p).ore_milled_t > run(load_profile(PROFILE)).ore_milled_t * 2


def test_loaders_count_as_a_stoping_lever_and_shift_change_as_every_stage():
    from mine_explainer.engine import lever_stage
    assert lever_stage("stages.loading.loader_count") == "stoping"
    assert lever_stage("stages.hauling.truck_count") == "hauling"
    assert lever_stage("time.shift_change_hours") == ""


def test_stopes_working_depends_on_the_ore_moved_not_how_many_stopes_are_planned():
    base = load_profile(PROFILE)
    working = []
    for n in (8, 15, 20):
        r = run(apply_overrides(base, {"stages.stoping.active_stopes": n, "stages.hauling.truck_count": 1}))
        assert r.bottleneck == "hauling"
        working.append(r.mucking.stopes_working)
    assert max(working) - min(working) < 1e-6
    assert working[0] < 8


def test_recommendation_says_how_many_trucks_or_loaders_move_the_red():
    from mine_explainer.engine import recommend
    base = apply_overrides(load_profile(PROFILE), {"stages.hauling.truck_count": 1})
    first = recommend(base)
    assert (first.label, first.new_bottleneck) == ("Add one truck", "stoping")
    assert recommend(load_profile(PROFILE)).label == "Add 2 trucks"
    two_trucks = apply_overrides(base, {"stages.hauling.truck_count": 2})
    rec = recommend(two_trucks)
    assert rec.label == "Add 2 loaders" and rec.new_value == 5
    after = run(apply_overrides(two_trucks, {rec.path: rec.new_value}))
    assert after.mucking.limited_by != "loaders" or after.bottleneck != "stoping"


def test_the_recommendation_is_a_row_of_the_options_table():
    from mine_explainer.engine import recommend
    p = load_profile(PROFILE)
    for _ in range(25):
        rec = recommend(p)
        if rec is None:
            break
        # Same label, same amount, same money: "Add 2 loaders" in the box is "Add 2 loaders" in the table.
        assert rec in rank_levers(p), rec.label
        p = apply_overrides(p, {rec.path: rec.new_value})
