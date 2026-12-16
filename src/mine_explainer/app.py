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
from mine_explainer.controls import CONTROLS, HELP, IN_MONEY, LEVER_PATHS, SECONDARY, from_widget, to_widget
from mine_explainer.engine import change_cost, rank_levers, recommend, run
from mine_explainer.formulas import Term, fmt, formulas
from mine_explainer.game import (
    GOAL_OZ,
    ICON,
    TRUCKS,
    best_fix,
    fix,
    fixes_for,
    goal_line,
    goal_share,
    intro,
    limit,
    limit_line,
    move_line,
    moves_to_win,
    other_fixes,
    outcome,
    win_line,
    won,
)
from mine_explainer.numbers import explain, money, ounces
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
/* Fix buttons read as a list, so their labels line up on the left. */
[class*="st-key-fix_"] button, [class*="st-key-fix_"] button div { justify-content: flex-start; text-align: left; }
[class*="st-key-deploy"] button { padding: 0.7rem 1rem; }
[class*="st-key-deploy"] button p { font-size: 1.05rem; font-weight: 700; }
/* On a phone the mine and the fixes have to share one screen, so the page starts higher. */
@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] { padding-top: 3.2rem; }
  h1 { font-size: 2rem !important; padding-top: 0 !important; }
}
</style>"""

LOWER_IS_BETTER = {"stages.stoping.dilution", "stages.stoping.cure_days", "stages.hauling.cycle_min",
                   "time.shift_change_hours", "time.blast_clearance_hours"}


def base_profile():
    # Not cached: a cached profile outlives code reloads and its classes stop matching.
    return load_profile(PROFILE_PATH)


def _current_overrides(profile) -> dict[str, float]:
    overrides = {}
    for path in LEVER_PATHS:
        if path in st.session_state:
            value = from_widget(path, st.session_state[path])
            if abs(value - get_param(profile, path).value) > 1e-9:
                overrides[path] = value
    return overrides


def _reset():
    _set_dials({})
    for key in [k for k in st.session_state if k == "hours_hauling" or str(k).startswith("assume_")]:
        st.session_state[key] = False
    # Folds, the mine view's clock and gold counter are keyed on this, so bumping it starts them fresh.
    st.session_state["reset_n"] = st.session_state.get("reset_n", 0) + 1


def _rn() -> int:
    return st.session_state.get("reset_n", 0)


def _start_over():
    _reset()
    st.session_state["moves"] = []


def _set_dials(overrides: dict[str, float]):
    # From a button callback only, so the sliders pick the values up when they draw. A dial going back to
    # the baseline is set to it, not deleted: deleting resets the engine but leaves the slider on screen at
    # its old value, and the next click sends that old value back.
    base = base_profile()
    for path in LEVER_PATHS:
        st.session_state[path] = to_widget(path, overrides.get(path, get_param(base, path).value))


def _move(label: str, path: str, new: float):
    """A fix button: move one dial a step and remember it, for the status line and Undo."""
    base = base_profile()
    before = _current_overrides(base)
    st.session_state[path] = to_widget(path, new)
    st.session_state["move_n"] = st.session_state.get("move_n", 0) + 1
    st.session_state.setdefault("moves", []).append({"label": label, "path": path, "before": before,
                                                      "after": _current_overrides(base),
                                                      "n": st.session_state["move_n"]})


HAUL, HARD_HAUL_MIN = "stages.hauling.cycle_min", 30.0


def _play_hard():
    # The same fresh mine with a longer haul, which takes about twice the trucks to feed.
    _start_over()
    st.session_state[HAUL] = to_widget(HAUL, HARD_HAUL_MIN)


def _undo():
    _set_dials(st.session_state["moves"].pop()["before"])


LABELS = {path: label for _, _, controls in CONTROLS for path, label, *_ in controls}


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
    st.sidebar.caption("Every dial in the mine. The fix buttons move these one step at a time.")
    if overrides:
        st.sidebar.button("↺ Start over", on_click=_start_over, key="reset_side")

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


MATH_CSS = """<style>
.fx { margin: 2px 0 14px; line-height: 2.1; font-size: 14px; }
.fx .t { font-size: 12px; font-weight: 600; color: #4a5866; display: block; line-height: 1.4; }
.chip { display: inline-block; border-radius: 6px; padding: 1px 8px; margin: 0 2px; font-size: 13px;
        line-height: 1.5; vertical-align: middle; }
.chip small { display: block; font-size: 10px; opacity: 0.8; line-height: 1.1; }
.chip.lever { background: #2f80ed; color: #fff; }
.chip.assume { background: #eef1f4; color: #1b2a3a; border: 1px solid #d3d9e0; }
.chip.derived { background: #fff; color: #1b2a3a; border: 1px dashed #9aa7b4; }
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
    return f'<span class="chip assume"><small>{t.label}</small>{t.text}</span>'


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
                '<span class="chip assume"><small>from the profile</small>Assumption</span> '
                '<span class="chip derived"><small>worked out</small>Result of another line</span>',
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


def fix_buttons(base, overrides: dict[str, float], levers):
    for lever in levers:
        f = fix(base, overrides, lever)
        label, key = f"{ICON[lever.path]} {lever.label}", f"fix_{lever.path}"
        if f is None:
            st.button(label, key=key, disabled=True, width="stretch", help="Already as far as this mine allows.")
            continue
        unit = get_param(base, lever.path).unit
        if lever.path == "stages.milling.recovery":
            # "More gold" means nothing without where it is now and where it goes.
            label += f" ({f.old:.0%} → {f.new:.0%})"
        st.button(f"{label} · {money(f.cost_per_year)} a year", key=key, width="stretch",
                  help=f"{LABELS[lever.path]}: {fmt(f.old, unit)} → {fmt(f.new, unit)}.",
                  on_click=_move, args=(lever.label, lever.path, f.new))


def hint(base, overrides, r):
    best = best_fix(base, overrides, r)
    if best is None:
        st.markdown("Both fixes here are maxed out. Try another stage.")
        return
    out = outcome(base, overrides, {**overrides, best.lever.path: best.new})
    st.markdown(move_line(best.lever.label, out))
    st.button("Do it", type="primary", key="do_hint", on_click=_move, args=(best.lever.label, best.lever.path, best.new))


# The sidebar starts closed, so the link opens it by pressing Streamlit's own button for that.
SLIDERS_LINK = """<style>
.sliders-tip { margin: 2px 0 0; font-size: 13px; line-height: 1.5; color: #6b7785; }
.sliders-tip button { border: 0; padding: 0; background: none; font: inherit; font-weight: 600; color: #2f80ed; cursor: pointer; }
.sliders-tip button:hover { text-decoration: underline; }
</style>
<p class="sliders-tip">%s <button type="button" class="open-sliders">%s &rarr;</button></p>
<script>
if (!window.minesimSliders) {
  window.minesimSliders = true;
  document.addEventListener("click", e => {
    if (!e.target.closest(".open-sliders")) return;
    const b = document.querySelector('[data-testid="stExpandSidebarButton"]');
    if (b) (b.querySelector("button") || b).click();
  });
}
</script>"""


def sliders_tip(r):
    words = (("Now see how big you can get it.", "Open the sliders") if won(r) else
             ("Follow the buttons to win, hit Hint if you're stuck, or run it yourself with", "the sliders"))
    st.html(SLIDERS_LINK % words, unsafe_allow_javascript=True)


def game_panel(base, profile, r, overrides: dict[str, float], last: dict | None):
    """The game: how close the gold goal is, what the last move did, what holds the mine back, and the fixes."""
    moves = st.session_state.get("moves", [])
    with st.container(border=True, key="advisor"):
        st.progress(goal_share(r), text=f"{goal_line(r)}")
        if get_param(profile, TRUCKS).value == 0:
            haul, usual = get_param(profile, HAUL).value, get_param(base, HAUL).value
            if haul >= HARD_HAUL_MIN > usual:
                st.markdown(f"🔥 **Hard mode.** Same mine, but a truck's round trip takes {haul:g} minutes "
                            f"instead of {usual:g}, so you'll need a lot more trucks.")
            st.markdown(intro())
            st.button("🚚 Deploy your first truck", type="primary", width="stretch", key="deploy",
                      on_click=_move, args=("Deploy your first truck", TRUCKS, 1))
            sliders_tip(r)
            return
        lines, before = [], None
        if last:
            prev = apply_overrides(base, last["before"])
            first = last["path"] == TRUCKS and get_param(prev, TRUCKS).value == 0
            before = None if first else run(prev)
            lines.append(move_line(last["label"], outcome(base, last["before"], last["after"]), first))
        if won(r):
            lines.append(win_line(moves_to_win(base, moves)))
            st.markdown("\n\n".join(lines))
            lines = []
            if get_param(profile, HAUL).value < HARD_HAUL_MIN:
                st.button("🔥 Too easy? Play again with a longer truck route", key="play_hard", width="stretch", on_click=_play_hard)
        lines.append(limit_line(r, before))
        st.markdown("\n\n".join(lines))
        fix_buttons(base, overrides, fixes_for(limit(r)))
        with st.expander("Fix another stage", key=f"other_stages_{_rn()}"):
            fix_buttons(base, overrides, other_fixes(r))
        with st.container(horizontal=True, key="game_row"):
            st.button("↶ Undo", key="undo", on_click=_undo, disabled=last is None)
            with st.popover("💡 Hint", key="hint"):
                hint(base, overrides, r)
            st.button("↺ Start over", key="start_over", on_click=_start_over)
        sliders_tip(r)


def hud(base, profile, r, last: dict | None, extra: float):
    """The two numbers, each with its working in the ? help. After a move, they show what it changed."""
    b = run(apply_overrides(base, last["before"])) if last else None
    b_extra = change_cost(base, last["before"]) if last else 0.0

    def delta(now, then, fn):
        if then is None or fn(abs(now - then)) == fn(0):
            return None
        return ("+" if now > then else "-") + fn(abs(now - then))

    k = st.columns(2)
    cost_oz = r.cost_per_oz + extra / r.oz_per_year if r.oz_per_year else 0
    b_cost_oz = b.cost_per_oz + b_extra / b.oz_per_year if b and b.oz_per_year else None
    tip = {key: "\n\n".join(steps) for key, steps in explain(profile, r, extra).items()}
    moved = b is not None and r.bottleneck != b.bottleneck
    k[0].metric("Bottleneck", r.bottleneck.title(), border=True, help=tip["bottleneck"],
                delta=f"was {b.bottleneck.title()}" if moved else None, delta_color="off")
    k[1].metric("Cost per ounce", money(cost_oz) if r.oz_recovered_per_day else "No gold", border=True,
                help=tip["cost"], delta=delta(cost_oz, b_cost_oz, money) if r.oz_per_year else None,
                delta_color="inverse")


def main():
    st.set_page_config(page_title="MineSim", page_icon="⛏️", layout="wide", initial_sidebar_state="collapsed")
    base = base_profile()
    overrides = sidebar(base)
    profile = apply_overrides(base, overrides)

    st.title("⛏️ MineSim")
    st.markdown("**Run an underground gold mine.** Find the stage holding it back, fix it, "
                f"and get to {GOAL_OZ} oz of gold a day.")

    issues = validate(profile)
    for issue in issues:
        (st.error if issue.level == "error" else st.warning)(f"{issue.path}: {issue.message}")
    if any(i.level == "error" for i in issues):
        st.stop()

    r = run(profile)
    # Added trucks, loaders, crews and upgrades cost money the engine's fixed costs don't cover.
    extra = change_cost(base, overrides)
    moves = st.session_state.get("moves", [])
    # The last move only explains the mine if nothing changed since, like a slider in the sidebar.
    last = moves[-1] if moves and moves[-1]["after"] == overrides else None

    # On a phone the columns stack, so the mine comes first and the fixes sit under it.
    scene, panel = st.columns([7, 3])
    with panel:
        game_panel(base, profile, r, overrides, last)
    with scene:
        event = None
        if last:
            event = {"n": last["n"], "path": last["path"],
                     "steps": get_param(profile, last["path"]).value
                     - get_param(apply_overrides(base, last["before"]), last["path"]).value}
        st.iframe(scene_html(profile, r, reset=_rn(), event=event), height="content")

    hud(base, profile, r, last, extra)
    with st.expander("📋 Every fix, ranked by what it earns", key=f"all_options_{_rn()}"):
        levers_table(profile, r, recommend(profile))
    math_section(base, profile, r)


main()
