"""The game on top of the engine. The mine starts with no trucks, the player deploys the first one, then
fixes whatever holds the mine back, one step at a time, until the mine hits its gold goal."""
from dataclasses import dataclass

from mine_explainer.context import MineProfile
from mine_explainer.controls import from_widget, to_widget
from mine_explainer.engine import LEVERS, Lever, Results, change_cost, next_step, run
from mine_explainer.numbers import money
from mine_explainer.validate import apply_overrides, get_param

TRUCKS = "stages.hauling.truck_count"

# One icon per fix, so a button reads at a glance on a phone.
ICON = {
    "stages.hauling.truck_count": "🚚",
    "stages.hauling.payload_fill": "📦",
    "stages.hauling.cycle_min": "⏱️",
    "stages.hauling.availability": "🔧",
    "stages.loading.loader_count": "🚜",
    "time.shift_change_hours": "🕒",
    "stages.hoisting.rated_tph": "🏗️",
    "stages.hoisting.availability": "🔧",
    "stages.milling.rated_tph": "⚙️",
    "stages.milling.availability": "🔧",
    "stages.milling.recovery": "🪙",
    "stages.stoping.dilution": "🪨",
    "stages.stoping.active_stopes": "💥",
    "stages.development.rate_m_per_day": "⛏️",
    "stages.stoping.cure_days": "⏳",
}


@dataclass(frozen=True)
class Fix:
    lever: Lever
    old: float
    new: float
    cost_per_year: float  # what this one step adds to the mine's yearly running costs


def fix(base: MineProfile, overrides: dict[str, float], lever: Lever) -> Fix | None:
    """One press of a fix button: the lever's next step, as its slider will hold it.
    None when the dial is already as far as this mine allows."""
    profile = apply_overrides(base, overrides)
    old = get_param(profile, lever.path).value
    new = from_widget(lever.path, to_widget(lever.path, next_step(profile, lever)))
    if abs(new - old) < 1e-9:
        return None
    cost = change_cost(base, {**overrides, lever.path: new}) - change_cost(base, overrides)
    return Fix(lever, old, new, cost)


# What the game offers for each limit. Two choices at most, usually "buy more" first and "run what you have
# better" second. The other levers are still on the sliders and in the ranked table.
CHOICES = {
    "hauling": [TRUCKS, "stages.hauling.payload_fill"],
    "loaders": ["stages.loading.loader_count", "stages.stoping.cure_days"],
    "stopes": ["stages.stoping.cure_days", "stages.loading.loader_count"],
    "development": ["stages.development.rate_m_per_day"],
    "hoisting": ["stages.hoisting.rated_tph", "stages.hoisting.availability"],
    "milling": ["stages.milling.rated_tph", "stages.milling.recovery"],
}


def fixes_for(limit: str) -> list[Lever]:
    by_path = {lever.path: lever for lever in LEVERS}
    return [by_path[path] for path in CHOICES[limit]]


def panel_fixes(r: Results) -> list[Lever]:
    """The buttons for the current limit. Inside stoping they keep one order whichever is the answer, so the
    order doesn't give it away."""
    return fixes_for("loaders" if r.bottleneck == "stoping" else limit(r))


def other_fixes(r: Results) -> list[Lever]:
    """The main fix for each stage that isn't the limit, for trying a move off the red."""
    stoping = "loaders" if r.mucking.limited_by == "loaders" else "stopes"
    stages = ["development", stoping, "hauling", "hoisting", "milling"]
    red = limit(r)
    skip = {"loaders", "stopes"} if r.bottleneck == "stoping" else {red}
    return [fixes_for(k)[0] for k in stages if k not in skip]


def best_fix(base: MineProfile, overrides: dict[str, float], r: Results) -> Fix | None:
    """The hint: the main fix for the current limit, or the second if the first is maxed out. Always the main
    one while it can move, since a cheaper tweak can leave a stage just big enough to turn red again later."""
    return next((f for lever in fixes_for(limit(r)) if (f := fix(base, overrides, lever))), None)


def limit(r: Results) -> str:
    """What holds the mine back, split the way the fixes are: loaders and stopes are both stoping."""
    if r.bottleneck == "stoping":
        return "loaders" if r.mucking.limited_by == "loaders" else "stopes"
    return r.bottleneck


LIMITS = {
    "development": ("You need faster tunneling.", "Development", "Crews can't open up new stopes fast enough."),
    "stopes": ("You need more stopes.", "Stoping", "Every stope the plan allows is already being mined."),
    "loaders": ("You need more loaders.", "Stoping", "Blasted ore sits in the stopes until a loader gets to it."),
    "hauling": ("You need more trucks.", "Hauling", "Broken ore waits at the stopes for a ride to the shaft."),
    "hoisting": ("You need a faster hoist.", "Hoisting", "Ore queues at the bottom of the shaft."),
    "milling": ("You need a bigger mill.", "Milling", "It's grinding all the ore it can."),
}


def limit_line(r: Results, before: Results | None = None) -> str:
    """What holds the mine back now. Given the mine before the last move, it says whether that moved.
    For stoping it doesn't say why. Finding that out is what the Inside the stopes view is for."""
    if r.bottleneck == "stoping":
        if before is not None and before.bottleneck == "stoping":
            return "**Stoping is still the bottleneck.** It might not be the same problem as last time."
        now = "Stoping" if before is None else "Now stoping"
        return f"**{now} is the bottleneck.** Is it the loaders, or is the paste taking too long to set?"
    need, stage, why = LIMITS[limit(r)]
    if before is None:
        return f"**{stage} is the bottleneck. {need}** {why}"
    if limit(before) == limit(r):
        return f"**{stage} is still the bottleneck. {need}** {why}"
    return f"**Now {stage.lower()} is the bottleneck. {need}** {why}"


# The win, in ounces of gold a day. It's about what this mine makes once its mill is full, and it stays put
# while you play, so richer ore or better recovery can get you there a little before the mill fills.
GOAL_OZ = 880


def oz_a_day(r: Results) -> int:
    """Rounded as the game shows it, so the win and the messages agree with the number on screen."""
    return round(r.oz_recovered_per_day)


def won(r: Results) -> bool:
    return oz_a_day(r) >= GOAL_OZ


def goal_share(r: Results) -> float:
    """How far the progress bar is filled."""
    return min(oz_a_day(r) / GOAL_OZ, 1.0)


def goal_line(r: Results) -> str:
    """The label on the progress bar."""
    if won(r):
        return f"**{oz_a_day(r):,} oz a day. Goal hit**"
    return f"**{oz_a_day(r):,} of {GOAL_OZ} oz a day**"


def moves_to_win(base: MineProfile, moves: list[dict]) -> int | None:
    """How many moves it took to first hit the goal. None if none of them did, say when a slider got it there."""
    for n, move in enumerate(moves, 1):
        if won(run(apply_overrides(base, move["after"]))):
            return n
    return None


@dataclass(frozen=True)
class Outcome:
    oz_per_day: int  # how far the number on the progress bar moved
    net_per_year: float  # margin added after the change pays its own running cost
    cost_per_year: float


def outcome(base: MineProfile, before: dict[str, float], after: dict[str, float]) -> Outcome:
    a, b = run(apply_overrides(base, before)), run(apply_overrides(base, after))
    cost = change_cost(base, after) - change_cost(base, before)
    return Outcome(oz_a_day(b) - oz_a_day(a), b.margin_per_year - a.margin_per_year - cost, cost)


def intro() -> str:
    return "**Nothing is moving the ore.** It's blasted and waiting at the stopes, but the mine has no trucks."


def move_line(label: str, out: Outcome, first_truck: bool = False) -> str:
    """What the last move did, in one line."""
    if first_truck:
        return f"🚚 **Your first truck is hauling.** Gold is flowing, {out.oz_per_day:,} oz a day."
    if out.oz_per_day < 0:
        return f"🔻 **{label} lost gold**, {-out.oz_per_day:,} oz a day less."
    if out.oz_per_day == 0:
        cost = f" It costs {money(out.cost_per_year)} a year." if out.cost_per_year > 1 else ""
        return f"➖ **{label} added no gold.**{cost}"
    gain = f"+{out.oz_per_day:,} oz a day"
    if out.net_per_year < 0:
        return f"⚠️ **{label}.** {gain}, but it costs more than that gold earns ({money(out.net_per_year)} a year)."
    return f"✅ **{label}.** {gain}, earning +{money(out.net_per_year)} a year after its running cost."


def win_line(moves: int | None) -> str:
    took = f" in {moves} moves" if moves and moves > 1 else ""
    return f"🏆 **You win! {GOAL_OZ} oz a day{took}.** Keep going if you want to see how much more this mine can make."
