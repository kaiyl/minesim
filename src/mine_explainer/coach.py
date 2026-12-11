from dataclasses import dataclass

from mine_explainer.context import MineProfile
from mine_explainer.controls import CONTROLS
from mine_explainer.engine import LeverResult, Results, run
from mine_explainer.validate import apply_overrides

# Which stage each sidebar lever belongs to, so the coach can say a change missed the bottleneck.
STAGE_OF = {path: stages[0] for _, stages, controls in CONTROLS if stages for path, *_ in controls}
LABEL_OF = {path: label for _, _, controls in CONTROLS for path, label, *_ in controls}
NAMES = {"development": "development", "stoping": "stoping and mucking", "hauling": "hauling",
         "hoisting": "the hoist", "milling": "the mill"}


@dataclass
class Line:
    icon: str
    title: str
    text: str


def _oz(x: float) -> str:
    a = abs(x)
    return f"{a / 1000:,.0f}k oz" if a >= 1000 else f"{a:,.0f} oz"


def _money(x: float) -> str:
    a = abs(x)
    return f"${a / 1e6:,.0f}M" if a >= 1e7 else f"${a / 1e6:,.1f}M" if a >= 1e6 else f"${a:,.0f}"


def _going_on(profile: MineProfile, r: Results) -> str:
    s = profile.stages
    by = {x.key: x for x in r.stages}
    if r.ore_milled_t <= 0:
        return f"Nothing is moving. {NAMES[r.bottleneck].capitalize()} has no capacity at all."
    active = int(s.stoping.active_stopes.value)
    waiting = active - round(active * by["stoping"].utilization)
    stopes = f"{waiting} of {active} stopes sit full of broken ore" if waiting else "every stope is busy"
    m = r.mucking
    return {
        "hauling": f"The trucks can't keep up, so {stopes}, waiting for a ride.",
        "hoisting": f"The hoist is maxed out. Ore stacks up at the bottom of the shaft, and {stopes}.",
        "milling": f"The mill is full. The trucks and stopes could send more, but the mill takes "
                   f"{round(r.ore_milled_t, -2):,.0f} t a day and no more.",
        "development": f"Crews can't drive tunnels fast enough to open new ground, so {stopes} with nowhere new to go.",
        "stoping": (f"Not enough loaders. Each stope takes {m.days:.0f} days to muck instead of {m.min_days:.0f}, "
                    f"and trucks sit parked with nothing to haul." if m.limited_by == "loaders"
                    else "The stopes are the limit. Every one is busy, and the trucks have room to spare."),
    }[r.bottleneck]


def _you_changed(base: MineProfile, overrides: dict[str, float], r: Results, b: Results) -> str:
    if not overrides:
        return "Nothing yet. Move any slider and watch the red pill."
    gain = r.oz_per_year - b.oz_per_year
    parts = []
    if r.bottleneck != b.bottleneck and gain > 0:
        parts.append(f"🎉 You moved the bottleneck! It was {NAMES[b.bottleneck]}, now it's {NAMES[r.bottleneck]}.")
    elif r.bottleneck != b.bottleneck:
        parts.append(f"You made a new bottleneck: {NAMES[r.bottleneck]} is now tighter than {NAMES[b.bottleneck]} was.")
    if abs(gain) < 500:
        parts.append("Gold didn't move at all.")
    else:
        parts.append(f"That {'added' if gain > 0 else 'cost'} {_oz(gain)} a year.")
    # Each change undone on its own: the ones that make no difference missed the bottleneck.
    idle = [p for p in overrides if STAGE_OF.get(p, r.bottleneck) != r.bottleneck and abs(
        run(apply_overrides(base, {k: v for k, v in overrides.items() if k != p})).oz_per_year - r.oz_per_year) < 500]
    if idle:
        names = " and ".join(LABEL_OF[p].split(" (")[0].lower() for p in idle[:2])
        stage = NAMES[STAGE_OF[idle[0]]]
        parts.append(f"Your {names} change did nothing, because {stage} isn't the bottleneck. "
                     "That's the big lesson: only the bottleneck matters.")
    return " ".join(parts)


def _try_this(r: Results, best: LeverResult | None) -> str:
    if best is None:
        return "Nothing on the list pays for itself right now. This mine is tuned about as well as it gets."
    where = (f" The red pill should jump to {NAMES[best.new_bottleneck]}." if best.new_bottleneck != r.bottleneck
             else " Gold goes up, and the bottleneck stays put.")
    return f"{best.label}, worth about +{_money(best.net_per_year)} a year.{where}"


def _facts(profile: MineProfile, r: Results) -> list[str]:
    s, m = profile.stages, r.mucking
    stops = -sum(h.hours for h in r.hours if h.label in ("Shift change", "Blasting and re-entry", "Meal breaks"))
    facts = []
    if r.bottleneck == "hauling" and s.hauling.payload_fill.value < 0.95:
        facts.append(f"A truck leaving {s.hauling.payload_fill.value:.0%} full wastes "
                     f"{1 - s.hauling.payload_fill.value:.0%} of every trip. Mines weigh every load with payload "
                     "sensors to catch it.")
    if m.limited_by == "loaders" and m.days > m.min_days:
        facts.append("Too many stopes for the loaders leaves broken ore sitting for months. Real planners open "
                     "fewer stopes instead.")
    if s.stoping.dilution.value >= 0.2:
        facts.append("More waste rock mixed in means more tonnes but less gold. The mill can't tell rock from ore, "
                     "so it grinds both.")
    facts += [
        f"One more tonne through the bottleneck is worth about ${r.margin_per_extra_t:,.0f}, because most of the "
        "mine's costs are fixed. Anywhere else, an extra tonne of capacity is worth $0.",
        f"Machines lose {stops:.1f} hours a day to shift change, meals and the blast before anything breaks. "
        "Remote-controlled loaders can keep mucking through some of it.",
        "A round trip gets longer every year as the mine goes deeper, so the same trucks move less ore each year.",
    ]
    return facts


def coach(base: MineProfile, profile: MineProfile, overrides: dict[str, float], r: Results, b: Results,
          best: LeverResult | None, turn: int = 0) -> list[Line]:
    """Four short lines that react to what the player just did. turn rotates the mine fact."""
    facts = _facts(profile, r)
    return [
        Line("🎯", "What's going on", _going_on(profile, r)),
        Line("🔁", "What you changed", _you_changed(base, overrides, r, b)),
        Line("🧪", "Try this", _try_this(r, best)),
        Line("💡", "Mine fact", facts[turn % len(facts)]),
    ]
