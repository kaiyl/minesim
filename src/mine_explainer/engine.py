import math
from collections.abc import Callable
from dataclasses import dataclass, field

from mine_explainer.context import MineProfile
from mine_explainer.validate import apply_overrides, get_param

GRAMS_PER_OZ = 31.1035
DAYS_PER_YEAR = 365


@dataclass(frozen=True)
class HoursStep:
    label: str
    hours: float


@dataclass(frozen=True)
class StageResult:
    key: str
    label: str
    capacity_t: float
    load_t: float
    ore_limit_t: float

    @property
    def utilization(self) -> float:
        return self.load_t / self.capacity_t if self.capacity_t else 0.0


@dataclass(frozen=True)
class Mucking:
    loader_t_per_day: float
    loaders: float
    on_development: float
    on_ore: float
    idle: float
    min_days: float
    days: float
    cycle_days: float
    limited_by: str
    stopes_working: float
    # The two halves of stoping, in tonnes of ore a day. The smaller one is the stage's limit.
    loader_cap_t: float = 0.0
    cycle_cap_t: float = 0.0


@dataclass(frozen=True)
class Results:
    hours: list[HoursStep]
    stages: list[StageResult]
    bottleneck: str
    ore_mined_t: float
    ore_milled_t: float
    waste_moved_t: float
    head_grade: float
    oz_recovered_per_day: float
    revenue_per_day: float
    cost_per_day: float
    cost_breakdown: dict[str, float]
    margin_per_day: float
    cost_per_oz: float
    margin_per_extra_t: float
    development_required_m: float
    development_coverage: float
    diesel_l_per_day: float
    co2e_t_per_day: float
    mucking: Mucking

    @property
    def oz_per_year(self) -> float:
        return self.oz_recovered_per_day * DAYS_PER_YEAR

    @property
    def margin_per_year(self) -> float:
        return self.margin_per_day * DAYS_PER_YEAR


@dataclass(frozen=True)
class Lever:
    label: str
    path: str
    change: Callable[[float], float] = field(repr=False)


@dataclass(frozen=True)
class LeverResult:
    label: str
    path: str
    old_value: float
    new_value: float
    margin_delta_per_year: float
    oz_delta_per_year: float
    new_bottleneck: str
    cost_per_year: float = 0.0

    @property
    def net_per_year(self) -> float:
        return self.margin_delta_per_year - self.cost_per_year


def _up(x: float, step: float = 1) -> float:
    return math.ceil(x / step - 1e-9) * step


def _down(x: float, step: float = 1) -> float:
    return math.floor(x / step + 1e-9) * step


# Percent changes land on values the sliders can show: whole minutes and metres, rates in 10 t/h steps.
LEVERS = [
    Lever("Add one truck", "stages.hauling.truck_count", lambda v: v + 1),
    Lever("Load trucks 5 points fuller", "stages.hauling.payload_fill", lambda v: min(v + 0.05, 1.0)),
    Lever("Cut truck round trip 10%", "stages.hauling.cycle_min", lambda v: _down(v * 0.9)),
    Lever("Raise truck uptime 3 points", "stages.hauling.availability", lambda v: min(v + 0.03, 0.98)),
    Lever("Add one loader", "stages.loading.loader_count", lambda v: v + 1),
    Lever("Shorten shift change 30 min", "time.shift_change_hours", lambda v: max(v - 0.5, 0)),
    Lever("Raise hoist rate 10%", "stages.hoisting.rated_tph", lambda v: _up(v * 1.1, 10)),
    Lever("Raise hoist uptime 3 points", "stages.hoisting.availability", lambda v: min(v + 0.03, 0.98)),
    Lever("Raise mill rate 10%", "stages.milling.rated_tph", lambda v: _up(v * 1.1, 10)),
    Lever("Raise mill uptime 3 points", "stages.milling.availability", lambda v: min(v + 0.03, 0.98)),
    Lever("Get more gold out of the rock", "stages.milling.recovery", lambda v: min(v + 0.01, 0.97)),
    Lever("Cut waste rock mixed in by 3 points", "stages.stoping.dilution", lambda v: max(v - 0.03, 0.05)),
    Lever("Mine one more stope at once", "stages.stoping.active_stopes", lambda v: v + 1),
    Lever("Drive tunnels 10% faster", "stages.development.rate_m_per_day", lambda v: _up(v * 1.1)),
    Lever("Cut paste cure time 3 days", "stages.stoping.cure_days", lambda v: max(v - 3, 3)),
]


def productive_hours(profile: MineProfile, availability: float, efficiency: float) -> list[HoursStep]:
    t = profile.time
    scheduled = t.scheduled_hours.value
    after_shift = scheduled - t.shift_change_hours.value
    after_blast = after_shift - t.blast_clearance_hours.value
    after_meal = max(after_blast - t.meal_break_hours.value, 0)
    after_breakdowns = after_meal * availability
    productive = after_breakdowns * efficiency
    return [
        HoursStep("Scheduled", scheduled),
        HoursStep("Shift change", after_shift - scheduled),
        HoursStep("Blasting and re-entry", after_blast - after_shift),
        HoursStep("Meal breaks", after_meal - after_blast),
        HoursStep("Breakdowns and maintenance", after_breakdowns - after_meal),
        HoursStep("Waiting and delays", productive - after_breakdowns),
        HoursStep("Productive", productive),
    ]


def run(profile: MineProfile) -> Results:
    s = profile.stages
    dilution = s.stoping.dilution.value
    ore_factor = 1 + dilution

    # Development keeps pace with the ore being mined, up to what the crews can drive (the slider).
    # So every tonne milled brings a fixed share of tunnel waste with it, and that waste shares the
    # loaders, trucks and hoist with the ore.
    dev = s.development
    dev_m_per_t = dev.required_m_per_kt_ore.value / 1000 / ore_factor
    waste_per_t = dev_m_per_t * dev.waste_t_per_m.value
    waste_up_per_t = waste_per_t * dev.waste_to_surface_fraction.value

    ld, hl = s.loading, s.hauling
    loader_hours = productive_hours(profile, ld.availability.value, ld.operating_efficiency.value)[-1].hours
    truck_steps = productive_hours(profile, hl.availability.value, hl.operating_efficiency.value)
    truck_hours = truck_steps[-1].hours

    st = s.stoping
    # Loaders muck the stopes and the development headings. Whatever development waste needs comes
    # off the top, and the rest is shared across the stopes being mucked. Mucking can't go faster than
    # the stope's draw points allow (muck_days), but too few loaders stretch it out.
    loader_t = ld.bucket_rated_t.value * ld.bucket_fill.value * 60 / ld.cycle_min.value * loader_hours
    ore_loader_cap = ld.loader_count.value * loader_t / (1 + waste_per_t)
    stope_t = st.stope_tonnes.value * ore_factor
    other_days = st.drill_blast_days.value + st.backfill_days.value + st.cure_days.value
    cycle_cap = st.active_stopes.value * stope_t / (other_days + st.muck_days.value)
    stoping_cap = min(cycle_cap, ore_loader_cap)
    limited_by = "loaders" if ore_loader_cap < cycle_cap else "stope cycle"

    # Daily tonnes each stage can move, and the waste it carries per tonne of ore.
    # Every stope needs tunnels driven to it first, so development caps how fast new ore opens up.
    dev_ore_limit = dev.rate_m_per_day.value * 1000 / dev.required_m_per_kt_ore.value * ore_factor

    capacities = {
        "development": (dev_ore_limit, 0.0),
        "stoping": (stoping_cap, 0.0),
        "hauling": (hl.truck_count.value * hl.payload_rated_t.value * hl.payload_fill.value
                    * 60 / hl.cycle_min.value * truck_hours, waste_up_per_t),
        "hoisting": (s.hoisting.rated_tph.value * 24 * s.hoisting.availability.value, waste_up_per_t),
        "milling": (s.milling.rated_tph.value * 24 * s.milling.availability.value, 0.0),
    }

    # Express every stage as the most diluted ore per day it would let through to the mill.
    limits = {k: cap / (1 + waste) for k, (cap, waste) in capacities.items()}
    bottleneck = min(limits, key=limits.get)
    ore_milled = limits[bottleneck]
    ore_mined = ore_milled / ore_factor
    dev_waste = ore_milled * waste_per_t
    waste_up = ore_milled * waste_up_per_t

    stages = [
        StageResult(k, getattr(s, k).label, cap, ore_milled * (1 + waste), limits[k])
        for k, (cap, waste) in capacities.items()
    ]
    stages.sort(key=lambda r: r.ore_limit_t)

    grade = profile.ore.in_situ_grade.value
    head_grade = (grade + dilution * st.dilution_grade.value) / ore_factor
    oz = ore_milled * head_grade / GRAMS_PER_OZ * s.milling.recovery.value
    price = profile.market.gold_price_per_oz.value
    revenue = oz * price

    c = profile.costs
    hauled = ore_milled + waste_up
    diesel_l = hauled * c.diesel_l_per_t_hauled.value
    breakdown = {
        "Fixed (labor, power, camp, overhead)": c.fixed_per_day.value,
        "Mining (drill, blast, ground support)": (ore_milled + dev_waste) * c.mining_variable_per_t.value,
        "Diesel": diesel_l * c.diesel_price_per_l.value,
        "Backfill": ore_milled * c.backfill_per_t_ore.value,
        "Milling": ore_milled * c.milling_variable_per_t.value,
    }
    cost = sum(breakdown.values())

    # What one more tonne through the mill earns once fixed costs are already paid.
    variable_per_t = (c.mining_variable_per_t.value + c.backfill_per_t_ore.value
                      + c.milling_variable_per_t.value
                      + c.diesel_l_per_t_hauled.value * c.diesel_price_per_l.value)
    revenue_per_t = head_grade / GRAMS_PER_OZ * s.milling.recovery.value * price

    dev_required = ore_mined / 1000 * s.development.required_m_per_kt_ore.value

    # Mucking only stretches past the draw-point limit when loaders are what's holding the mine back.
    loaders_binding = limited_by == "loaders" and ore_milled >= ore_loader_cap - 1e-6
    muck_days = (max(st.muck_days.value, st.active_stopes.value * stope_t / ore_loader_cap - other_days)
                 if loaders_binding and ore_loader_cap > 0 else st.muck_days.value)
    mucking = Mucking(
        loader_t_per_day=loader_t,
        loaders=ld.loader_count.value,
        on_development=dev_waste / loader_t if loader_t else 0.0,
        on_ore=ore_milled / loader_t if loader_t else 0.0,
        idle=max(ld.loader_count.value - (dev_waste + ore_milled) / loader_t, 0.0) if loader_t else 0.0,
        min_days=st.muck_days.value,
        days=muck_days,
        cycle_days=other_days + muck_days,
        limited_by=limited_by,
        loader_cap_t=ore_loader_cap,
        cycle_cap_t=cycle_cap,
        # Each stope gives up its ore once per cycle, so the ore the mine actually uses sets how many
        # stopes it keeps busy. The rest wait on whatever stage is holding the mine back.
        stopes_working=(min(st.active_stopes.value, ore_milled * (other_days + muck_days) / stope_t)
                        if stope_t else 0.0),
    )

    return Results(
        hours=truck_steps,
        stages=stages,
        bottleneck=bottleneck,
        ore_mined_t=ore_mined,
        ore_milled_t=ore_milled,
        waste_moved_t=dev_waste,
        head_grade=head_grade,
        oz_recovered_per_day=oz,
        revenue_per_day=revenue,
        cost_per_day=cost,
        cost_breakdown=breakdown,
        margin_per_day=revenue - cost,
        cost_per_oz=cost / oz if oz else float("inf"),
        margin_per_extra_t=revenue_per_t - variable_per_t,
        development_required_m=dev_required,
        development_coverage=s.development.rate_m_per_day.value / dev_required if dev_required else float("inf"),
        diesel_l_per_day=diesel_l,
        co2e_t_per_day=diesel_l * profile.emissions.diesel_kg_co2e_per_l.value / 1000,
        mucking=mucking,
    )


def change_cost(base: MineProfile, overrides: dict[str, float], levers: list[Lever] = LEVERS) -> float:
    """Rough yearly cost of moving levers away from the baseline: each lever's cost per step, times how
    many steps it moved. Moving a lever the other way (fewer trucks, say) saves that money instead."""
    total = 0.0
    for lever in levers:
        cost = base.lever_costs.get(lever.path)
        if cost is None or lever.path not in overrides:
            continue
        old = get_param(base, lever.path).value
        step = lever.change(old) - old
        if step:
            total += (overrides[lever.path] - old) / step * cost.value
    return total


def next_step(profile: MineProfile, lever: Lever) -> float:
    """Where one pull of the lever moves its dial, never past the slider's range."""
    p = get_param(profile, lever.path)
    return min(max(lever.change(p.value), p.range[0]), p.range[1])


def rank_levers(profile: MineProfile, levers: list[Lever] = LEVERS) -> list[LeverResult]:
    base = run(profile)
    ranked = []
    for lever in levers:
        old = get_param(profile, lever.path).value
        new = next_step(profile, lever)
        if abs(new - old) < 1e-9:
            continue
        r = run(apply_overrides(profile, {lever.path: new}))
        # Sized here, not just in the recommendation, so the table and the advice name the same change.
        ranked.append(sized(profile, LeverResult(
            lever.label, lever.path, old, new,
            r.margin_per_year - base.margin_per_year,
            r.oz_per_year - base.oz_per_year,
            r.bottleneck,
            cost.value if (cost := profile.lever_costs.get(lever.path)) else 0.0,
        )))
    # Rank by what's left after paying for the change, so cheap fixes can beat big ones.
    ranked.sort(key=lambda x: x.net_per_year, reverse=True)
    return ranked


# Loaders muck the stopes, so they count as a stoping lever.
LEVER_STAGE = {"loading": "stoping"}


def lever_stage(path: str) -> str:
    """The stage a lever works on, or "" for ones that touch every stage (like shift change)."""
    parts = path.split(".")
    return LEVER_STAGE.get(parts[1], parts[1]) if parts[0] == "stages" else ""


# Levers counted in whole machines or stopes, with how to say "add this many".
# One reads as a word, so a single step keeps the lever's own name.
COUNTED = {
    "stages.hauling.truck_count": lambda n: "Add one truck" if n == 1 else f"Add {n} trucks",
    "stages.loading.loader_count": lambda n: "Add one loader" if n == 1 else f"Add {n} loaders",
    "stages.stoping.active_stopes": lambda n: "Mine one more stope at once" if n == 1 else f"Mine {n} more stopes at once",
}


def sized(profile: MineProfile, rec: LeverResult, most: int = 30) -> LeverResult:
    """For trucks, loaders and stopes, how many to add before the red moves on: to another stage, or
    within stoping from loaders to the stopes themselves. Past that, one more adds no ore."""
    if rec.path not in COUNTED:
        return rec
    base = run(profile)
    p = get_param(profile, rec.path)
    old = p.value
    most = min(most, int(p.range[1] - old))
    at = lambda n: run(apply_overrides(profile, {rec.path: old + n}))
    n, r = 1, at(1)
    while n < most and r.bottleneck == base.bottleneck:
        nxt = at(n + 1)
        if nxt.ore_milled_t - r.ore_milled_t < 1:
            break
        n, r = n + 1, nxt
    unit = rec.cost_per_year / (rec.new_value - old) if rec.new_value != old else 0.0
    return LeverResult(COUNTED[rec.path](n), rec.path, old, old + n,
                       r.margin_per_year - base.margin_per_year, r.oz_per_year - base.oz_per_year,
                       r.bottleneck, unit * n)


def recommend(profile: MineProfile) -> LeverResult | None:
    """The best paying lever on the red stage, so the advice always matches what the mine shows.
    Falls back to the best paying lever anywhere when nothing on the red stage pays.
    It's always a row of rank_levers, so trucks, loaders and stopes come sized the same way."""
    bottleneck = run(profile).bottleneck
    paying = [x for x in rank_levers(profile) if x.net_per_year > 1]
    return next((x for x in paying if lever_stage(x.path) == bottleneck), paying[0] if paying else None)
