import math
from itertools import pairwise
from pathlib import Path

import pytest

from mine_explainer.context import load_profile
from mine_explainer.engine import run
from mine_explainer.stope_view import ROWS, layout_for, pace, phases, round_starts, schedule, stope_view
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


def test_stope_life_matches_the_engine_cycle(profile):
    st = profile.stages.stoping
    engine_cycle = st.drill_blast_days.value + st.muck_days.value + st.backfill_days.value + st.cure_days.value
    assert sum(d for _, d in phases(profile)) == engine_cycle


def test_secondaries_never_start_before_their_neighbors_have_cured(profile):
    lay = layout_for(profile)
    cycle = sum(d for _, d in phases(profile))
    blocks, _ = schedule(profile, run(profile), lay)
    start = {(b.row, b.col): b.start for b in blocks}
    for b in blocks:
        if b.primary:
            continue
        for n in (b.col - 1, b.col + 1):
            if 0 <= n < lay.cols:
                assert start[(b.row, n)] + cycle <= b.start + 1e-9


def test_no_stope_starts_before_development_reaches_it(profile):
    blocks, _ = schedule(profile, run(profile))
    assert all(b.start >= b.developed_at - 1e-9 for b in blocks)


def test_never_more_stopes_running_than_the_profile_allows(profile):
    cycle = sum(d for _, d in phases(profile))
    blocks, _ = schedule(profile, run(profile))
    for b in blocks:
        running = sum(1 for o in blocks if o.start <= b.start < o.start + cycle)
        assert running <= profile.stages.stoping.active_stopes.value


def test_stopes_start_at_the_pace_the_mine_actually_uses_ore(profile):
    r = run(profile)
    p = pace(profile, r)
    assert p.needed_days == pytest.approx(profile.stages.stoping.stope_tonnes.value / r.ore_mined_t)
    assert p.needed_days > p.stoping_days


def test_window_grows_with_active_stopes(profile):
    small = layout_for(apply_overrides(profile, {"stages.stoping.active_stopes": 6})).cols
    big = layout_for(apply_overrides(profile, {"stages.stoping.active_stopes": 20})).cols
    assert big > small


def test_development_sets_the_pace_when_it_is_the_bottleneck(profile):
    slow = apply_overrides(profile, {"stages.development.rate_m_per_day": 20})
    r = run(slow)
    p = pace(slow, r)
    assert r.bottleneck == "development"
    assert p.needed_days == pytest.approx(p.development_days)
    html, _ = stope_view(slow, r)
    assert "Set by <b>development</b>" in html


def test_every_block_can_be_clicked_and_inspected(profile):
    r = run(profile)
    html, data = stope_view(profile, r)
    blocks, _ = schedule(profile, r)
    assert len(data["blocks"]) == len(blocks)
    assert all(f'data-b="{i}"' in html for i in range(len(blocks)))
    assert [b[5] for b in data["blocks"]] == [round(b.start, 3) for b in blocks]
    assert sum(d for _, d in data["phases"]) == pytest.approx(data["cycle"])
    for control in ('id="sv-pp"', 'id="sv-bar"', 'id="sv-back"', 'id="sv-next"', 'data-s="2"', 'id="cu-ld"'):
        assert control in html


def test_short_of_loaders_shows_longer_mucking(profile):
    short = apply_overrides(profile, {"stages.loading.loader_count": 4})
    r = run(short)
    muck = dict(phases(short, r.mucking.days))["Muck"]
    assert muck > profile.stages.stoping.muck_days.value
    html, _ = stope_view(short, r)
    assert "Short of loaders" in html


def test_stopes_tab_says_when_it_is_the_bottleneck(profile):
    few = apply_overrides(profile, {"stages.stoping.active_stopes": 5})
    html, _ = stope_view(few, run(few))
    assert "BOTTLENECK" in html
    html, _ = stope_view(profile, run(profile))
    assert "Not the bottleneck today. Hauling is." in html


def test_stopes_fire_in_rounds_inside_their_blast_and_muck_phase(profile):
    r = run(profile)
    blocks, _ = schedule(profile, r)
    ph = phases(profile, r.mucking.days)
    assert {b.rounds for b in blocks} == {2, 3, 4}
    for b in blocks:
        fired = round_starts(b, ph)
        assert fired[0] == b.start + ph[0][1]
        assert fired[-1] < b.start + ph[0][1] + ph[1][1]


def test_some_days_fire_several_stopes_and_some_none(profile):
    r = run(profile)
    blocks, _ = schedule(profile, r)
    ph = phases(profile, r.mucking.days)
    days = [math.floor(t) for b in blocks for t in round_starts(b, ph)]
    per_day = [days.count(d) for d in range(30, 120)]
    assert 0 in per_day and max(per_day) >= 2


def test_stope_slider_goes_down_to_one(profile):
    one = apply_overrides(profile, {"stages.stoping.active_stopes": 1})
    html, data = stope_view(one, run(one))
    assert data["every"] == pytest.approx(sum(d for _, d in data["phases"]))


def test_stope_view_says_how_many_stopes_the_grid_holds_and_how_many_are_worked(profile):
    from mine_explainer.stope_view import stope_view
    html, data = stope_view(profile, run(profile))
    assert f"{data['planned']} stopes in this part of the ore body" in html
    assert 'id="sv-live"' in html
    assert data["planned"] > data["active"]


def test_one_loader_is_only_ever_at_one_stope(profile):
    from mine_explainer.stope_view import layout_for, loader_turns, phases, schedule
    q = apply_overrides(profile, {"stages.loading.loader_count": 1, "stages.stoping.active_stopes": 8})
    r = run(q)
    blocks, _ = schedule(q, r, layout_for(q))
    turns = loader_turns(blocks, phases(q, r.mucking.days), 1)
    spans = sorted(s for t in turns for s in t)
    assert spans
    assert all(a[1] <= b[0] + 1e-9 for a, b in pairwise(spans))


def test_demo_baseline_grid_fits_the_mine_plan():
    base = load_profile(PROFILE)
    assert (base.stages.stoping.active_stopes.value, base.stages.loading.loader_count.value) == (10, 3)
    assert layout_for(base).cols * ROWS == 24
    assert layout_for(apply_overrides(base, {"stages.stoping.active_stopes": 6})).cols * ROWS == 12


def test_stope_pace_names_loaders_when_they_are_the_limit():
    from mine_explainer.stope_view import stope_view
    base = apply_overrides(load_profile(PROFILE), {"stages.hauling.truck_count": 1})
    html, _ = stope_view(base, run(base))
    assert "The mine plan allows up to 10 stopes to be mined at once" in html
    tight = apply_overrides(base, {"stages.stoping.active_stopes": 3})
    html, _ = stope_view(tight, run(tight))
    assert "Set by <b>the stopes themselves</b>" in html
    short = apply_overrides(base, {"stages.stoping.active_stopes": 18, "stages.hauling.truck_count": 9})
    html, _ = stope_view(short, run(short))
    assert "Set by <b>loaders</b>" in html


def test_an_empty_mine_says_there_are_no_trucks_to_move_the_ore():
    base = load_profile(PROFILE)
    html, _ = stope_view(base, run(base))
    assert "no trucks" in html
