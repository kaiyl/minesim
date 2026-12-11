from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from mine_explainer.context import MineProfile, Param

Level = Literal["error", "warning"]


@dataclass(frozen=True)
class Issue:
    level: Level
    path: str
    message: str


def iter_params(profile: MineProfile) -> Iterator[tuple[str, Param]]:
    def walk(node, prefix):
        if isinstance(node, Param):
            yield prefix, node
            return
        for name in type(node).model_fields:
            child = getattr(node, name)
            if isinstance(child, BaseModel):
                yield from walk(child, f"{prefix}.{name}" if prefix else name)

    yield from walk(profile, "")


def get_param(profile: MineProfile, path: str) -> Param:
    node = profile
    for part in path.split("."):
        node = getattr(node, part)
    if not isinstance(node, Param):
        raise KeyError(f"{path} is not a parameter")
    return node


def apply_overrides(profile: MineProfile, overrides: dict[str, float]) -> MineProfile:
    # Slider changes become context too, tagged so the UI knows a person set them.
    updated = profile.model_copy(deep=True)
    for path, value in overrides.items():
        param = get_param(updated, path)
        if param.value == value:
            continue
        param.value = value
        param.source = "user input"
        param.confidence = "high"
    return updated


def validate(profile: MineProfile) -> list[Issue]:
    issues: list[Issue] = []

    for path, param in iter_params(profile):
        if param.range is None:
            continue
        low, high = param.range
        if not low <= param.value <= high:
            issues.append(Issue(
                "error", path,
                f"{param.value} {param.unit} is outside the plausible range {low} to {high}.",
            ))

    t = profile.time
    lost = t.shift_change_hours.value + t.blast_clearance_hours.value + t.meal_break_hours.value
    if lost >= t.scheduled_hours.value:
        issues.append(Issue(
            "error", "time",
            f"Shift change, blasting and meals ({lost} h) use up all {t.scheduled_hours.value} scheduled hours.",
        ))

    s = profile.stages
    if s.stoping.dilution_grade.value >= profile.ore.in_situ_grade.value:
        issues.append(Issue(
            "error", "stages.stoping.dilution_grade",
            "Waste rock can't carry more gold than the ore itself.",
        ))

    # Overloading is plausible but risky, so flag it without blocking.
    if s.hauling.payload_fill.value > 1.0:
        issues.append(Issue(
            "warning", "stages.hauling.payload_fill",
            "Trucks are loaded past rated capacity, which risks engine and frame failures.",
        ))
    if s.loading.bucket_fill.value > 1.0:
        issues.append(Issue(
            "warning", "stages.loading.bucket_fill",
            "Loader buckets are filled past rated capacity.",
        ))

    return issues


def low_confidence(profile: MineProfile) -> list[str]:
    return [path for path, p in iter_params(profile) if p.confidence == "low"]
