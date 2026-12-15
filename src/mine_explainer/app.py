import sys
from pathlib import Path

# Streamlit Cloud pulls a push without restarting Python. This file reruns from disk, but the modules
# it imports stay cached at their old versions, so drop them whenever a file in this folder changes.
# The imports have to come after that.
# ruff: noqa: E402
SOURCE_STAMP = max(f.stat().st_mtime for f in Path(__file__).parent.glob("*.py"))
if getattr(sys.modules.get("mine_explainer"), "source_stamp", SOURCE_STAMP) != SOURCE_STAMP:
    for name in [n for n in sys.modules if n.split(".")[0] == "mine_explainer"]:
        del sys.modules[name]

import altair as alt
import pandas as pd
import streamlit as st

import mine_explainer
from mine_explainer.context import load_profile
from mine_explainer.controls import CONTROLS, HELP, IN_MONEY, LEVER_PATHS, SECONDARY
from mine_explainer.engine import change_cost, lever_stage, rank_levers, recommend, run
from mine_explainer.formulas import Term, fmt, formulas
from mine_explainer.numbers import explain
from mine_explainer.scene import ORDER, scene_html, spare
from mine_explainer.validate import apply_overrides, get_param, validate

mine_explainer.source_stamp = SOURCE_STAMP

PROFILE_PATH = Path(__file__).parents[2] / "profiles" / "underground_gold.yaml"

ICONS = {"Development": "⛏️", "Stoping and mucking": "💥", "Hauling": "🚚", "Hoisting": "🏗️", "Milling": "⚙️", "Working day": "🕒"}
SIDEBAR_CSS = """<style>
[class*="st-key-grp_hot"] { border: 2px solid #e5484d !important; background: rgba(229, 72, 77, 0.10); }
[class*="st-key-grp_cool"] { opacity: 0.92; }
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.3rem; }
section[data-testid="stSidebar"] [class*="st-key-grp"] { padding: 0.6rem 0.8rem; }
section[data-testid="stSidebar"] [data-testid="stSlider"] { padding-bottom: 0; }
section[data-testid="stSidebar"] [data-testid="stSliderTickBar"] { display: none; }
section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { font-size: 0.85rem; }
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { margin-bottom: 0; }
section[data-testid="stSidebar"] h3 { padding: 0.2rem 0; font-size: 1.05rem; }
section[data-testid="stSidebar"] [class*="st-key-grp"] > div:first-child [data-testid="stMarkdownContainer"] p { margin-bottom: 0.4rem; }
section[data-testid="stSidebar"] [data-testid="stSlider"] { margin-bottom: 0.5rem; }
h1 { font-weight: 800 !important; letter-spacing: -0.02em; }
h2, h3 { font-weight: 700 !important; letter-spacing: -0.01em; }
/* The four numbers read like a game HUD: dark panel, gold figures. */
[data-testid="stMetric"] { background: #1b2a3a; border-color: #1b2a3a !important;
                           box-shadow: 0 2px 6px rgba(20, 30, 50, 0.18); }
[data-testid="stMetricValue"] { font-weight: 700; color: #f5c542; font-variant-numeric: tabular-nums; }
[data-testid="stMetricLabel"] p { color: #b8c4d0; font-size: 0.8rem; text-transform: uppercase;
                                  letter-spacing: 0.05em; }
[data-testid="stMetric"] [data-testid="stTooltipIcon"] svg,
[data-testid="stMetric"] [data-testid="stTooltipHoverTarget"] svg { color: #f5c542 !important;
                                                                      stroke: #f5c542 !important; opacity: 1; }
[class*="st-key-advisor"] { background: #fff8e1; border-color: #f5c542 !important; }
</style>"""

LOWER_IS_BETTER = {"stages.stoping.dilution", "stages.stoping.cure_days", "stages.hauling.cycle_min",
                   "time.shift_change_hours", "time.blast_clearance_hours"}


def base_profile():
    # Not cached: a cached profile outlives code reloads and its classes stop matching.
    return load_profile(PROFILE_PATH)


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


def _from_widget(kind: str, value) -> float:
    return value / 100 if kind == "pct" else float(value)


def _current_overrides(profile) -> dict[str, float]:
    overrides = {}
    for _, _, controls in CONTROLS:
        for path, _, kind, _ in controls:
            if path in st.session_state:
                value = _from_widget(kind, st.session_state[path])
                if abs(value - get_param(profile, path).value) > 1e-9:
                    overrides[path] = value
    return overrides


def _reset():
    for _, _, controls in CONTROLS:
        for path, *_ in controls:
            st.session_state.pop(path, None)
    for key in [k for k in st.session_state if k == "hours_hauling" or str(k).startswith("assume_")]:
        st.session_state.pop(key)
    # Folds, the mine view's clock and gold counter are keyed on this, so bumping it starts them fresh.
    st.session_state["reset_n"] = st.session_state.get("reset_n", 0) + 1


def _rn() -> int:
    return st.session_state.get("reset_n", 0)


LABELS = {path: label for _, _, controls in CONTROLS for path, label, *_ in controls}


def baseline_bar(base, overrides: dict[str, float]):
    if not overrides:
        return
    changes = []
    for path, value in overrides.items():
        p = get_param(base, path)
        changes.append(f"{LABELS.get(path, path)} **{fmt(p.value, p.unit)} → {fmt(value, p.unit)}**")
    left, right = st.columns([5, 1], vertical_alignment="center")
    left.markdown("Changed from the baseline: " + " · ".join(changes))
    right.button("↺ Reset to baseline", on_click=_reset, type="primary", width="stretch", key="reset_main")


def earns(lever) -> str:
    """The same money sentence for every recommendation: what it earns after paying for itself."""
    gain = ("+" if lever.net_per_year > 0 else "") + money(lever.net_per_year)
    cost = f", after ~{money(lever.cost_per_year)} a year in running costs" if lever.cost_per_year > 0 else " with no added cost"
    return f"Earns about {gain} a year{cost}."


def next_red(r, best) -> str:
    """Where the red goes once the recommendation is done, so the trainee knows what comes next."""
    if best.new_bottleneck != r.bottleneck:
        label = next(x.label for x in r.stages if x.key == best.new_bottleneck)
        return f" Then {label} is the limit."
    if best.path == "stages.loading.loader_count":
        return " Then the stopes themselves are the limit."
    return ""


def _slider(base, path, label, kind, step, tip):
    p = get_param(base, path)
    low, high = p.range
    if kind == "pct":
        st.slider(f"{label} (%)", round(low * 100), round(high * 100),
                  round(p.value * 100), step, key=path, help=tip)
    elif kind == "int":
        st.slider(label, int(low), int(high), int(p.value), step, key=path, help=tip)
    else:
        st.slider(label, float(low), float(high), float(p.value), float(step), key=path, help=tip)


def sidebar(profile):
    overrides = _current_overrides(profile)
    if overrides:
        st.sidebar.button("↺ Reset to baseline", on_click=_reset, key="reset_side")

    try:
        current = apply_overrides(profile, overrides)
        now = run(current)
    except (ValueError, ZeroDivisionError):
        current, now = None, None
    if now:
        label = next(x.label for x in now.stages if x.key == now.bottleneck)
        st.sidebar.markdown(f"### :red[🔴 Bottleneck: {label}]")

    def effect(path, kind, step) -> str:
        # Nudge the lever one step in its helpful direction and see if the engine makes more gold.
        if now is None:
            return ""
        p = get_param(current, path)
        direction = -1 if path in LOWER_IS_BETTER else 1
        nudge = step / 100 if kind == "pct" else step
        value = min(max(p.value + direction * nudge, p.range[0]), p.range[1])
        try:
            gain = run(apply_overrides(current, {path: value})).oz_per_year - now.oz_per_year
        except (ValueError, ZeroDivisionError):
            return ""
        if gain > now.oz_per_year * 0.001:
            return f"{'Lower' if direction < 0 else 'Raise'} it for more gold right now."
        return ""

    def slider(path, label, kind, step):
        # Hints live in the slider's hover help, so the sidebar stays clean. Only sliders with
        # something to say get the ? icon.
        tip = " ".join(x for x in (effect(path, kind, step), HELP.get(path)) if x) or None
        _slider(profile, path, label, kind, step, tip)

    by_key = {x.key: x for x in now.stages} if now else {}
    with st.sidebar:
        st.markdown(SIDEBAR_CSS, unsafe_allow_html=True)
        for title, stages, controls in CONTROLS:
            controls = [c for c in controls if c[0] not in IN_MONEY]
            if not controls:
                continue
            hot = now is not None and now.bottleneck in stages
            with st.container(border=True, key=f"grp_{'hot' if hot else 'cool'}_{title.split()[0].lower()}"):
                step_no = f"{ORDER.index(stages[0]) + 1}. " if stages else ""
                head = f"{ICONS.get(title, '')} **{step_no}{title}**"
                if stages and stages[0] in by_key:
                    head += " · " + spare(by_key[stages[0]], now.ore_milled_t)
                if hot:
                    head += " &nbsp;:red-badge[BOTTLENECK]"
                st.markdown(head)
                main = [c for c in controls if c[0] not in SECONDARY]
                more = [c for c in controls if c[0] in SECONDARY]
                for path, label, kind, step in main:
                    slider(path, label, kind, step)
                if more:
                    with st.expander("More inputs", key=f"more_{title.split()[0].lower()}_{_rn()}"):
                        for path, label, kind, step in more:
                            slider(path, label, kind, step)
    return _current_overrides(profile)


def hours_chart(results):
    rows, running = [], 0.0
    for step in results.hours:
        if step.label in ("Scheduled", "Productive"):
            rows.append({"step": step.label, "start": 0, "end": step.hours, "kind": "total"})
            running = step.hours
        else:
            rows.append({"step": step.label, "start": running + step.hours, "end": running, "kind": "lost"})
            running += step.hours
    df = pd.DataFrame(rows)
    chart = alt.Chart(df).mark_bar().encode(
        x=alt.X("step:N", sort=None, title=None, axis=alt.Axis(labelAngle=-30)),
        y=alt.Y("start:Q", title="Hours per truck per day"),
        y2="end:Q",
        color=alt.Color("kind:N", scale=alt.Scale(domain=["total", "lost"], range=["#4C78A8", "#E45756"]),
                        legend=None),
        tooltip=["step", alt.Tooltip("end:Q", format=".1f")],
    )
    st.altair_chart(chart, width="stretch")


def levers_table(profile, r, best):
    labels = {x.key: x.label for x in r.stages}
    ranked = [lever for lever in rank_levers(profile) if abs(lever.margin_delta_per_year) > 1]
    rows = []
    for lever in ranked:
        unit = get_param(profile, lever.path).unit
        rows.append({
            "Lever": ("💡 " if best is not None and lever.path == best.path else "") + lever.label,
            "Change": f"{fmt(lever.old_value, unit)} → {fmt(lever.new_value, unit)}",
            "Gold per year": ("+" if lever.oz_delta_per_year > 0 else "-") + ounces(lever.oz_delta_per_year),
            "Cost per year": money(lever.cost_per_year) if lever.cost_per_year > 0 else "None",
            "Earns per year, after cost": ("+" if lever.net_per_year > 0 else "") + money(lever.net_per_year),
            "Bottleneck after": labels.get(lever.new_bottleneck, lever.new_bottleneck),
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    # Shift change or gold recovery can out-earn every red-stage lever, so say why they sit above the pick.
    above = best is not None and ranked[0].path != best.path
    st.caption(("💡 is the recommendation. It only picks from the red stage's sliders, so rows above it can pay "
                "more. " if above else "")
               + "Cost per year is what the change costs to run each year (equipment paid off over its life, crews "
               "and upkeep), not a one-time price. The costs are rough guesses, listed under The math › Money. "
               "Levers not listed don't touch the bottleneck, so they do nothing right now.")


CONF_DOT = {"high": "#2fb170", "medium": "#f5a524", "low": "#e5484d"}
MATH_CSS = """<style>
.fx { margin: 2px 0 14px; line-height: 2.1; font-size: 14px; }
.fx .t { font-size: 12px; font-weight: 600; color: #4a5866; display: block; line-height: 1.4; }
.chip { display: inline-block; border-radius: 6px; padding: 1px 8px; margin: 0 2px; font-size: 13px;
        line-height: 1.5; vertical-align: middle; }
.chip small { display: block; font-size: 10px; opacity: 0.8; line-height: 1.1; }
.chip.lever { background: #2f80ed; color: #fff; }
.chip.assume { background: #eef1f4; color: #1b2a3a; border: 1px solid #d3d9e0; }
.chip.derived { background: #fff; color: #1b2a3a; border: 1px dashed #9aa7b4; }
.chip i { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-left: 5px; }
.eq { font-weight: 700; color: #1b2a3a; }
</style>"""
MATH_GROUPS = [
    ("development", "Development", ["development"]),
    ("stoping", "Stoping and mucking", ["stoping", "loading"]),
    ("hauling", "Hauling", ["hauling"]),
    ("hoisting", "Hoisting", ["hoisting"]),
    ("milling", "Milling", ["milling"]),
    ("money", "Money and shift time", ["time", "ore", "costs", "market", "emissions", "lever_costs"]),
]


def _chip(t: Term) -> str:
    if t.path is None:
        return f'<span class="chip derived"><small>{t.label}</small>{t.text}</span>'
    if t.path in LEVER_PATHS:
        return f'<span class="chip lever"><small>{t.label}</small>{t.text}</span>'
    dot = f'<i style="background:{CONF_DOT[t.confidence]}"></i>'
    return f'<span class="chip assume"><small>{t.label}</small>{t.text}{dot}</span>'


def _assumptions(profile, sections: list[str]):
    rows = []
    if "lever_costs" in sections:
        for path, p in profile.lever_costs.items():
            rows.append({"Assumption": f"cost of lever: {path.split('.')[-1].replace('_', ' ')}",
                         "Value": fmt(p.value, p.unit), "Confidence": p.confidence, "Source": p.source,
                         "Note": p.note or ""})
    for section in sections:
        if section == "lever_costs":
            continue
        obj = getattr(profile.stages, section, None) or getattr(profile, section)
        for name in type(obj).model_fields:
            p = getattr(obj, name)
            path = f"{'stages.' if hasattr(profile.stages, section) else ''}{section}.{name}"
            if hasattr(p, "confidence") and path not in LEVER_PATHS:
                rows.append({"Assumption": name.replace("_", " "), "Value": fmt(p.value, p.unit),
                             "Confidence": p.confidence, "Source": p.source, "Note": p.note or ""})
    return pd.DataFrame(rows)


def math_section(base, profile, r):
    st.subheader("The math")
    st.markdown(MATH_CSS + '<span class="chip lever"><small>you set it</small>Lever</span> '
                '<span class="chip assume"><small>from the profile</small>Assumption<i style="background:#2fb170"></i></span> '
                '<span class="chip derived"><small>worked out</small>Result of another line</span> '
                '&nbsp; Dot = confidence: <span style="color:#2fb170">high</span>, '
                '<span style="color:#f5a524">medium</span>, <span style="color:#e5484d">low</span>.',
                unsafe_allow_html=True)
    st.caption("Each stage's limit is worked out below. The smallest one is the bottleneck, and the whole mine "
               "runs at that pace.")
    all_f = formulas(profile, r)
    for key, title, sections in MATH_GROUPS:
        hot = key == r.bottleneck
        with st.expander(f"🔴 {title} (bottleneck)" if hot else title, expanded=hot, key=f"math_{key}_{_rn()}"):
            stage = getattr(profile.stages, key, None)
            if stage is not None:
                st.caption(f"Owner: {stage.owner} · Measured on: {stage.owner_kpi} · "
                           f"Data: {', '.join(stage.data_systems)}")
            if key == "money":
                with st.columns([1, 2])[0]:
                    for path, label, kind, step in (c for _, _, cs in CONTROLS for c in cs if c[0] in IN_MONEY):
                        _slider(base, path, label, kind, step, HELP.get(path))
            html = "".join(
                f'<div class="fx"><span class="t">{f.title}</span>'
                + " ".join(_chip(x) if isinstance(x, Term) else x for x in f.parts)
                + f' <span class="eq">= {f.result}</span></div>'
                for f in all_f if f.stage == key)
            st.markdown(html, unsafe_allow_html=True)
            if key == "development":
                rate = profile.stages.development.rate_m_per_day.value
                if r.development_coverage <= 1.001:
                    st.caption(f"Crews are driving flat out at {rate:.0f} m/day. Development sets the pace.")
                else:
                    left = (f"{r.development_coverage - 1:.0%} to spare" if r.development_coverage <= 3
                            else "lots to spare")
                    st.caption(f"Today's production needs {r.development_required_m:.0f} m of tunnel a day. Crews "
                               f"can drive {rate:.0f}, so they have {left}.")
            if key == "hauling" and st.toggle("Where a truck's day goes", key="hours_hauling"):
                hours_chart(r)
            if key == "milling":
                st.caption(f"Head grade {r.head_grade:.2f} g/t vs {profile.ore.in_situ_grade.value:.2f} g/t in the "
                           "ground: the difference is waste rock mixed in.")
            if key == "money":
                st.caption(f"Diesel emissions: {r.co2e_t_per_day * 365:,.0f} t CO2e a year.")
            df = _assumptions(profile, sections)
            if len(df) and st.toggle("See all assumptions", key=f"assume_{key}"):
                st.dataframe(df, hide_index=True, width="stretch")


def main():
    st.set_page_config(page_title="MineSim", page_icon="⛏️", layout="wide")
    base = base_profile()
    overrides = sidebar(base)
    profile = apply_overrides(base, overrides)

    st.title("⛏️ MineSim")
    st.markdown("**Chase the bottleneck through an underground gold mine.** Ore goes through five stages to become "
                "gold. The slowest stage holds back the whole mine, and it shows up red. Move its sliders on the left "
                "to get more gold out, then chase the red to the next stage.")

    issues = validate(profile)
    for issue in issues:
        (st.error if issue.level == "error" else st.warning)(f"{issue.path}: {issue.message}")
    if any(i.level == "error" for i in issues):
        st.stop()

    r = run(profile)
    b = run(base)
    changed = bool(overrides)

    def delta(now, then, fn):
        diff = now - then
        return None if not changed or abs(diff) < 0.5 else ("+" if diff > 0 else "-") + fn(abs(diff))

    baseline_bar(base, overrides)
    k = st.columns(4)
    # Added trucks, loaders, crews and upgrades cost money the engine's fixed costs don't cover.
    extra = change_cost(base, overrides)
    margin = r.margin_per_year - extra
    cost_oz = r.cost_per_oz + extra / r.oz_per_year if r.oz_per_year else 0
    tip = {key: "\n\n".join(steps) for key, steps in explain(profile, r, extra).items()}
    k[0].metric("Gold per year", ounces(r.oz_per_year), border=True, help=tip["gold"],
                delta=delta(r.oz_per_year, b.oz_per_year, ounces))
    cost_ok = r.oz_recovered_per_day and b.oz_recovered_per_day
    k[1].metric("Cost per ounce", money(cost_oz) if r.oz_recovered_per_day else "No gold", border=True,
                help=tip["cost"],
                delta=delta(cost_oz, b.cost_per_oz, money) if cost_ok else None, delta_color="inverse")
    k[2].metric("Margin per year", money(margin), border=True, help=tip["margin"],
                delta=delta(margin, b.margin_per_year, money))
    moved = changed and r.bottleneck != b.bottleneck
    k[3].metric("Bottleneck", r.bottleneck.title(), border=True, help=tip["bottleneck"],
                delta=f"was {b.bottleneck.title()}" if moved else None, delta_color="off")

    if abs(extra) > 1:
        what = "the equipment, crews and upgrades you added" if extra > 0 else "what you took away (a saving)"
        st.caption(f"Cost and margin include about **{money(abs(extra))} a year** for {what}, using the rough "
                   "lever costs in The math › Money. Big changes would also need capital, ventilation, power and "
                   "permits that this model leaves out.")
    with st.container(border=True, key="advisor"):
        best = recommend(profile)
        if best is None:
            st.markdown("💡 **Recommendation:** Nothing on the list pays for itself right now.")
        elif lever_stage(best.path) == r.bottleneck:
            st.markdown(f"💡 **Recommendation:** {best.label}. {earns(best)}{next_red(r, best)}")
        else:
            # Two stages can be nearly tied, so fixing the red one alone barely helps. Say so, rather than
            # point at another stage with no reason given.
            red, behind = r.stages[0].label, r.stages[1].label
            st.markdown(f"💡 **Recommendation:** Nothing on {red} pays on its own right now, because "
                        f"{behind} is right behind it. Best elsewhere: {best.label}. {earns(best)}")
        with st.expander("See all options", key=f"all_options_{_rn()}"):
            levers_table(profile, r, best)
    st.iframe(scene_html(profile, r, reset=_rn()), height=660)

    math_section(base, profile, r)


main()
