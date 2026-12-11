from pathlib import Path

import pytest

from mine_explainer.context import load_profile
from mine_explainer.engine import rank_levers, run
from mine_explainer.validate import apply_overrides

PROFILE = Path(__file__).parent.parent / "profiles" / "underground_gold.yaml"


# The demo baseline starts at one truck. These tests check how a fully equipped mine behaves.
FULL_MINE = {"stages.hauling.truck_count": 10, "stages.hauling.cycle_min": 60,
             "stages.stoping.active_stopes": 24, "stages.loading.loader_count": 10}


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
    deltas = [l.margin_delta_per_year for l in ranked]
    assert deltas == sorted(deltas, reverse=True)
    assert ranked[0].path.startswith("stages.hauling")
    mill = next(l for l in ranked if l.path == "stages.milling.rated_tph")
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


def test_demo_baseline_starts_with_one_truck_and_hauling_as_the_limit():
    base = load_profile(PROFILE)
    r = run(base)
    assert base.stages.hauling.truck_count.value == 1 and base.stages.hauling.cycle_min.value == 20
    assert r.bottleneck == "hauling"
    assert rank_levers(base)[0].path.startswith("stages.hauling")


def test_every_lever_the_recommendation_can_name_has_a_slider():
    from mine_explainer.controls import LEVER_PATHS
    from mine_explainer.engine import LEVERS
    assert all(lever.path in LEVER_PATHS for lever in LEVERS)


def test_every_secondary_input_sits_in_a_stage_group():
    from mine_explainer.controls import CONTROLS, SECONDARY
    in_groups = {path for _, _, controls in CONTROLS for path, *_ in controls}
    assert SECONDARY <= in_groups
    assert all(any(p not in SECONDARY for p, *_ in controls) for _, _, controls in CONTROLS)


def test_demo_adding_trucks_and_loaders_in_turn_reaches_the_mill():
    base = load_profile(PROFILE)
    trucks, loaders = 1, 3
    for _ in range(20):
        r = run(apply_overrides(base, {"stages.hauling.truck_count": trucks, "stages.loading.loader_count": loaders}))
        if r.bottleneck == "hauling":
            trucks += 1
        elif r.bottleneck == "stoping" and r.mucking.limited_by == "loaders":
            loaders += 1
        else:
            break
    assert (trucks, loaders) == (4, 9)
    assert r.bottleneck == "milling"
