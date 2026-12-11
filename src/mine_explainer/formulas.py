from dataclasses import dataclass

from mine_explainer.context import MineProfile
from mine_explainer.engine import GRAMS_PER_OZ, Results, productive_hours
from mine_explainer.validate import get_param


@dataclass
class Term:
    label: str
    text: str
    path: str | None = None  # None for derived values and constants
    confidence: str | None = None


@dataclass
class Formula:
    stage: str
    title: str
    parts: list  # Terms and operator strings, in reading order
    result: str


def fmt(value: float, unit: str) -> str:
    if unit == "fraction":
        return f"{value:.0%}"
    if unit.startswith("USD"):
        return f"${value:,.2f}" if value < 10 else f"${value:,.0f}"
    if unit in ("loaders", "trucks", "stopes"):
        return f"{value:.0f}"
    if value >= 1000:
        return f"{value:,.0f} {unit}"
    return f"{value:,.4g} {unit}"


def _p(profile: MineProfile, path: str, label: str) -> Term:
    p = get_param(profile, path)
    return Term(label, fmt(p.value, p.unit), path, p.confidence)


def _d(label: str, text: str) -> Term:
    return Term(label, text)


def formulas(profile: MineProfile, r: Results) -> list[Formula]:
    """Each stage's capacity written out the way the engine computes it."""
    s = profile.stages
    P = lambda path, label: _p(profile, path, label)
    by_key = {x.key: x for x in r.stages}
    ld = s.loading
    loader_h = productive_hours(profile, ld.availability.value, ld.operating_efficiency.value)[-1].hours
    truck_h = r.hours[-1].hours
    dev = s.development
    waste_per_t = (dev.required_m_per_kt_ore.value / 1000 / (1 + s.stoping.dilution.value)
                   * dev.waste_t_per_m.value)
    waste_up_per_t = waste_per_t * dev.waste_to_surface_fraction.value
    per_t = lambda x: f"{x:.2f} t"
    t_day = lambda x: f"{x:,.0f} t/day"

    def hours(stage: str, stage_path: str, title: str, h: float) -> Formula:
        return Formula(stage, title, [
            "(", P("time.scheduled_hours", "Scheduled"), "−", P("time.shift_change_hours", "Shift change"),
            "−", P("time.blast_clearance_hours", "Blasting"), "−", P("time.meal_break_hours", "Meals"),
            ") ×", P(f"{stage_path}.availability", "Availability"),
            "×", P(f"{stage_path}.operating_efficiency", "Efficiency"),
        ], f"{h:.1f} h/day")

    stope_cycle = (s.stoping.drill_blast_days.value + s.stoping.muck_days.value
                   + s.stoping.backfill_days.value + s.stoping.cure_days.value)
    return [
        Formula("development", "Ore that development opens up", [
            P("stages.development.rate_m_per_day", "Tunnel advance"), "× 1,000 ÷",
            P("stages.development.required_m_per_kt_ore", "Tunnel per 1,000 t ore"),
            "× (1 +", P("stages.stoping.dilution", "Waste mixed in"), ")",
        ], t_day(by_key["development"].capacity_t)),
        Formula("development", "Waste rock from development", [
            _d("Tunnel driven", f"{r.development_required_m:.1f} m/day"), "×",
            P("stages.development.waste_t_per_m", "Waste per metre"),
        ], t_day(r.waste_moved_t)),
        Formula("stoping", "Stope cycle", [
            P("stages.stoping.drill_blast_days", "Drill and blast"), "+",
            P("stages.stoping.muck_days", "Fastest mucking"), "+",
            P("stages.stoping.backfill_days", "Fill"), "+", P("stages.stoping.cure_days", "Cure"),
        ], f"{stope_cycle:.0f} days"),
        Formula("stoping", "What the stopes allow", [
            P("stages.stoping.active_stopes", "Stopes at once"), "×",
            P("stages.stoping.stope_tonnes", "Ore per stope"), "× (1 +",
            P("stages.stoping.dilution", "Waste mixed in"), ") ÷", _d("Stope cycle", f"{stope_cycle:.0f} days"),
        ], t_day(s.stoping.active_stopes.value * s.stoping.stope_tonnes.value
                 * (1 + s.stoping.dilution.value) / stope_cycle)),
        hours("stoping", "stages.loading", "Productive hours per loader", loader_h),
        Formula("stoping", "What the loaders allow", [
            P("stages.loading.loader_count", "Loaders"), "×", P("stages.loading.bucket_rated_t", "Bucket size"),
            "×", P("stages.loading.bucket_fill", "Bucket fill"), "× 60 ÷",
            P("stages.loading.cycle_min", "Bucket cycle"), "×", _d("Loader hours", f"{loader_h:.1f} h/day"),
            "÷ (1 +", _d("Tunnel waste per t ore", per_t(waste_per_t)), ")",
        ], t_day(r.mucking.loaders * r.mucking.loader_t_per_day / (1 + waste_per_t))),
        hours("hauling", "stages.hauling", "Productive hours per truck", truck_h),
        Formula("hauling", "What the trucks allow", [
            P("stages.hauling.truck_count", "Trucks"), "×", P("stages.hauling.payload_rated_t", "Truck size"),
            "×", P("stages.hauling.payload_fill", "How full"), "× 60 ÷",
            P("stages.hauling.cycle_min", "Round trip"), "×", _d("Truck hours", f"{truck_h:.1f} h/day"),
            "÷ (1 +", _d("Waste up per t ore", per_t(waste_up_per_t)), ")",
        ], t_day(by_key["hauling"].ore_limit_t)),
        Formula("hoisting", "What the hoist allows", [
            P("stages.hoisting.rated_tph", "Hoist rate"), "× 24 ×",
            P("stages.hoisting.availability", "Availability"), "÷ (1 +",
            _d("Waste up per t ore", per_t(waste_up_per_t)), ")",
        ], t_day(by_key["hoisting"].ore_limit_t)),
        Formula("milling", "What the mill allows", [
            P("stages.milling.rated_tph", "Mill rate"), "× 24 ×", P("stages.milling.availability", "Availability"),
        ], t_day(by_key["milling"].ore_limit_t)),
        Formula("milling", "Gold poured", [
            _d("Ore through the bottleneck", t_day(r.ore_milled_t)), "×",
            _d("Head grade", f"{r.head_grade:.2f} g/t"), f"÷ {GRAMS_PER_OZ:.2f} g/oz ×",
            P("stages.milling.recovery", "Gold recovered"),
        ], f"{r.oz_recovered_per_day:,.0f} oz/day"),
        Formula("money", "Margin", [
            _d("Ounces", f"{r.oz_recovered_per_day:,.0f} oz/day"), "×",
            P("market.gold_price_per_oz", "Gold price"), "−",
            P("costs.fixed_per_day", "Fixed costs"), "−", _d("Variable costs", f"${r.cost_per_day - profile.costs.fixed_per_day.value:,.0f}/day"),
        ], f"${r.margin_per_day:,.0f}/day"),
    ]
