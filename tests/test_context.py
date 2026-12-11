from pathlib import Path

import pytest
from pydantic import ValidationError

from mine_explainer.context import load_profile

PROFILE = Path(__file__).parent.parent / "profiles" / "underground_gold.yaml"


def test_profile_loads():
    profile = load_profile(PROFILE)
    assert profile.mine.type == "underground_gold"
    assert profile.stages.hauling.payload_rated_t.unit == "t"


def test_every_default_sits_inside_its_range():
    profile = load_profile(PROFILE)
    for section in profile.model_dump().values():
        for key, item in _params(section):
            low, high = item["range"]
            assert low <= item["value"] <= high, key


def test_unknown_fields_are_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(PROFILE.read_text().replace("\nore:\n", "\nore:\n  typo_field: 1\n", 1))
    with pytest.raises(ValidationError):
        load_profile(bad)


def _params(node, prefix=""):
    if isinstance(node, dict):
        if "value" in node and "range" in node:
            yield prefix, node
        else:
            for key, child in node.items():
                yield from _params(child, f"{prefix}.{key}")
