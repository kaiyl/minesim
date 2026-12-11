import re
from pathlib import Path

import pytest

from mine_explainer.context import load_profile
from mine_explainer.engine import run
from mine_explainer.scene import scene_html
from mine_explainer.validate import apply_overrides

PROFILE = Path(__file__).parent.parent / "profiles" / "underground_gold.yaml"


@pytest.fixture
def profile():
    return load_profile(PROFILE)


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
    profile = load_profile(PROFILE)
    assert "Waiting on trucks" in scene_html(profile, run(profile))
    short = apply_overrides(profile, {"stages.loading.loader_count": 3})
    html = scene_html(short, run(short))
    assert "waiting on loaders" in html
    assert "Waiting on trucks" not in html


def test_whole_mine_leaves_the_stope_cycle_to_the_stope_tab():
    profile = load_profile(PROFILE)
    html = scene_html(profile, run(profile))
    mine = html[html.index('id="mineView"'):html.index('id="stopeView"')]
    assert "Look inside the stopes" in mine
    for step in ("Laser scan", "Pumping paste", "Overbreak"):
        assert step not in mine


def test_development_reads_as_ahead_and_stoping_as_stopes_working(profile):
    html = scene_html(profile, run(profile))
    assert "Development · 29% ahead" in html
    assert "17 of 24 stopes" in html
