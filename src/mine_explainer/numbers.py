from mine_explainer.context import MineProfile
from mine_explainer.engine import DAYS_PER_YEAR, Results


def money(x: float) -> str:
    # Rounded for reading at a glance. The math section keeps the exact figures.
    sign, a = ("-" if x < 0 else ""), abs(x)
    if a >= 1e9:
        return f"{sign}${a / 1e9:.1f}B"
    if a >= 1e7:
        return f"{sign}${a / 1e6:,.0f}M"
    if a >= 1e5:
        return f"{sign}${a / 1e6:.1f}M"
    return f"{sign}${round(a, -1):,.0f}"


def ounces(x: float) -> str:
    a = abs(x)
    return f"{a / 1000:,.0f}k oz" if a >= 1000 else f"{round(a, -1):,.0f} oz"


def _m(x: float) -> str:
    # A loss keeps its minus sign, so a mine with no trucks reads as losing money, not making it.
    sign, a = ("-" if x < 0 else ""), abs(x)
    if a >= 1e9:
        return f"{sign}${a / 1e9:.1f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:,.0f}M" if a >= 1e7 else f"{sign}${a / 1e6:.1f}M"
    if a >= 1e3:
        return f"{sign}${a / 1e3:,.0f}k"
    return f"{sign}${round(a, -1):,.0f}"


def explain(profile: MineProfile, r: Results, extra: float = 0.0) -> dict[str, list[str]]:
    """Each front-page number as a few plain steps, using the same figures the engine used."""
    s = profile.stages
    ore, grade, rec = r.ore_milled_t, r.head_grade, s.milling.recovery.value
    oz_day, price = r.oz_recovered_per_day, profile.market.gold_price_per_oz.value
    fixed = profile.costs.fixed_per_day.value
    extra_day = extra / DAYS_PER_YEAR
    label = {x.key: x.label for x in r.stages}[r.bottleneck]
    cost_day = r.cost_per_day + extra_day
    grams = ore * grade * rec
    others = sorted((x for x in r.stages if x.key != r.bottleneck), key=lambda x: x.ore_limit_t)
    # Each number: one line of arithmetic, then one plain sentence on why.
    out = {
        "gold": [f"{round(ore, -2):,.0f} t of ore a day × {grade:.1f} g/t × {rec:.0%} recovered = "
                 f"{round(grams, -2):,.0f} g = **{oz_day:,.0f} oz a day**, or {ounces(oz_day * DAYS_PER_YEAR)} a year.",
                 f"{label} is the bottleneck, so it decides how much ore gets through."],
        "cost": ([f"{_m(cost_day)} a day to run ÷ {oz_day:,.0f} oz a day = **${round(cost_day / oz_day, -1):,.0f} an ounce**.",
                  f"{_m(fixed)} of that is fixed, so more ounces make each one cheaper."
                  + (f" Includes {_m(extra_day)} a day for what you added." if extra_day > 1 else "")]
                 if oz_day else ["No gold is coming out, so there's no cost per ounce."]),
        "margin": [f"{oz_day:,.0f} oz × ${price:,.0f} − {_m(cost_day)} costs = **{_m(r.margin_per_day - extra_day)} a day**, "
                   f"or {_m((r.margin_per_day - extra_day) * DAYS_PER_YEAR)} a year.",
                   f"One more tonne through the bottleneck adds about {_m(r.margin_per_extra_t)}."],
        "bottleneck": [f"**{label}** can pass the least ore: **{round(next(x for x in r.stages if x.key == r.bottleneck).ore_limit_t, -2):,.0f} t a day**.",
                       "Next: " + " · ".join(f"{x.label} {round(x.ore_limit_t, -2):,.0f}" for x in others) + "."],
    }
    return out
