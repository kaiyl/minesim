import re
from pathlib import Path

import pytest

from mine_explainer.context import load_profile
from mine_explainer.engine import run
from mine_explainer.scene import scene_html, spare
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


def _fleet(html):
    moving = html.count('class="truck"')
    queued = html.count('class="truck-parked"')
    down = int(re.search(r"Workshop: (\d+) of", html).group(1)) if "Workshop:" in html else 0
    return moving, queued, down


def test_scene_marks_the_bottleneck(profile):
    html = scene_html(profile, run(profile))
    assert 'class="pill bottleneck" data-key="hauling"' in html


def test_scene_follows_the_bottleneck_when_it_moves(profile):
    more = apply_overrides(profile, {"stages.hauling.truck_count": 12})
    assert 'class="pill bottleneck" data-key="milling"' in scene_html(more, run(more))


def test_every_truck_is_hauling_queueing_or_in_the_workshop(profile):
    for n in (1, 10, 20):
        p = apply_overrides(profile, {"stages.hauling.truck_count": n})
        moving, queued, down = _fleet(scene_html(p, run(p)))
        assert down == round(n * (1 - p.stages.hauling.availability.value))
        assert moving + queued + down == n or queued == 5


def test_loader_waits_when_trucks_are_the_limit_and_trucks_queue_when_loaders_are():
    profile = full_mine()
    assert "Loader fills the remuck bay" in scene_html(profile, run(profile))
    short = apply_overrides(profile, {"stages.loading.loader_count": 3})
    html = scene_html(short, run(short))
    assert "Loaders can't fill them any faster" in html
    assert "Loader fills the remuck bay" not in html


def test_one_truck_is_drawn_once_and_parks_at_the_loader(profile):
    one = apply_overrides(profile, {"stages.hauling.truck_count": 1})
    html = scene_html(one, run(one))
    assert html.count('class="truck"') == 1
    assert 'keyPoints="0;0;0.5;1"' in html
    assert "Loader fills the remuck bay" in html


def test_moving_never_reads_above_what_a_stage_can_move(profile):
    one = apply_overrides(profile, {"stages.hauling.truck_count": 1})
    html = scene_html(one, run(one))
    for moving, can in re.findall(r'"Ore moving / can move", "([\d,]+) / ([\d,]+) t/day"', html):
        assert int(moving.replace(",", "")) <= int(can.replace(",", ""))


def test_idle_stopes_say_what_they_wait_on(profile):
    html = scene_html(profile, run(profile))
    assert "waiting on trucks" in html


def test_part_full_trucks_are_flagged_only_when_trucks_are_the_limit(profile):
    hint = "loaders have time to fill them"
    assert hint in scene_html(profile, run(profile))
    full = apply_overrides(profile, {"stages.hauling.payload_fill": 1.0})
    assert hint not in scene_html(full, run(full))
    more = apply_overrides(profile, {"stages.hauling.truck_count": 16})
    assert hint not in scene_html(more, run(more))


def test_whole_mine_leaves_the_stope_cycle_to_the_stope_tab():
    profile = full_mine()
    html = scene_html(profile, run(profile))
    mine = html[html.index('id="mineView"'):html.index('id="stopeView"')]
    assert '<g data-goto="stopeView"' in mine and "Look inside the stopes" in mine
    assert 'data-goto="stopeView">Look inside the stopes' in html
    for step in ("Laser scan", "Pumping paste", "Overbreak"):
        assert step not in mine


def test_every_stage_reads_as_spare_room(profile):
    html = scene_html(profile, run(profile))
    assert "Hauling · at the limit" in html
    assert "Milling · 11% spare" in html


def test_tunnel_faces_fire_in_the_central_blast(profile):
    from mine_explainer.scene import _day, dev_blast_start
    events = _day(profile)["events"]
    blast = next(e for e in events if e["label"].startswith("Central blast"))
    t = profile.time
    working = 12 - t.shift_change_hours.value / 2 - t.meal_break_hours.value / 2
    assert dev_blast_start(profile) == pytest.approx((blast["from"] - t.shift_change_hours.value / 2
                                                      - t.meal_break_hours.value / 2) / working)
    html = scene_html(profile, run(profile))
    assert 'id="devSvg"' in html and "Central blast" in html


def test_stopes_waiting_on_development_say_so(profile):
    q = apply_overrides(profile, {"stages.hauling.truck_count": 10, "stages.hauling.cycle_min": 20,
                                  "stages.milling.rated_tph": 300})
    r = run(q)
    assert r.bottleneck == "development"
    assert "waiting on new tunnels" in scene_html(q, r)


def test_loader_stocks_the_bay_when_a_trip_just_fits(profile):
    q = apply_overrides(profile, {"stages.hauling.truck_count": 1, "stages.hauling.cycle_min": 20})
    assert "Loader fills the remuck bay" in scene_html(q, run(q))


def test_every_moving_truck_stops_at_a_loader_and_two_trucks_use_two_levels(profile):
    for n in (1, 2, 10):
        q = apply_overrides(profile, {"stages.hauling.truck_count": n})
        html = scene_html(q, run(q))
        dwells = [float(x) for x in re.findall(r'keyPoints="0;0;0.5;1" keyTimes="0;([\d.]+);', html)]
        assert len(dwells) == html.count('class="truck"') and all(d > 0 for d in dwells)
    two = apply_overrides(profile, {"stages.hauling.truck_count": 2, "stages.hauling.cycle_min": 20})
    html = scene_html(two, run(two))
    assert 'href="#haulpath0"' in html and 'href="#haulpath1"' in html


def test_the_bay_never_gives_more_buckets_than_the_gap_lets_the_loader_stock():
    from mine_explainer.scene import load_plan
    assert load_plan(21, 0.8, 4.2, 4) == (4, pytest.approx(3.2))
    k, load = load_plan(10, 0.8, 2.0, 4)
    assert k == 2 and load == pytest.approx(2 * 0.8 + 2 * 2.0)
    assert load_plan(6, 0.8, 2.0, 4) == (0, 8.0)


def test_huge_spare_room_reads_as_words_not_a_silly_percent():
    r = run(apply_overrides(load_profile(PROFILE), {"stages.hauling.truck_count": 1}))
    by = {x.key: x for x in r.stages}
    assert spare(by["hoisting"], r.ore_milled_t) == "lots of spare room"


def test_spare_trucks_name_the_stage_holding_the_mine_back():
    profile = full_mine()
    extra = apply_overrides(profile, {"stages.hauling.truck_count": profile.stages.hauling.truck_count.value + 3})
    r = run(extra)
    assert r.bottleneck == "milling"
    html = scene_html(extra, r)
    assert "The mill is full, so more ore would only wait" in html
    assert "Nothing to haul" not in html


def test_short_loaders_show_ore_waiting_for_loaders_not_the_other_way_round():
    p = apply_overrides(load_profile(PROFILE), {"stages.stoping.active_stopes": 18,
                                                "stages.hauling.truck_count": 9,
                                                "stages.loading.loader_count": 3})
    r = run(p)
    assert r.bottleneck == "stoping" and r.mucking.limited_by == "loaders"
    html = scene_html(p, r)
    assert "Blasted ore waiting for loaders" in html
    assert "Loaders waiting for blasted ore" not in html
    assert "18 stopes open, ore waiting on loaders" in html


def test_hauling_card_matches_the_formula_under_it():
    base = load_profile(PROFILE)
    r = run(base)
    html = scene_html(base, r)
    limit = f"{next(s for s in r.stages if s.key == 'hauling').ore_limit_t:,.0f}"
    assert f'"Ore moving / can move", "{limit} / {limit} t/day"' in html


def test_an_empty_mine_draws_no_truck_and_a_still_hoist():
    base = load_profile(PROFILE)
    html = scene_html(base, run(base))
    assert "no truck yet" in html and "No trucks yet" in html
    assert 'values="300;55;300"' not in html
    moving = apply_overrides(base, {"stages.hauling.truck_count": 1})
    assert 'values="300;55;300"' in scene_html(moving, run(moving))


def test_a_fix_pops_up_where_it_lands():
    profile = full_mine()
    r = run(profile)
    one = scene_html(profile, r, event={"n": 4, "path": "stages.hauling.truck_count", "steps": 1})
    assert "New truck on the ramp" in one
    two = scene_html(profile, r, event={"n": 5, "path": "stages.loading.loader_count", "steps": 2})
    assert "2 new loaders at the stopes" in two
    assert '"event": null' in scene_html(profile, r)


def test_a_phone_gets_stage_chips_with_the_red_one_marked():
    profile = full_mine()
    r = run(profile)
    html = scene_html(profile, r)
    assert f'class="chip bottleneck" data-key="{r.bottleneck}"' in html
    assert html.count('class="chip') == 5


def test_the_stope_label_says_it_is_counting_stopes():
    one = apply_overrides(load_profile(PROFILE), {"stages.hauling.truck_count": 1})
    assert "5 stopes working, 5 waiting on trucks" in scene_html(one, run(one))


def test_the_mine_draws_the_stopes_and_loaders_the_player_has():
    from mine_explainer.scene import _stope_blocks

    for stopes in (1, 7, 8, 12):
        svg = _stope_blocks(stopes, stopes, 0)
        assert svg.count('class="stope-on"') == stopes
    for loaders in (0, 1, 7, 10):
        assert _stope_blocks(7, 7, loaders).count('class="stope-loader"') == loaders
    assert _stope_blocks(8, 5, 0).count('class="stope-on"') == 5


def test_a_new_loader_or_stope_has_a_ring_to_flash():
    from mine_explainer.scene import _fix_note, _stope_blocks

    svg = _stope_blocks(7, 7, 6)
    assert 'data-new="loader_count"' in svg and 'data-new="active_stopes"' in svg
    event = {"n": 1, "path": "stages.loading.loader_count", "steps": 1}
    assert _fix_note(event)["what"] == "loader_count"
    assert _fix_note({**event, "steps": -1})["what"] is None
