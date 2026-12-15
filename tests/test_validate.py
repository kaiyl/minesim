from pathlib import Path

import pytest

from mine_explainer.context import load_profile
from mine_explainer.validate import apply_overrides, get_param, low_confidence, validate

# A fixed mine for checking mechanics, so retuning the game's starting values doesn't move these tests.
PROFILE = Path(__file__).parent / "fixtures" / "mechanics_mine.yaml"


@pytest.fixture
def profile():
    return load_profile(PROFILE)


def test_default_profile_is_clean(profile):
    assert validate(profile) == []


def test_out_of_range_value_is_an_error(profile):
    p = apply_overrides(profile, {"stages.hauling.truck_count": 500})
    issues = validate(p)
    assert [i.path for i in issues if i.level == "error"] == ["stages.hauling.truck_count"]


def test_overloading_is_a_warning_not_an_error(profile):
    p = apply_overrides(profile, {"stages.hauling.payload_fill": 1.05})
    issues = validate(p)
    assert [(i.level, i.path) for i in issues] == [("warning", "stages.hauling.payload_fill")]


def test_lost_time_cannot_exceed_schedule(profile):
    p = apply_overrides(profile, {"time.scheduled_hours": 16, "time.shift_change_hours": 4,
                                  "time.blast_clearance_hours": 3, "time.meal_break_hours": 2})
    assert validate(p) == []
    p = apply_overrides(p, {"time.scheduled_hours": 8})
    assert any(i.path == "time" for i in validate(p))


def test_waste_cannot_be_richer_than_ore(profile):
    p = apply_overrides(profile, {"ore.in_situ_grade": 2, "stages.stoping.dilution_grade": 2})
    assert any(i.path == "stages.stoping.dilution_grade" for i in validate(p))


def test_overrides_are_tagged_and_do_not_touch_the_original(profile):
    p = apply_overrides(profile, {"stages.hauling.truck_count": 12})
    changed = get_param(p, "stages.hauling.truck_count")
    assert (changed.value, changed.source) == (12, "user input")
    assert get_param(profile, "stages.hauling.truck_count").value == 0


def test_low_confidence_list_includes_draft_guesses(profile):
    low = low_confidence(profile)
    assert "stages.hauling.cycle_min" in low
    assert "emissions.diesel_kg_co2e_per_l" not in low
