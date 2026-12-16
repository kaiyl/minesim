import json
import math
from string import Template

from mine_explainer.context import MineProfile
from mine_explainer.controls import LEVER_PATHS
from mine_explainer.engine import Results
from mine_explainer.formulas import formulas
from mine_explainer.stope_view import stope_view
from mine_explainer.svgkit import bubble as _bubble
from mine_explainer.svgkit import times as _times
from mine_explainer.svgkit import window as _window

ORDER = ["development", "stoping", "hauling", "hoisting", "milling"]

EXPLAIN = {
    "development": "Crews blast new tunnels to reach future stopes. No tunnel, no new ore.",
    "stoping": "Each stope is drilled, blasted, mucked out and backfilled. Here you see its ore leave for the trucks.",
    "hauling": "Trucks carry ore up the ramp. A part-full truck is lost capacity that never shows as downtime.",
    "hoisting": "The hoist lifts ore and waste up the shaft.",
    "milling": "The mill grinds the ore and recovers the gold.",
}

# Where each stage's pill and bottleneck pulse sit, in scene coordinates (1200 x 640).
ANCHORS = {
    "development": (520, 588),
    "stoping": (700, 440),
    "hauling": (120, 365),
    "hoisting": (775, 205),
    "milling": (1055, 35),
}

BAND_X, BAND_W = 450, 170


def _band_left(y: float) -> float:
    # The ore body dips, so its left edge shifts right as it goes deeper.
    return BAND_X + 0.4 * (y - 200)


def _stope(y1: float, y2: float, half: int) -> str:
    w = BAND_W / 2
    a, b = _band_left(y1) + half * w, _band_left(y2) + half * w
    pts = [(a + 3, y1), (a + w - 3, y1), (b + w - 3, y2), (b + 3, y2)]
    return " ".join(f"{x:.0f},{y:.0f}" for x, y in pts)


WAITING_ON = {"development": "new tunnels", "hauling": "trucks", "hoisting": "the hoist", "milling": "the mill"}


STOPE_TOP, STOPE_BOTTOM, MAX_STOPES_DRAWN = 330, 580, 18


def _new_ring(what: str, x: float, y: float, r: float) -> str:
    # Hidden until the scene's script flashes it, right after the player buys one of these.
    return (f'<circle class="newring" data-new="{what}" cx="{x:.0f}" cy="{y:.0f}" r="{r:.0f}" fill="none" '
            f'stroke="#27ae60" stroke-width="3" opacity="0" pointer-events="none"/>')


def _stope_blocks(active: int, busy: float, loaders: int) -> str:
    """One block per stope the plan allows, the working ones lit, with the loaders spread through them."""
    drawn = min(active, MAX_STOPES_DRAWN)
    rows = 3
    cols = max(2, -(-drawn // rows))
    w, h = BAND_W / cols, (STOPE_BOTTOM - STOPE_TOP) / rows
    working = min(drawn, round(busy))
    out, cells = [], []
    for i in range(cols * rows):
        col, row = divmod(i, rows)
        # Fills from the bottom up, one column at a time, so a new stope lands next to the last one.
        row = rows - 1 - row
        y1, y2 = STOPE_TOP + row * h + 5, STOPE_TOP + (row + 1) * h - 5
        a, b = _band_left(y1) + col * w, _band_left(y2) + col * w
        pts = " ".join(f"{x:.0f},{y:.0f}" for x, y in [(a + 2, y1), (a + w - 2, y1), (b + w - 2, y2), (b + 2, y2)])
        if i >= drawn:
            out.append(f'<polygon points="{pts}" fill="none" stroke="#c9b98a" stroke-dasharray="2 4" opacity="0.45"/>')
            continue
        cx, cy = (a + b + w) / 2, (y1 + y2) / 2
        cells.append((cx, y2))
        if i < working:
            out.append(f'<polygon class="stope-on" points="{pts}" fill="#f3d97e" stroke="#b8963d">'
                       f'<animate attributeName="fill" values="#f3d97e;#fbedb4;#f3d97e" dur="2.4s" '
                       f'begin="{i * 0.3:.1f}s" repeatCount="indefinite"/></polygon>')
        else:
            out.append(f'<polygon points="{pts}" fill="#efe3bd" stroke="#c9b98a" stroke-dasharray="4 3"/>')
        if i == drawn - 1:
            out.append(_new_ring("active_stopes", cx, cy, min(w, h) / 2))
    size = min(0.75, w / 62)
    for k in range(loaders if cells else 0):
        layer, i = divmod(k, len(cells))
        if layer > 2:
            break
        cx, floor = cells[i]
        x, y = cx, floor - 10 - 21 * layer
        out.append(f'<g class="stope-loader" transform="translate({x - 5 * size:.0f},{y:.0f}) scale({size:.2f})"><g>'
                   f'<animateTransform attributeName="transform" type="translate" values="-4,0;4,0;-4,0" '
                   f'dur="{2.6 + 0.3 * (k % 4):.1f}s" repeatCount="indefinite"/>{_loader_shape()}</g></g>')
        if k == loaders - 1:
            out.append(_new_ring("loader_count", x, y - 4, 20))
    return "\n".join(out)


def _stoping_area(active: int, busy: float, bottleneck: str = "", loaders_short: bool = False,
                  loaders: int = 0) -> str:
    out = [_stope_blocks(active, busy, loaders)]
    label, w = f"{busy:.0f} of {active} stopes working", 170
    waiting = active - round(busy)
    if bottleneck in WAITING_ON and waiting > 0:
        # Says "stopes" out loud. Without it, "5 working" reads as a count of loaders or trucks.
        noun = "stope" if round(busy) == 1 else "stopes"
        label = f"{busy:.0f} {noun} working, {waiting} waiting on {WAITING_ON[bottleneck]}"
        w = round(6.2 * len(label)) + 24
    elif bottleneck == "stoping" and loaders_short:
        # Too few loaders keep every stope open longer, since its broken ore sits until a loader gets to it.
        label, w = f"{active} stopes open, ore waiting on loaders", 245
    out.append(f"""
    <g data-goto="stopeView" style="cursor:pointer">
      <rect x="{695 - w / 2:.0f}" y="341" width="{w}" height="44" rx="8" fill="#fff" stroke="#c9b98a" filter="url(#shadow)"/>
      <text x="695" y="359" class="lbl" style="font-size:12px;font-weight:700;fill:#1b2a3a">{label}</text>
      <text x="695" y="376" class="lbl" style="font-size:11px;font-weight:600;fill:#2f80ed">Look inside the stopes &#8250;</text>
    </g>""")
    return "\n".join(out)


LOADED_SHARE = 0.62  # Loaded trucks climbing the ramp take longer than empty ones coming down.


def haul_seconds(cycle_min: float) -> float:
    return max(8.0, cycle_min * 0.35)


# Loading points drawn in the scene, bottom level first. Each truck goes to one of them in turn.
LEVELS = (500, 410)


def _haul_path(y: int) -> list[tuple[int, int]]:
    # From the loading point out to the ramp, up to the haul level and across to the shaft.
    ramp = [(230, 500), (340, 455), (230, 410), (340, 365), (230, 320)]
    start = next(i for i, (_, ry) in enumerate(ramp) if ry == y)
    return [(TRUCK_X, y)] + ramp[start:] + [(845, 320)]


def _no_truck() -> str:
    # The mine before the first truck: a dashed outline pulses where it will park at the loader.
    return f"""
    <g transform="translate({TRUCK_X},500) scale(-1,1)" opacity="0.8">
      <animate attributeName="opacity" values="0.8;0.25;0.8" dur="1.6s" repeatCount="indefinite"/>
      <rect x="-15" y="-6" width="30" height="9" rx="2" fill="none" stroke="#2f80ed" stroke-width="1.5" stroke-dasharray="3 2"/>
      <rect x="9" y="-12" width="7" height="7" rx="1" fill="none" stroke="#2f80ed" stroke-width="1.5" stroke-dasharray="3 2"/>
      <circle cx="-9" cy="4" r="3" fill="none" stroke="#2f80ed"/><circle cx="9" cy="4" r="3" fill="none" stroke="#2f80ed"/>
    </g>
    <text x="{TRUCK_X}" y="522" class="lbl" style="font-weight:600;fill:#2f80ed">no truck yet</text>"""


def _trucks(plan: list[tuple[int, float, float]], dur: float, payload_fill: float, trucks: int = 1) -> str:
    """plan: for each truck, its loading level, when its loop starts, and the share of the loop it
    spends parked at the loader (drawn there by _loading_point, so the truck hides meanwhile)."""
    out = []
    for j, y in enumerate(LEVELS):
        fwd = _haul_path(y)
        path = "M" + " L".join(f"{x},{py}" for x, py in fwd + fwd[-2::-1])
        out.append(f'<path d="{path}" fill="none" stroke="none" id="haulpath{j}"/>')
    if not trucks:
        return "".join(out) + _no_truck()
    if not plan:
        return "".join(out) + '<text x="120" y="392" class="lbl">every truck is waiting</text>'
    bed_h = 6 * min(payload_fill, 1.1)
    for i, (j, begin, dwell) in enumerate(plan):
        ring = _new_ring("truck_count", 0, -4, 26) if i == len(plan) - 1 else ""
        k = dwell + LOADED_SHARE * (1 - dwell)
        out.append(f"""
        <g class="truck">{_window(dwell, 1, dur, begin)}
          <g opacity="1">{_window(dwell, k, dur, begin)}
            <rect x="-14" y="-12" width="21" height="6" fill="none" stroke="#7d8a97" stroke-dasharray="2 1.5"/>
            <rect x="-14" y="{-6 - bed_h:.1f}" width="21" height="{bed_h:.1f}" fill="#c9a94f"/>
            <circle cx="-18" cy="-3" r="1.5" fill="#9aa5b1">
              <animate attributeName="r" values="1.5;5" dur="0.8s" repeatCount="indefinite"/>
              <animate attributeName="opacity" values="0.6;0" dur="0.8s" repeatCount="indefinite"/>
            </circle>
          </g>
          <rect x="-15" y="-6" width="30" height="9" rx="2" fill="#2f80ed"/>
          <rect x="9" y="-12" width="7" height="7" rx="1" fill="#1f5fbf"/>
          <circle cx="-9" cy="4" r="3" fill="#33414f"/><circle cx="9" cy="4" r="3" fill="#33414f"/>{ring}
          <animateMotion dur="{dur:.2f}s" begin="{begin:.2f}s" repeatCount="indefinite"
                         keyPoints="0;0;0.5;1" keyTimes="0;{dwell:.4f};{k:.4f};1" calcMode="linear">
            <mpath href="#haulpath{j}"/>
          </animateMotion>
        </g>
        <circle cx="862" cy="318" r="3.5" fill="#b8963d" opacity="0">
          <animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;{k - 0.01:.3f};{k:.3f};{k + 0.06:.3f};1"
                   dur="{dur:.2f}s" begin="{begin:.2f}s" repeatCount="indefinite"/>
          <animate attributeName="cy" values="318;318;318;360;360" keyTimes="0;{k - 0.01:.3f};{k:.3f};{k + 0.06:.3f};1"
                   dur="{dur:.2f}s" begin="{begin:.2f}s" repeatCount="indefinite"/>
        </circle>""")
    return "\n".join(out)


def _loader_shape(ore_anim: str = "", ore_fill: str = "#c9a94f") -> str:
    return f"""
      <rect x="-13" y="-8" width="26" height="9" rx="2" fill="#f2b705"/>
      <rect x="-13" y="-13" width="8" height="5" rx="1" fill="#b98900"/>
      <path d="M13,-9 l8,0 l-2,8 l-6,0 z" fill="#b98900"/>
      <rect x="14" y="-12" width="7" height="4" fill="{ore_fill}" opacity="0">{ore_anim}</rect>
      <circle cx="-8" cy="3" r="3" fill="#33414f"/><circle cx="8" cy="3" r="3" fill="#33414f"/>"""


def dev_blast_start(profile: MineProfile) -> float:
    """Where the central blast starts in a shift's working time (shift change and meals left out)."""
    t = profile.time
    working = 12 - t.shift_change_hours.value / 2 - t.meal_break_hours.value / 2
    return (working - t.blast_clearance_hours.value / 2) / working


DEV_SECONDS = 10.0  # the development loop's length; the page clock sets where in it we are


def _development(bs: float) -> str:
    # One round per heading per shift, as at most mines: muck out last round's rock, bolt the new roof,
    # drill the face, charge it, then fire it in the central blast at the end of the shift.
    d = DEV_SECONDS
    osc_t = [round(0.46 + i * 0.03, 3) for i in range(11)] + [1]
    boom = ";".join(["0,0" if i % 2 == 0 else "4,0" for i in range(11)] + ["0,0"])
    spark = ";".join(["1" if i % 2 == 1 else "0" for i in range(11)] + ["0"])
    phases = [("1. Muck out last shift's rock", 0, 0.27), ("2. Bolt the new roof", 0.27, 0.45),
              ("3. Drill the face", 0.45, 0.79), ("4. Charge the holes, wait for the blast", 0.79, bs),
              ("5. Central blast. Fans clear the smoke", bs, 1)]
    captions = "\n".join(
        f'<text x="360" y="630" class="phase" opacity="0">{t}{_window(a, b, d)}</text>' for t, a, b in phases)
    bolts = "\n".join(
        f'<circle cx="{x}" cy="583" r="2.2" fill="#5b6876" opacity="0">{_window(t, 1, d)}</circle>'
        for x, t in [(340, 0.32), (354, 0.37), (368, 0.42)])
    charges = "\n".join(
        f'<circle cx="408" cy="{y}" r="1.8" fill="#e5484d" opacity="0">{_window(0.81, bs, d)}</circle>'
        for y in (584, 590, 596))
    smoke = bs + 0.02
    return f"""
  <g id="g-development" class="stage">
    <path d="M230,500 L340,545 L300,590" stroke="#cfd6de" stroke-width="12" fill="none" stroke-dasharray="10 6"/>
    <rect x="296" y="583" width="114" height="14" fill="#cfd6de"/>
    <line x1="410" y1="579" x2="410" y2="601" stroke="#a9b3be" stroke-width="2"/>
    <polygon points="393,597 410,597 410,584 401,589" fill="#9aa5b1" opacity="0">{_window(0, 0.25, d)}</polygon>
    {bolts}
    {charges}
    <g transform="translate(388,590)"><g>
      <animateTransform attributeName="transform" type="translate" values="-85,0;-85,0;-40,0;-40,0;0,0;0,0;-85,0;-85,0"
                        keyTimes="0;0.27;0.29;0.44;0.45;0.79;0.81;1" dur="{d}s" repeatCount="indefinite"/>
      <rect x="-16" y="-7" width="22" height="10" rx="2" fill="#f07c1b"/>
      <rect x="-16" y="-13" width="8" height="6" rx="1" fill="#b55a0c"/>
      <circle cx="-11" cy="4" r="2.5" fill="#33414f"/><circle cx="1" cy="4" r="2.5" fill="#33414f"/>
      <g>
        <animateTransform attributeName="transform" type="translate" values="0,0;{boom}" keyTimes="0;{_times(osc_t)}"
                          calcMode="discrete" dur="{d}s" repeatCount="indefinite"/>
        <line x1="6" y1="-3" x2="16" y2="-3" stroke="#33414f" stroke-width="3"/>
        <circle cx="19" cy="-3" r="2.5" fill="#f5a524" opacity="0">
          <animate attributeName="opacity" values="0;{spark}" keyTimes="0;{_times(osc_t)}" calcMode="discrete"
                   dur="{d}s" repeatCount="indefinite"/>
        </circle>
      </g>
    </g></g>
    <circle cx="410" cy="590" r="4" fill="#ffd166" opacity="0">
      <animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;{bs:.4f};{bs + 0.005:.4f};{smoke:.4f};1" dur="{d}s" repeatCount="indefinite"/>
      <animate attributeName="r" values="4;4;30;30;4" keyTimes="0;{bs:.4f};{bs + 0.01:.4f};{smoke:.4f};1" dur="{d}s" repeatCount="indefinite"/>
    </circle>
    <circle cx="400" cy="588" r="20" fill="#8e99a5" opacity="0">
      <animate attributeName="opacity" values="0;0;0.6;0" keyTimes="0;{bs:.4f};{smoke:.4f};1" dur="{d}s" repeatCount="indefinite"/>
      <animate attributeName="cx" values="400;400;290" keyTimes="0;{bs:.4f};1" dur="{d}s" repeatCount="indefinite"/>
    </circle>
    <g opacity="0">{_window(0, 0.25, d)}
      <g>
        <animateTransform attributeName="transform" type="translate"
                          values="340,590;385,590;340,590;385,590;340,590;385,590;340,590;340,590"
                          keyTimes="0;0.04;0.08;0.12;0.16;0.20;0.24;1" dur="{d}s" repeatCount="indefinite"/>
        <g transform="scale(0.75)">{_loader_shape(_window(0.0, 0.25, d), "#9aa5b1")}</g>
      </g>
    </g>
    {_bubble(392, 572, "check", "Mucked and bolted, +4 m", 0.43, 0.5, d)}
    {captions}
  </g>"""


def _stope_blasts(bs: float) -> str:
    # The stopes charged this shift fire in the same central blast as the tunnel faces.
    d, smoke = DEV_SECONDS, bs + 0.02
    out = []
    for cx, cy in ((548, 455), (640, 545)):
        out.append(f"""
    <circle cx="{cx}" cy="{cy}" r="4" fill="#ffd166" opacity="0">
      <animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;{bs:.4f};{bs + 0.005:.4f};{smoke:.4f};1" dur="{d}s" repeatCount="indefinite"/>
      <animate attributeName="r" values="4;4;34;34;4" keyTimes="0;{bs:.4f};{bs + 0.01:.4f};{smoke:.4f};1" dur="{d}s" repeatCount="indefinite"/>
    </circle>
    <circle cx="{cx}" cy="{cy}" r="24" fill="#8e99a5" opacity="0">
      <animate attributeName="opacity" values="0;0;0.55;0" keyTimes="0;{bs:.4f};{smoke:.4f};1" dur="{d}s" repeatCount="indefinite"/>
      <animate attributeName="cy" values="{cy};{cy};{cy - 60}" keyTimes="0;{bs:.4f};1" dur="{d}s" repeatCount="indefinite"/>
    </circle>""")
    return "".join(out)


def _truck_parked(x: float, extra: str = "", y: float = 500) -> str:
    return f"""
    <g transform="translate({x},{y}) scale(-1,1)">{extra}
      <rect x="-15" y="-6" width="30" height="9" rx="2" fill="#2f80ed"/>
      <rect x="9" y="-12" width="7" height="7" rx="1" fill="#1f5fbf"/>
      <circle cx="-9" cy="4" r="3" fill="#33414f"/><circle cx="9" cy="4" r="3" fill="#33414f"/>
    </g>"""


def _workshop(down: int, trucks_total: int, uptime: float) -> str:
    # Trucks out of service sit here, in proportion to the availability assumption.
    if down <= 0:
        return ""
    trucks = "".join(
        f'<g transform="translate({62 + 36 * i},470) scale(0.85)">'
        f'<rect x="-15" y="-6" width="30" height="9" rx="2" fill="#9aa7b4"/>'
        f'<rect x="9" y="-12" width="7" height="7" rx="1" fill="#7d8a97"/>'
        f'<circle cx="-9" cy="4" r="3" fill="#33414f"/><circle cx="9" cy="4" r="3" fill="#33414f"/></g>'
        for i in range(min(down, 4)))
    return f"""
  <g class="stage" data-stage="hauling" data-show="hauling" style="cursor:pointer">
    <polygon points="30,440 132,424 234,440" fill="#c3cbd4"/>
    <rect x="34" y="440" width="196" height="58" fill="#e4e9ee" stroke="#9aa7b4"/>
    <text x="132" y="452" class="lbl" style="font-weight:600">&#128295; Workshop: {down} of {trucks_total} trucks in repair</text>
    <text x="132" y="491" class="lbl">In for repair or service · {uptime:.0%} uptime</text>
    {trucks}
  </g>"""


def _bed(n: int, payload_fill: float, dumps: list[float], T: float, begin: float = 0) -> str:
    full = 6 * min(payload_fill, 1.1)
    heights = ";".join(["0"] + [f"{full * (k + 1) / n:.2f}" for k in range(n)])
    ys = ";".join(["-6"] + [f"{-6 - full * (k + 1) / n:.2f}" for k in range(n)])
    timing = f'keyTimes="0;{_times(dumps)}" calcMode="discrete" dur="{T:.2f}s" begin="{begin:.2f}s" repeatCount="indefinite"'
    return f"""
      <g>
        <rect x="-14" y="-12" width="21" height="6" fill="none" stroke="#7d8a97" stroke-dasharray="2 1.5"/>
        <rect x="-14" y="-6" width="21" height="0" fill="#c9a94f">
          <animate attributeName="height" values="{heights}" {timing}/>
          <animate attributeName="y" values="{ys}" {timing}/>
        </rect>
      </g>"""


def _leave_bubble(payload_fill: float, y: float, start: float, end: float, T: float, begin: float) -> str:
    if payload_fill < 0.95:
        return _bubble(TRUCK_X - 2, y - 12, "warn", f"Leaving {payload_fill:.0%} full", start, end, T, begin)
    return _bubble(TRUCK_X - 2, y - 12, "check", f"Full load, {payload_fill:.0%}", start, end, T, begin)


LOAD_PASS_MIN = 1.5  # Judgment: one bucket from the remuck bay into a truck parked beside it.
MIN_PASS_S = 0.8  # Real loading is quick next to a 60 min round trip, so stretch it enough to watch.
TRUCK_X, DUMP_X, BAY_X, POINT_X = 470, 500, 546, 585


def load_plan(period: float, pass_s: float, trip_s: float, n: int) -> tuple[int, float]:
    """How many of a truck's n buckets come from the remuck bay, and how long loading takes.
    Every bucket trams once from the drawpoint. Stocking the bay costs the loader an extra short pass
    per bucket but lets the truck load fast, so the loader stocks as much as the gap between trucks allows."""
    if n * trip_s > period + 1e-9:
        return 0, n * trip_s
    k = min(n, int((period - n * trip_s) / pass_s + 1e-6))
    return k, k * pass_s + (n - k) * trip_s


def _loading_point(y: int, T: float, begin: float, pass_s: float, trip_s: float, n: int,
                   payload_fill: float, detail: bool) -> str:
    # One loader and its truck spot. The truck takes what the bay holds, the rest comes straight from
    # the drawpoint on longer trips. Between trucks the loader refills the bay, then waits.
    n = max(1, n)
    k, load_s = load_plan(T, pass_s, trip_s, n)
    load = load_s / T
    home = BAY_X if k else POINT_X
    xs, kt, flip, flip_t, ore, dumps = [], [], [], [], [], []
    bay_t, bay = [0.0], [k]
    point_t, point = [0.0], [n]
    t = 0.0
    for i in range(n):
        from_bay = i < k
        w = (pass_s if from_bay else trip_s) / T
        start = BAY_X if from_bay else POINT_X
        at = lambda f, a=t, w=w: a + f * w
        xs.extend([f"{start},{y}", f"{start},{y}", f"{DUMP_X},{y}", f"{DUMP_X},{y}", f"{start},{y}"])
        kt.extend([at(0), at(0.15), at(0.45), at(0.55), at(0.85)])
        flip.extend(["1,1", "-1,1", "1,1"])
        flip_t.extend([at(0), at(0.15), at(0.55)])
        ore.append((at(0.12), at(0.5)))
        dumps.append(at(0.5))
        if from_bay:
            bay_t.append(at(0.12))
            bay.append(k - i - 1)
        else:
            point_t.append(at(0.12))
            point.append(point[-1] - 1)
        t += w
    for j in range(k):
        w = trip_s / T
        at = lambda f, a=t, w=w: a + f * w
        xs.extend([f"{BAY_X},{y}", f"{POINT_X},{y}", f"{POINT_X},{y}", f"{BAY_X},{y}", f"{BAY_X},{y}"])
        kt.extend([at(0), at(0.3), at(0.45), at(0.75), at(1)])
        flip.extend(["1,1", "-1,1", "1,1"])
        flip_t.extend([at(0), at(0.45), at(0.9)])
        ore.append((at(0.42), at(0.8)))
        point_t.append(at(0.42))
        point.append(point[-1] - 1)
        bay_t.append(at(0.8))
        bay.append(j + 1)
        t += w
    xs.append(f"{home},{y}")
    kt.append(1)
    stock_end = t
    B = f'begin="{begin:.2f}s"'

    def steps(attr, values, kts):
        return (f'<animate attributeName="{attr}" values="{";".join(values)}" keyTimes="{_times(kts)}" '
                f'calcMode="discrete" dur="{T:.2f}s" {B} repeatCount="indefinite"/>')

    bay_ry = [f"{(2 + 5 * p / n) if p else 0:.2f}" for p in bay]
    point_ry = [f"{2.5 + 4.5 * p / n:.2f}" for p in point]
    parts = [
        f'<rect x="{BAY_X - 16}" y="{y + 4}" width="32" height="20" rx="3" fill="#cfd6de"/>',
        f'<ellipse cx="{BAY_X}" cy="{y + 18}" rx="13" ry="0" fill="#b8963d">{steps("ry", bay_ry, bay_t)}</ellipse>',
        f'<ellipse cx="614" cy="{y}" rx="14" ry="7" fill="#b8963d">{steps("ry", point_ry, point_t)}</ellipse>',
        f'<g>{_window(0, load, T, begin)}{_truck_parked(TRUCK_X, _bed(n, payload_fill, dumps, T, begin), y)}</g>',
    ]
    if detail:
        parts.append(f'<text x="{BAY_X}" y="{y + 34}" class="lbl" style="font-size:9px">remuck bay</text>')
        parts.append(_leave_bubble(payload_fill, y, dumps[max(n - 2, 0)], load, T, begin))
        if k:
            parts.append(_bubble(BAY_X, y - 12, "clock", "No truck. Loader fills the remuck bay",
                                 load + 0.01, min(load + trip_s / T, stock_end), T, begin))
        if 1 - stock_end > 1.5 / T:
            text = "Bay full. Loader waits for a truck" if k == n else "Loader waits for the next truck"
            parts.append(_bubble(BAY_X, y - 12, "pause", text, stock_end + 0.01, 1, T, begin))
    bucket = "".join(
        f'<rect x="14" y="-12" width="7" height="4" fill="#c9a94f" opacity="0">{_window(a, b, T, begin)}</rect>'
        for a, b in ore)
    return f"""
  <g class="stage" data-stage="stoping">
    {"".join(parts)}
    <g transform="translate({home},{y})">
      <animateTransform attributeName="transform" type="translate"
                        values="{";".join(xs)}" keyTimes="{_times(kt)}" dur="{T:.2f}s" {B} repeatCount="indefinite"/>
      <g>
        <animateTransform attributeName="transform" type="scale" values="{";".join(flip)}" keyTimes="{_times(flip_t)}"
                          calcMode="discrete" dur="{T:.2f}s" {B} repeatCount="indefinite"/>
        {_loader_shape()}
        {bucket}
      </g>
    </g>
  </g>"""


# Why the spare trucks sit idle, named after whichever stage is holding the mine back.
SPARE_WHY = {
    "development": "There aren't enough stopes ready to mine",
    "stoping": "The stopes can't break ore any faster",
    "hoisting": "The shaft is already lifting all it can",
    "milling": "The mill is full, so more ore would only wait",
}


def _spare_trucks(idle: int, loaders_short: bool, bottleneck: str) -> str:
    # Trucks the mine doesn't need right now sit in line here, so the queue is the spare hauling capacity.
    if not idle:
        return ""
    shown = min(idle, 5)
    parts = [f'<g class="truck-parked">{_truck_parked(437 - 33 * i)}</g>' for i in range(shown)]
    more = f" (+{idle - shown} more)" if idle > shown else ""
    why = "Loaders can't fill them any faster" if loaders_short else SPARE_WHY.get(bottleneck, "The rest of the mine can't take more ore")
    noun = "truck" if idle == 1 else "trucks"
    # Starts right of the dashed tunnel down to the development heading, haloed so it reads over the stopes.
    parts.append(f'<text x="352" y="526" class="phase" style="text-anchor:start;paint-order:stroke;'
                 f'stroke:#eef1f4;stroke-width:4px;stroke-linejoin:round">'
                 f'{idle} spare {noun} parked{more}. {why}</text>')
    return f'<g class="stage" data-stage="hauling">{"".join(parts)}</g>'


SVG = Template("""
<svg class="scene" viewBox="0 0 1200 640" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="rock" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#eceff3"/><stop offset="1" stop-color="#d6dce3"/>
    </linearGradient>
    <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="8" height="8" fill="#c8d3de"/><line x1="0" y1="0" x2="0" y2="8" stroke="#aebdcc" stroke-width="3"/>
    </pattern>
    <pattern id="rubble" width="12" height="12" patternUnits="userSpaceOnUse">
      <rect width="12" height="12" fill="#efe0b0"/>
      <circle cx="3" cy="4" r="2.2" fill="#c9a94f"/><circle cx="9" cy="9" r="2.6" fill="#b8963d"/>
    </pattern>
    <pattern id="drillholes" width="10" height="70" patternUnits="userSpaceOnUse">
      <rect width="10" height="70" fill="#f1e3b8"/><line x1="5" y1="0" x2="5" y2="70" stroke="#a88a3a" stroke-dasharray="3 3"/>
    </pattern>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="160%">
      <feDropShadow dx="0" dy="2" stdDeviation="2.5" flood-color="#1b2a3a" flood-opacity="0.18"/>
    </filter>
  </defs>

  <rect id="sky" width="1200" height="140" fill="#f7f8fa"/>
  <rect y="140" width="1200" height="500" fill="url(#rock)"/>
  <path d="M0 250 Q300 235 600 255 T1200 245 M0 380 Q350 395 700 375 T1200 390 M0 520 Q400 505 800 525 T1200 515"
        stroke="#d0d7df" fill="none"/>
  <line x1="0" y1="140" x2="1200" y2="140" stroke="#bcc6d0" stroke-width="2"/>

  <polygon points="442,180 612,180 788,620 618,620" fill="#f6ecd0" stroke="#e5d6a6"/>
  <text x="520" y="200" class="lbl" fill="#a88a3a">ore body</text>

  <g id="g-hauling" class="stage">
    <polyline points="230,140 340,185 230,230 340,275 230,320"
              fill="none" stroke="#dfe4e9" stroke-width="12" stroke-linejoin="round"/>
    <polyline points="230,320 340,365 230,410 340,455 230,500"
              fill="none" stroke="#cfd6de" stroke-width="12" stroke-linejoin="round"/>
    <text x="352" y="226" class="lbl" style="text-anchor:start;font-weight:600">Ramp to surface</text>
    <text x="352" y="239" class="lbl" style="text-anchor:start">people, fuel, equipment</text>
    <path d="M222,140 a8,8 0 0 1 16,0" fill="#5b6876"/>
    <line x1="230" y1="320" x2="860" y2="320" stroke="#cfd6de" stroke-width="12"/>
    <line x1="230" y1="410" x2="860" y2="410" stroke="#cfd6de" stroke-width="12"/>
    <line x1="230" y1="500" x2="860" y2="500" stroke="#cfd6de" stroke-width="12"/>
    $trucks
  </g>

  <g id="g-stoping" class="stage">
    $stopes
  </g>

  $loading
  $workshop

  <g id="g-hoisting" class="stage">
    <rect x="850" y="60" width="25" height="500" fill="#e4e9ee" stroke="#c3cbd4"/>
    <path d="M842,140 L862,40 L883,140 M850,110 L876,110 M855,80 L870,80" stroke="#8795a3" stroke-width="3" fill="none"/>
    <circle cx="862" cy="40" r="7" fill="none" stroke="#5b6876" stroke-width="3"/>
    <rect x="895" y="110" width="44" height="30" fill="#ffffff" stroke="#c3cbd4"/>
    <rect x="854" y="310" width="17" height="22" fill="#2f80ed">$hoist_anim</rect>
    <polygon points="690,140 745,105 800,140" fill="#dfe4ea" stroke="#c3cbd4"/>
    <text x="745" y="132" class="lbl">waste</text>
  </g>

  <g id="g-milling" class="stage">
    <g class="conveyor">
      <line x1="885" y1="70" x2="965" y2="92" stroke="transparent" stroke-width="14"/>
      <line x1="885" y1="70" x2="965" y2="92" stroke="#8795a3" stroke-width="4" stroke-dasharray="6 5">$belt_anim</line>
      <text x="930" y="68" class="lbl" transform="rotate(15 930 68)">conveyor</text>
    </g>
    <rect x="965" y="62" width="190" height="78" fill="#ffffff" stroke="#c3cbd4"/>
    <path d="M965,62 L995,45 L1155,45 L1155,62" fill="#f1f4f7" stroke="#c3cbd4"/>
    <g transform="translate(1010,105)">
      <circle r="20" fill="#eaf2fe" stroke="#2f80ed" stroke-width="3"/>
      <g stroke="#2f80ed" stroke-width="2">
        <line x1="-18" y1="0" x2="18" y2="0"/><line x1="0" y1="-18" x2="0" y2="18"/>$mill_anim
      </g>
    </g>
    <circle cx="1068" cy="118" r="13" fill="#f1f4f7" stroke="#9aa7b4"/>
    <circle cx="1100" cy="118" r="13" fill="#f1f4f7" stroke="#9aa7b4"/>
    <text id="goldNow" x="1150" y="86" style="font-size:14px;font-weight:700;fill:#9a6a00;text-anchor:end"></text>
    <text id="goldSub" x="1150" y="99" style="font-size:10px;fill:#6b7785;text-anchor:end"></text>
    <path d="M1124,132 L1130,122 L1146,122 L1152,132 Z" fill="#e0b84c">
      <animate attributeName="opacity" values="1;0.5;1" dur="1.6s" repeatCount="indefinite"/>
    </path>
  </g>

  <g style="font-size:10.5px;fill:#4a5866">
    <rect x="520" y="618" width="16" height="8" rx="2" fill="#2f80ed"/><text x="540" y="626">Haul truck</text>
    <rect x="610" y="618" width="16" height="8" rx="2" fill="#f2b705"/><text x="630" y="626">Loader</text>
    <rect x="684" y="618" width="16" height="8" rx="2" fill="#f07c1b"/><text x="704" y="626">Drill rig</text>
  </g>

  <g>
    <circle cx="$bx" cy="$by" r="16" fill="none" stroke="#e5484d" stroke-width="3">
      <animate attributeName="r" values="14;34;14" dur="1.8s" repeatCount="indefinite"/>
      <animate attributeName="opacity" values="0.9;0;0.9" dur="1.8s" repeatCount="indefinite"/>
    </circle>
  </g>
</svg>
""")

PAGE = Template("""
<style>
  * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  body { margin: 0; }
  .wrap { position: relative; max-width: 1200px; margin: 0 auto; border-radius: 14px; overflow: hidden;
          background: #f7f8fa; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
  svg { display: block; width: 100%; height: auto; }
  .lbl { font-size: 10px; fill: #6b7785; text-anchor: middle; }
  .phase { font-size: 11px; font-weight: 600; fill: #2f80ed; text-anchor: middle; }
  .stage { transition: opacity 0.4s; }
  .touring .stage { opacity: 0.25; }
  .touring .stage.active { opacity: 1; }
  .pill { position: absolute; transform: translate(-50%, -50%); border: 0; border-radius: 999px;
          padding: 5px 12px; font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap;
          background: #2f80ed; color: #fff; box-shadow: 0 2px 6px rgba(47,128,237,0.35); }
  .pill.bottleneck { background: #e5484d; box-shadow: 0 2px 8px rgba(229,72,77,0.45); }
  .pill.on { outline: 3px solid rgba(47,128,237,0.3); }
  .card { position: absolute; right: 2%; bottom: 4%; width: 300px; background: #fff; border-radius: 12px;
          padding: 16px 18px; box-shadow: 0 8px 28px rgba(20,30,50,0.18); }
  .card h3 { margin: 0 24px 6px 0; font-size: 17px; color: #1b2a3a; }
  .card p { margin: 0 0 10px; font-size: 12.5px; line-height: 1.45; color: #4a5866; }
  .card .x { position: absolute; top: 8px; right: 10px; border: 0; background: none; padding: 2px 6px;
             font-size: 18px; line-height: 1; color: #9aa7b4; cursor: pointer; }
  .card .x:hover { color: #1b2a3a; }
  .card .mathbtn { display: block; }
  .row { display: flex; justify-content: space-between; font-size: 12.5px; color: #4a5866; margin: 3px 0; }
  .row b { color: #1b2a3a; }
  .bar { height: 6px; background: #edf1f5; border-radius: 3px; margin: 8px 0; overflow: hidden; }
  .bar div { height: 100%; background: #2f80ed; }
  .tag { display: inline-block; margin-top: 8px; padding: 3px 8px; font-size: 11px; font-weight: 700;
         letter-spacing: 0.04em; border: 1.5px solid #2fb170; color: #2fb170; border-radius: 3px; }
  .tag.red { border-color: #e5484d; color: #e5484d; }
  .owner { font-size: 11.5px; color: #6b7785; margin-top: 10px; line-height: 1.4; }
  .fxs { margin-top: 10px; padding-top: 8px; border-top: 1px dashed #dde3ea; }
  .fx { font-size: 11px; line-height: 1.9; color: #1b2a3a; margin-bottom: 4px; }
  .fxt { font-weight: 700; font-size: 11.5px; line-height: 1.3; }
  .fx .op { color: #6b7785; margin: 0 2px; }
  .c { display: inline-block; border-radius: 5px; padding: 0 5px; line-height: 1.35; vertical-align: middle;
       font-size: 11px; }
  .c small { display: block; font-size: 8.5px; opacity: 0.85; }
  .c.lv { background: #2f80ed; color: #fff; }
  .c.as { background: #eef1f4; border: 1px solid #d3d9e0; }
  .c.dv { background: #fff; border: 1px dashed #9aa7b4; }
  .fxkey { font-size: 10.5px; color: #6b7785; }
  .controls { position: absolute; left: 14px; top: 12px; display: flex; gap: 6px; }
  .controls button { border: 1px solid #c3cbd4; background: #fff; border-radius: 8px; padding: 5px 10px;
                     font-size: 12px; cursor: pointer; color: #1b2a3a; }
  .view { position: relative; }
  .clock { position: absolute; left: 14px; top: 48px; background: #fff; border: 1px solid #c3cbd4;
           border-radius: 8px; padding: 5px 10px; font-size: 12px; color: #1b2a3a; max-width: 330px; }
  .clock b { font-variant-numeric: tabular-nums; }
  .clock small { display: block; color: #6b7785; font-size: 10.5px; }
  .clock.pause { border-color: #f5a524; background: #fff8e8; }
  .daybar { position: relative; height: 10px; margin: 20px 0 3px; border-radius: 3px; width: 300px; }
  .daybar { background: linear-gradient(90deg, #fbe7a6 0 50%, #33476b 50% 100%); overflow: visible; }
  .daybar span { position: absolute; top: 0; height: 100%; background: #9aa7b4; }
  .daybar span.meal { background: #f5a524; }
  .daybar span.blast { background: #e5484d; top: -3px; height: 16px; border-radius: 2px; }
  .daybar b.boom { position: absolute; top: -17px; font-size: 11px; transform: translateX(-50%); }
  .daylegend { display: flex; flex-wrap: wrap; gap: 2px 9px; width: 300px; font-size: 10.5px; color: #4a5866; margin-top: 3px; }
  .daylegend i { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 3px; vertical-align: -1px; }
  .clock.blast { border-color: #e5484d; background: #fff0f0; }
  #sky { transition: fill 0.8s; }
  #mineView.night #sky { fill: #2c3e5c; }
  .daybar i { position: absolute; top: 0; width: 3px; height: 100%; background: #1b2a3a; }
  .dayleg { display: flex; justify-content: space-between; width: 300px; font-size: 10px; color: #6b7785; }
  #mineView svg { transition: opacity 0.3s; }
  #mineView.dim svg { opacity: 0.4; }
  #mineView.blasting svg.ov { opacity: 1; }
  svg.ov { position: absolute; left: 0; top: 0; pointer-events: none; }
  svg.ov .stage { pointer-events: auto; }
  .daybar { cursor: pointer; }
  .newring.flash { animation: newring 1.1s ease-in-out 4; }
  @keyframes newring { 0%, 100% { opacity: 0; } 35%, 65% { opacity: 1; } }
  .daybar::before { content: ""; position: absolute; left: 0; right: 0; top: -8px; bottom: -8px; }
  .daytip { position: absolute; top: 18px; display: none; width: 210px; box-sizing: border-box; background: #1b2a3a;
            color: #fff; font-size: 11px; line-height: 1.4; padding: 6px 9px; border-radius: 8px; pointer-events: none;
            z-index: 6; box-shadow: 0 3px 10px rgba(0,0,0,0.2); }
  .daytip b { display: block; }
  .note { position: absolute; transform: translate(-50%, -100%); background: #1b2a3a; color: #fff;
          font-size: 12px; padding: 5px 10px; border-radius: 8px; white-space: nowrap; pointer-events: none;
          opacity: 0; transition: opacity 0.4s; box-shadow: 0 3px 10px rgba(0,0,0,0.2); z-index: 4; }
  .note::after { content: ""; position: absolute; left: 50%; bottom: -5px; margin-left: -5px;
                 border: 5px solid transparent; border-bottom: 0; border-top-color: #1b2a3a; }
  .note.on { opacity: 1; }
  .note.event { background: #b86e00; }
  .note.event::after { border-top-color: #b86e00; }
  .poured { margin-top: 5px; padding-top: 5px; border-top: 1px dashed #dde3ea; font-size: 12px; }
  .poured b { color: #9a6a00; }
  .tip { position: absolute; pointer-events: none; background: #1b2a3a; color: #fff; font-size: 12px;
         line-height: 1.4; padding: 6px 9px; border-radius: 7px; max-width: 260px; display: none; z-index: 5;
         box-shadow: 0 4px 14px rgba(0,0,0,0.2); }
  .daybtns { display: flex; gap: 4px; margin-top: 6px; align-items: center; }
  .daybtns button { border: 1px solid #c3cbd4; background: #fff; border-radius: 6px; padding: 2px 8px;
                    font-size: 11px; cursor: pointer; color: #1b2a3a; }
  .daybtns #dayPP { min-width: 30px; }
  .daybtns .sp { margin-left: auto; display: inline-flex; gap: 2px; }
  .daybtns .sp button.on { background: #2f80ed; border-color: #2f80ed; color: #fff; }
  .tabs { position: absolute; top: 12px; left: 50%; transform: translateX(-50%); display: flex; gap: 3px;
          background: #fff; border: 1px solid #c3cbd4; border-radius: 9px; padding: 3px; }
  .tab { border: 0; background: transparent; padding: 5px 12px; border-radius: 7px; font-size: 12px;
         font-weight: 600; color: #4a5866; cursor: pointer; }
  .tab.on { background: #2f80ed; color: #fff; }
  .tabtag { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #e5484d;
            margin-left: 6px; box-shadow: 0 0 0 2px #fff; vertical-align: 1px; }
  .sv-tag { display: inline-block; margin-left: 8px; padding: 2px 7px; font-size: 10.5px; font-weight: 700;
            letter-spacing: 0.04em; border: 1.5px solid #e5484d; color: #e5484d; border-radius: 3px;
            vertical-align: 2px; }
  .sv-ok { display: block; font-size: 11px; font-weight: 400; color: #6b7785; margin-top: 2px; }
  .link { margin-top: 10px; border: 0; background: none; padding: 0; color: #2f80ed; font-weight: 600;
          font-size: 12.5px; cursor: pointer; }
  .sv-panel { position: absolute; right: 1.5%; top: 9%; width: 30%; background: #fff; border-radius: 12px;
              padding: 12px 16px; box-shadow: 0 8px 28px rgba(20,30,50,0.14); font-size: 12px; color: #4a5866;
              max-height: 88%; overflow-y: auto; }
  .sv-panel h3 { margin: 0 0 8px; font-size: 16px; color: #1b2a3a; }
  .sv-stats { display: flex; gap: 8px; margin-bottom: 8px; }
  .sv-stats div { flex: 1; background: #f3f6f9; border-radius: 8px; padding: 6px 8px; }
  .sv-stats b { display: block; font-size: 15px; color: #1b2a3a; }
  .sv-stats span { font-size: 10.5px; }
  .sv-sub { margin: 9px 0 4px; font-weight: 700; color: #1b2a3a; font-size: 12px; }
  .sv-bar { display: flex; height: 12px; border-radius: 4px; overflow: hidden; margin-bottom: 4px; }
  .sv-row { display: flex; justify-content: space-between; margin: 2px 0; gap: 8px; }
  .sv-row i { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 6px; }
  .sv-row b { color: #1b2a3a; }
  .sv-note { margin-top: 4px; line-height: 1.4; }
  .sv-who { font-size: 12px; font-weight: 600; color: #2f80ed; margin-bottom: 6px; }
  .sv-who small { display: block; font-weight: 400; color: #6b7785; font-size: 10.5px; }
  .sv-cu { border-radius: 8px; }
  .sv-what { margin: 6px 0 2px; line-height: 1.4; min-height: 34px; }
  .sv-what b { color: #1b2a3a; }
  .sv-bar { position: relative; }
  .sv-bar div, .sv-note a[data-ph] { cursor: pointer; }
  .sv-note a[data-ph] { color: #2f80ed; text-decoration: none; }
  .sv-note a[data-ph]:hover { text-decoration: underline; }
  #sv-mark { position: absolute; top: -3px; width: 3px; height: 18px; background: #1b2a3a; border-radius: 2px;
             display: none; }
  .sv-clock { top: auto; bottom: 0.8%; left: 3.3%; width: 63%; max-width: none; padding: 3px 10px; }
  .sv-crow { display: flex; align-items: center; gap: 14px; }
  .sv-crow .daybtns { margin-top: 2px; flex-shrink: 0; }
  .sv-crow .daybtns button { white-space: nowrap; }
  .sv-crow .poured { margin: 2px 0 0; padding: 0; border: 0; flex: 1; min-width: 0; text-align: right;
                     white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  #sv-day { white-space: nowrap; min-width: 200px; }
  .sv-barwrap { flex: 1; }
  .sv-barwrap .dayleg { width: auto; }
  .sv-daybar { width: auto; margin: 5px 0 2px; background: #dde3ea; }
  .sv-daybar .sv-tick { width: 2px; background: #c9a94f; }
  .sv-speeds { display: inline-flex; gap: 2px; }
  .sv-speeds button.on { background: #2f80ed; border-color: #2f80ed; color: #fff; }
  .stagebox { position: relative; }
  .note { width: max-content; }
  .note.fix { background: #2fb170; }
  .note.fix::after { border-top-color: #2fb170; }
  .strip { display: none; }
  /* A phone is too narrow to float the clock, card and labels over the drawing, so they stack under it:
     stage chips in place of the labels, the time on one line (tap it for the rest of the clock), and the
     card when a chip is tapped. */
  @media (max-width: 720px) {
    .wrap { display: flex; flex-direction: column; border-radius: 10px; }
    .tabs { position: static; transform: none; order: -1; align-self: center; margin: 6px 0; }
    .tab { padding: 4px 10px; font-size: 11.5px; }
    .controls, .pill { display: none; }
    .strip { display: flex; flex-wrap: wrap; gap: 3px; padding: 6px 8px; }
    .chip { border: 1px solid #c3cbd4; background: #fff; border-radius: 999px; padding: 3px 6px; font-size: 10.5px;
            font-weight: 600; color: #1b2a3a; cursor: pointer; }
    .chip.bottleneck { background: #e5484d; border-color: #e5484d; color: #fff; }
    .chip.on { box-shadow: 0 0 0 2px rgba(47,128,237,0.5); }
    .clock { position: static; max-width: none; margin: 0 8px 8px; padding: 4px 10px; }
    #mineView:not(.showclock) .clock > :not(#clockTxt) { display: none; }
    #clockTxt { cursor: pointer; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    #mineView.showclock #clockTxt { white-space: normal; }
    #clockTxt::after { content: " \\25BE"; color: #6b7785; }
    #mineView.showclock #clockTxt::after { content: " \\25B4"; }
    .daybar, .dayleg, .daylegend { width: auto; }
    .card { position: relative; right: auto; bottom: auto; width: auto; margin: 0 8px 8px;
            box-shadow: 0 2px 10px rgba(20,30,50,0.12); }
    .note { font-size: 10.5px; padding: 4px 8px; white-space: normal; max-width: 72%; text-align: center; }
    .sv-panel, .sv-clock { position: static; width: auto; max-height: none; margin: 6px 8px; }
    .sv-why { max-width: none !important; margin: 6px 8px !important; }
    .sv-crow { flex-wrap: wrap; gap: 6px; }
    #sv-day { min-width: 0; }
  }
</style>
<div class="wrap" id="wrap">
  <div class="view" id="mineView">
    <div class="stagebox">
      $svg
      <svg class="ov" id="devSvg" viewBox="0 0 1200 640" xmlns="http://www.w3.org/2000/svg">$development</svg>
      $pills
      <div class="tip" id="tip"></div>
      <div class="note" id="note"></div>
    </div>
    $strip
    <div class="clock" id="clock"></div>
    <div class="card" id="card"></div>
    <div class="controls">
      <button id="tour">&#9654; Tour the mine</button>
      <button id="prev">&#8249;</button>
      <button id="next">&#8250;</button>
    </div>
  </div>
  <div class="view" id="stopeView" style="display:none">$stopeview</div>
  <div class="tabs">
    <button class="tab on" data-view="mineView">Whole mine</button>
    <button class="tab" data-view="stopeView">Inside the stopes$stopetag</button>
  </div>
</div>
<script>
  const DATA = $data;
  const ORDER = $order;
  const wrap = document.getElementById("wrap");
  const card = document.getElementById("card");
  // The math starts folded so the card stays short. Once opened it stays open from stage to stage.
  let idx = ORDER.indexOf(DATA.bottleneck), timer = null, mathOpen = false;

  function show(key) {
    const s = DATA.stages[key];
    document.querySelectorAll(".stage").forEach(g => g.classList.toggle("active", (g.dataset.stage || g.id.slice(2)) === key));
    document.querySelectorAll(".pill, .chip[data-key]").forEach(p => p.classList.toggle("on", p.dataset.key === key));
    const tag = key === DATA.bottleneck ? '<span class="tag red">BOTTLENECK</span>'
              : (s.tag ? '<span class="tag">' + s.tag + '</span>' : '');
    const bar = s.util === null ? '' : '<div class="bar"><div style="width:' + Math.min(s.util, 100) + '%"></div></div>';
    const math = !s.fx ? '' : '<button class="link mathbtn" data-math>' + (mathOpen ? 'Hide the math' : 'Show the math &#8250;') +
      '</button>' + (mathOpen ? '<div class="fxs">' + s.fx + '<div class="fxkey"><span class="c lv">blue</span> = your sliders</div></div>' : '');
    card.style.display = "";
    card.innerHTML = '<button class="x" data-close title="Close">&#215;</button><h3>' + s.label + '</h3><p>' + s.explain + '</p>' +
      s.rows.map(r => '<div class="row"><span>' + r[0] + '</span><b>' + r[1] + '</b></div>').join('') +
      bar + tag + math +
      '<div class="owner">' + s.owner + '<br>Data: ' + s.systems + '</div>' +
      (key === "stoping" ? '<button class="link" data-goto="stopeView">Look inside the stopes &#8250;</button>' : '');
    idx = ORDER.indexOf(key);
  }
  // Closing hides the card until a stage label, the tour or the arrows open it again.
  document.addEventListener("click", e => {
    if (e.target.closest("[data-close]")) card.style.display = "none";
    if (e.target.closest("[data-math]")) { mathOpen = !mathOpen; show(ORDER[idx]); }
  });
  function step(d) { show(ORDER[(idx + d + ORDER.length) % ORDER.length]); }
  function stopTour() { clearInterval(timer); timer = null; wrap.classList.remove("touring");
                        document.getElementById("tour").innerHTML = "&#9654; Tour the mine"; }
  document.getElementById("tour").onclick = () => {
    if (timer) return stopTour();
    wrap.classList.add("touring"); show(ORDER[0]);
    document.getElementById("tour").innerHTML = "&#9632; Stop";
    timer = setInterval(() => { if (idx === ORDER.length - 1) return stopTour(); step(1); }, 4500);
  };
  document.getElementById("prev").onclick = () => { wrap.classList.add("touring"); step(-1); };
  document.getElementById("next").onclick = () => { wrap.classList.add("touring"); step(1); };
  const narrow = window.matchMedia("(max-width: 720px)");
  document.querySelectorAll(".pill, .chip[data-key]").forEach(p => p.onclick = () => {
    stopTour(); wrap.classList.add("touring"); show(p.dataset.key);
    if (narrow.matches) card.scrollIntoView({ block: "nearest", behavior: "smooth" });
  });
  show(DATA.bottleneck);
  // The mine opens with no card over it. A stage label, the tour or the arrows bring it up.
  card.style.display = "none";

  const SV = $stopedata;
  const stopeSvg = document.querySelector("#stopeView svg.sv-grid");
  function switchView(id) {
    document.querySelectorAll(".view").forEach(v => v.style.display = v.id === id ? "" : "none");
    document.querySelectorAll(".tab").forEach(t => t.classList.toggle("on", t.dataset.view === id));
    if (id === "stopeView") stopTour();
  }
  document.querySelectorAll(".tab").forEach(t => t.onclick = () => switchView(t.dataset.view));
  document.addEventListener("click", e => { const g = e.target.closest("[data-goto]"); if (g) switchView(g.dataset.goto); });
  document.addEventListener("click", e => { const g = e.target.closest("[data-show]"); if (g) { stopTour(); show(g.dataset.show); } });
  const mineView = document.getElementById("mineView");
  const mineSvg = mineView.querySelector("svg");
  const clock = document.getElementById("clock");
  const worked = 24 - DATA.day.events.reduce((a, e) => a + e.to - e.from, 0);
  const SPEEDS = [["Slow", DATA.day.seconds * 2.5], ["Normal", DATA.day.seconds], ["Fast", DATA.day.seconds / 3]];
  const kindOf = e => e.label.startsWith("Central blast") ? "blast" : e.label.startsWith("Meal") ? "meal" : "change";
  clock.innerHTML = '<div id="clockTxt"></div><div class="daybar" id="daybar">' +
    DATA.day.events.map(e => '<span class="' + kindOf(e) + '" style="left:' + (e.from / 24 * 100) + '%;width:' + ((e.to - e.from) / 24 * 100) + '%"></span>' +
      (kindOf(e) === "blast" ? '<b class="boom" style="left:' + ((e.from + e.to) / 48 * 100) + '%">&#128165;</b>' : "")).join("") +
    '<i id="dayMark"></i></div><div class="dayleg"><span>06:00</span><span>18:00</span><span>06:00</span></div>' +
    '<div class="daylegend"><span><i style="background:#fbe7a6"></i>Day shift</span><span><i style="background:#33476b"></i>Night shift</span>' +
    '<span><i style="background:#9aa7b4"></i>Shift change</span><span><i style="background:#f5a524"></i>Meal</span>' +
    '<span><i style="background:#e5484d"></i>Central blast</span></div>' +
    '<small>Machines work <b>' + worked.toFixed(1).replace(".0", "") + ' of 24 h</b>. The rest is stops.</small>' +
    '<div class="daybtns"><button id="dayPP">&#10074;&#10074;</button><button id="dayBack" title="Previous stop">&#8249; Back</button>' +
    '<button id="dayNext" title="Next stop">Next &#8250;</button><span class="sp">' +
    SPEEDS.map(([n, sec], i) => '<button data-sec="' + sec + '"' + (i === 1 ? ' class="on"' : '') + '>' + n + '</button>').join("") +
    '</span></div>';
  // Hovering the day bar says what that stretch of the day is.
  const dayTip = document.createElement("div");
  dayTip.className = "daytip";
  const WHY = { change: "Crews travel underground and hand over. Machines sit idle.",
                meal: "Crews stop to eat. Machines sit idle.",
                blast: "Every face and stope that's ready fires at once. Everyone stays out until the air clears." };
  const NAME = { change: "Shift change", meal: "Meal break", blast: "Central blast" };
  const at = h => { const m = Math.round((6 + h) * 60) % 1440;
                    return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0"); };
  const bar = document.getElementById("daybar");
  bar.appendChild(dayTip);
  bar.addEventListener("mousemove", e => {
    const r = bar.getBoundingClientRect();
    const h = Math.min(Math.max((e.clientX - r.left) / r.width, 0), 0.999) * 24;
    const evs = DATA.day.events, ev = evs.find(x => h >= x.from && h < x.to);
    let name, why, from, to;
    if (ev) { const k = kindOf(ev); name = NAME[k]; why = WHY[k]; from = ev.from; to = ev.to; }
    else {
      name = h < 12 ? "Day shift" : "Night shift";
      why = "Crews drill, muck, haul ore and hoist it to the mill.";
      from = Math.max(0, ...evs.filter(x => x.to <= h).map(x => x.to));
      to = Math.min(24, ...evs.filter(x => x.from > h).map(x => x.from));
    }
    dayTip.innerHTML = "<b>" + name + " &#183; " + at(from) + " to " + at(to) + "</b>" + why;
    dayTip.style.display = "block";
    dayTip.style.left = Math.min(Math.max(e.clientX - r.left - 105, 0), r.width - 210) + "px";
  });
  bar.addEventListener("mouseleave", () => dayTip.style.display = "none");
  const clockTxt = document.getElementById("clockTxt"), dayMark = document.getElementById("dayMark");
  // On a phone the clock folds to its first line. Tapping the time opens the rest.
  clockTxt.onclick = () => { if (narrow.matches) document.getElementById("mineView").classList.toggle("showclock"); };
  // h is hours since 06:00. The clock is ours, so it can pause, jump and change speed.
  // It opens on the first working minute. Starting at 06:00 would open on a shift change, with the mine stopped.
  const opening = DATA.day.events.find(e => e.from === 0);
  const clk = { h: opening ? opening.to : 0, playing: true, sec: DATA.day.seconds, last: performance.now() };
  const dayPP = document.getElementById("dayPP");
  function setDayPlaying(on) { clk.playing = on; dayPP.innerHTML = on ? "&#10074;&#10074;" : "&#9654;"; }
  dayPP.onclick = () => setDayPlaying(!clk.playing);
  const starts = DATA.day.events.map(e => e.from);
  document.getElementById("dayNext").onclick = () => {
    clk.h = starts.find(x => x > clk.h + 0.01) ?? starts[0]; setDayPlaying(false); dayTick();
  };
  document.getElementById("dayBack").onclick = () => {
    const before = starts.filter(x => x < clk.h - 0.01);
    clk.h = before.length ? before[before.length - 1] : starts[starts.length - 1]; setDayPlaying(false); dayTick();
  };
  document.getElementById("daybar").onclick = e => {
    const r = e.currentTarget.getBoundingClientRect();
    clk.h = Math.min(Math.max((e.clientX - r.left) / r.width, 0), 0.999) * 24; setDayPlaying(false); dayTick();
  };
  clock.querySelectorAll(".sp button").forEach(b => b.onclick = () => {
    clk.sec = +b.dataset.sec; clock.querySelectorAll(".sp button").forEach(x => x.classList.toggle("on", x === b));
  });
  function dayTick() {
    const now = performance.now();
    if (clk.playing) clk.h = (clk.h + (now - clk.last) / 1000 / clk.sec * 24) % 24;
    clk.last = now;
    const h = clk.h;
    const ev = DATA.day.events.find(e => h >= e.from && h < e.to);
    const hh = Math.floor((6 + h) % 24), mm = Math.floor((h % 1) * 60);
    const shift = h < 12 ? "&#9728;&#65039; Day shift" : "&#127769; Night shift";
    mineView.classList.toggle("night", h >= 12);
    const paused = (!!ev || !clk.playing) && mineView.style.display !== "none";
    if (paused !== mineView.classList.contains("paused")) {
      mineView.classList.toggle("paused", paused);
      paused ? mineSvg.pauseAnimations() : mineSvg.unpauseAnimations();
    }
    mineView.classList.toggle("dim", !!ev);
    mineView.classList.toggle("blasting", !!ev && ev.label.startsWith("Central blast"));
    devTick(h);
    clock.classList.toggle("pause", !!ev);
    clock.classList.toggle("blast", !!ev && kindOf(ev) === "blast");
    clockTxt.innerHTML = "&#128336; <b>" + String(hh).padStart(2, "0") + ":" + String(mm).padStart(2, "0") +
      "</b> " + shift + " &#183; " + (ev ? "<b>" + ev.label + "</b>" : "working");
    dayMark.style.left = (h / 24 * 100).toFixed(2) + "%";
    // The engine runs the mill around the clock (24 h at its uptime), fed from the ore bin while the
    // mine is stopped, so gold builds steadily and reaches the day's figure at the end of the day.
    const oz = DATA.gold.ozDay * h / 24;
    goldNow.textContent = Math.round(oz).toLocaleString() + " oz";
    goldSub.textContent = "so far today · " + cash(oz * DATA.gold.price);
  }
  // The counter sits by the gold pile in the mill, not in the clock card.
  const goldNow = document.getElementById("goldNow"), goldSub = document.getElementById("goldSub");
  // The development face runs one round per shift on the page clock, so its blast lands in the
  // central blast window. Shift change and meals freeze it; the blast window itself plays.
  const devSvg = document.getElementById("devSvg");
  devSvg.pauseAnimations();
  function devTick(h) {
    const s0 = h < 12 ? 0 : 12, end = s0 + 12;
    let idleSoFar = 0, idle = 0;
    DATA.day.events.forEach(e => {
      if (e.from < s0 || e.from >= end || e.label.startsWith("Central blast")) return;
      idle += e.to - e.from;
      idleSoFar += Math.max(0, Math.min(h, e.to) - e.from);
    });
    const w = Math.min(Math.max((h - s0 - idleSoFar) / (12 - idle), 0), 0.9999);
    devSvg.setCurrentTime(w * DATA.devSeconds);
  }
  // Notifications pop up where things happen: stops during the day win, otherwise they take turns.
  const note = document.getElementById("note");
  let noteI = 0, noteAt = -1e9, noteEv = null, holdUntil = 0;
  function pop(n, kind) {
    note.innerHTML = n.text;
    note.classList.toggle("event", kind === "event"); note.classList.toggle("fix", kind === "fix");
    const w = note.parentElement.getBoundingClientRect().width, half = note.offsetWidth / 2 + 4;
    note.style.left = Math.min(Math.max(n.x / 1200 * w, half), w - half) + "px";
    note.style.top = (n.y / 6.4) + "%";
    note.classList.add("on"); noteAt = performance.now();
  }
  setInterval(() => {
    if (performance.now() < holdUntil) return;
    const ev = DATA.day.events.find(e => clk.h >= e.from && clk.h < e.to);
    const kind = ev ? ev.label.split(":")[0] : null;
    if (kind !== noteEv) {
      noteEv = kind;
      if (kind && DATA.notes.events[kind]) return pop(DATA.notes.events[kind], "event");
      note.classList.remove("on"); noteAt = performance.now() - 3500;
    }
    if (kind) return;
    const age = performance.now() - noteAt;
    if (age > 4500 && note.classList.contains("on")) note.classList.remove("on");
    if (age > 6000 && DATA.notes.cycle.length) pop(DATA.notes.cycle[noteI++ % DATA.notes.cycle.length]);
  }, 250);
  function cash(x) { return x >= 1e6 ? "$$" + (x / 1e6).toFixed(1) + "M" : "$$" + Math.round(x / 1e3) + "k"; }
  setInterval(dayTick, 100); dayTick();

  const tip = document.getElementById("tip");
  mineSvg.addEventListener("mousemove", e => {
    const hit = DATA.tips.find(([sel]) => e.target.closest(sel));
    if (!hit) { tip.style.display = "none"; return; }
    const box = mineView.getBoundingClientRect();
    tip.textContent = hit[1];
    tip.style.display = "block";
    const x = e.clientX - box.left + 14, y = e.clientY - box.top + 14;
    tip.style.left = Math.min(x, box.width - 270) + "px";
    tip.style.top = Math.min(y, box.height - 60) + "px";
  });
  mineSvg.addEventListener("mouseleave", () => tip.style.display = "none");
  devSvg.addEventListener("mousemove", e => mineSvg.dispatchEvent(new MouseEvent("mousemove", e)));
  devSvg.addEventListener("mouseleave", () => tip.style.display = "none");

  // Inside the stopes: the grid's animations stay paused and we set its clock ourselves,
  // so play, pause, scrubbing and speed all work.
  const sv = { day: 0, playing: true, speed: SV.dps, sel: 0, follow: true, anim: 0, last: performance.now() };
  const byId = id => document.getElementById(id);
  const byRC = {};
  SV.blocks.forEach((b, i) => byRC[b[0] + "_" + b[1]] = i);
  if (SV.blocks.length) {
    stopeSvg.pauseAnimations();
    sv.sel = SV.blocks.reduce((best, b, i) => b[5] < SV.blocks[best][5] ? i : best, 0);
  }
  const TEXT = {
    Drill: "Long holes drilled down from above.",
    Fire: "This round's rings of holes went off in the mine's central blast at the end of a shift. Everyone was out of the mine.",
    Muck: "Remote loaders pull the broken ore out from below before the next round fires. All stopes share " + SV.loadersOre + " loaders, so fewer loaders means slower mucking.",
    Scan: "A laser maps the empty hole. Anything bigger than planned is waste rock that fell in from the walls (" +
          SV.dilution + "% here). It rode the trucks and went through the mill with no gold in it, so the scan tells the " +
          "crew how to blast the next stope better.",
    Fill: "Paste pumped in from above.",
    Cure: "Paste hardens so the next stope can go beside it.",
  };
  const VERB = { Drill: "Drilling", Muck: "Blasting and mucking", Scan: "Scanning", Fill: "Filling", Cure: "Curing" };
  const NB_FILL = { NoTunnel: "#f1e3b8", Waiting: "#f1e3b8", Drill: "#f1e3b8",
                    Muck: "url(#cu-rubble)", Scan: "#cfe0f8", Fill: "#b8c5d2", Cure: "url(#cu-hatch)", Done: "#b8c5d2" };

  function bstate(i, day) {
    const b = SV.blocks[i];
    if (day < b[6]) return { name: "NoTunnel" };
    if (day < b[5]) return { name: "Waiting" };
    let t = day - b[5];
    for (const [n, d] of SV.phases) {
      if (t < d) {
        const s = { name: n, k: t, d: d, prog: t / d };
        if (n === "Muck") {
          // The stope is fired in rounds spread across this phase, a slice at a time.
          const rounds = b[8], len = d / rounds;
          s.round = Math.min(Math.floor(t / len), rounds - 1);
          s.rounds = rounds;
          s.sinceFire = t - s.round * len;
          s.blasted = (s.round + 1) / rounds;
        }
        return s;
      }
      t -= d;
    }
    return { name: "Done" };
  }
  function roundDays(b) {
    const first = b[5] + SV.phases[0][1], len = SV.phases[1][1] / b[8];
    return Array.from({ length: b[8] }, (_, k) => first + k * len);
  }
  function neighbours(i) {
    const b = SV.blocks[i];
    return [b[1] - 1, b[1] + 1].map(c => byRC[b[0] + "_" + c]).filter(x => x !== undefined);
  }
  function attr(id, a) { const el = byId(id); for (const k in a) el.setAttribute(k, a[k]); }
  function vis(id, on) { byId(id).style.display = on ? "" : "none"; }
  function outline(id, i, on) {
    if (!on) return attr(id, { display: "none" });
    const b = SV.blocks[i];
    attr(id, { display: "", x: b[2] - 3, y: b[3] - 3, width: b[4] + 6, height: SV.cellH + 6 });
  }
  function stopeName(b) {
    return "Level " + (b[0] + 1) + ", stope " + (b[1] + 1) + " &#183; " + (b[7] ? "primary" : "secondary");
  }

  function drawStope(day) {
    const i = sv.sel, b = SV.blocks[i], s = bstate(i, day), nbs = neighbours(i);
    const hasLoader = (SV.turns[i] || []).some(t => day >= t[0] && day < t[1]);
    const cured = nbs.length ? Math.max(...nbs.map(n => SV.blocks[n][5] + SV.cycle)) : 0;
    const waitingOnNb = s.name === "Waiting" && !b[7] && cured > day;
    outline("sv-sel", i, true);
    [0, 1].forEach(k => outline("sv-nb" + k, nbs[k], waitingOnNb && nbs[k] !== undefined));

    byId("sv-who").innerHTML = stopeName(b);
    let what;
    if (s.name === "NoTunnel") what = "<b>No tunnel yet.</b> It arrives around day " + Math.ceil(b[6]) + ".";
    else if (waitingOnNb) what = "<b>Waiting on its neighbours.</b> Their paste cures on day " + Math.ceil(cured) + ".";
    else if (s.name === "Waiting") what = "<b>Ready.</b> Its turn comes on day " + Math.ceil(b[5]) + ".";
    else if (s.name === "Done") what = "<b>Done.</b> Mined, filled and cured.";
    else if (s.name === "Muck" && s.sinceFire >= 1 && !hasLoader)
      what = "<b>Round " + (s.round + 1) + " of " + s.rounds + ", waiting for a loader.</b> Broken ore sits here until one is free. " +
        "The mine has " + SV.crews + " loader" + (SV.crews > 1 ? "s" : "") + " free for ore, and older stopes go first.";
    else if (s.name === "Muck") what = "<b>Round " + (s.round + 1) + " of " + s.rounds + (s.sinceFire < 1 ? " fired" : ", mucking") +
      ".</b> " + (s.sinceFire < 1 ? TEXT.Fire : TEXT.Muck);
    else what = "<b>" + VERB[s.name] + (s.d > 1 ? " &#183; day " + (Math.floor(s.k) + 1) + " of " + Math.round(s.d) : "") + ".</b> " + TEXT[s.name];
    byId("sv-what").innerHTML = what;

    const n = s.name, prog = s.prog || 0, top = 30, h = 116;
    const mined = ["Muck", "Scan", "Fill", "Cure", "Done"].includes(n);
    vis("cu-ore", true);
    vis("cu-void", mined);
    // Rounds break the stope a slice at a time; the empty part trails the broken part as loaders muck it.
    const firing = n === "Muck";
    const blasted = firing ? s.blasted : 0, mucked = firing ? Math.min(prog, blasted) : 1;
    attr("cu-void", { width: 60 * mucked });
    vis("cu-rub", firing);
    attr("cu-rub", { x: 130 + 60 * mucked, width: Math.max(60 * (blasted - mucked), 0) });
    const paste = n === "Fill" ? h * prog : (n === "Cure" || n === "Done") ? h : 0;
    attr("cu-paste", { y: top + h - paste, height: paste });
    vis("cu-cure", n === "Cure");
    vis("cu-holes", n === "Drill" || firing);
    // The rig drills the holes one after another, moving along the drill level.
    const holes = [...byId("cu-holes").querySelectorAll("line")];
    const at = n === "Drill" ? prog * holes.length : holes.length;
    const cur = Math.min(Math.floor(at), holes.length - 1);
    holes.forEach((l, k) => {
      l.setAttribute("y2", top + h * Math.min(Math.max(at - k, 0), 1));
      l.style.display = (+l.getAttribute("x1") - 130) / 60 < blasted ? "none" : "";
    });
    const rodEnd = top + h * Math.min(Math.max(at - cur, 0), 1);
    attr("cu-rig", { transform: "translate(" + holes[cur].getAttribute("x1") + ",0)" });
    attr("cu-rod", { y2: rodEnd }); attr("cu-bit", { cy: rodEnd });
    vis("cu-rig", n === "Drill");
    const flash = firing && s.sinceFire < 1;
    vis("cu-flash", flash);
    if (flash) attr("cu-flash", { cx: 130 + 60 * (s.round + 0.5) / s.rounds, opacity: 0.85 * (1 - s.sinceFire) });
    vis("cu-scan", n === "Scan"); vis("cu-scanlbl", n === "Scan");
    vis("cu-pipe", n === "Fill");
    attr("cu-pipe", { y2: top + h - paste });
    vis("cu-ld", n === "Muck" && hasLoader);
    const LBL = { NoTunnel: "Ore", Waiting: "Ore", Drill: "Ore", Muck: flash ? "Blast!" : "Broken ore",
                  Scan: "Laser scan", Fill: "Paste", Cure: "Paste hardening", Done: "Solid paste" };
    byId("cu-lbl").textContent = LBL[n];
    vis("cu-pipelbl", n === "Fill");
    const swing = Math.abs(((sv.anim / 2.2) % 2) - 1);
    attr("cu-ld", { transform: "translate(" + (150 + swing * 130).toFixed(1) + ",0)" });
    byId("cu-msg").textContent = n === "Done" ? "\u2713" : n === "NoTunnel" ? "?" : "";
    const tunnel = n === "NoTunnel";
    ["cu-top", "cu-bot"].forEach(id => attr(id, { fill: tunnel ? "#e9edf1" : "#cfd6de",
                                                  stroke: tunnel ? "#9aa7b4" : "none", "stroke-dasharray": "5 3" }));
    attr("cu-out", { "stroke-dasharray": tunnel ? "5 3" : "none" });
    const side = { "cu-l": byRC[b[0] + "_" + (b[1] - 1)], "cu-r": byRC[b[0] + "_" + (b[1] + 1)] };
    vis("cu-nbl", side["cu-l"] !== undefined); vis("cu-nbr", side["cu-r"] !== undefined);
    for (const id in side) {
      const k = side[id];
      attr(id, { fill: k === undefined ? "#dfe4ea" : NB_FILL[bstate(k, day).name],
                 stroke: k === undefined ? "none" : waitingOnNb ? "#f5a524" : "#9aa7b4",
                 "stroke-width": waitingOnNb && k !== undefined ? 3 : 1 });
    }
    const mark = byId("sv-mark");
    const into = day - b[5];
    mark.style.display = into >= 0 && into < SV.cycle ? "block" : "none";
    mark.style.left = (into / SV.cycle * 100).toFixed(2) + "%";
  }

  function render() {
    const day = sv.day;
    stopeSvg.setCurrentTime(day / SV.dps);
    if (sv.follow) {
      const cur = SV.blocks[sv.sel];
      if (bstate(sv.sel, day).name === "Done" || day < cur[5]) {
        let best = -1;
        SV.blocks.forEach((b, i) => { if (b[5] <= day && (best < 0 || b[5] > SV.blocks[best][5])) best = i; });
        if (best >= 0) sv.sel = best;
      }
    }
    let active = 0, done = 0, ore = 0, fired = 0;
    SV.blocks.forEach(b => {
      if (roundDays(b).some(r => day >= r && day < r + 1)) fired++;
      if (day >= b[5] && day < b[5] + SV.cycle) active++;
      if (day >= b[5] + SV.cycle) done++;
      ore += SV.tonnes * Math.min(Math.max((day - b[5] - SV.muckStart) / SV.muckDays, 0), 1);
    });
    byId("sv-day").innerHTML = "&#128197; <b>Day " + Math.floor(day) + "</b> &#183; " + active + " stope" + (active === 1 ? "" : "s") + " in progress";
    byId("sv-mark2").style.left = (day / SV.total * 100).toFixed(2) + "%";
    // The plan's limit only shows when another stage keeps the mine from using all of it.
    const b = s => '<tspan style="font-weight:700">' + s + "</tspan>";
    const allowed = active < SV.active ? " (the plan allows " + SV.active + ")" : "";
    byId("sv-live").innerHTML = "You're mining " + b(active) + " stope" + (active === 1 ? "" : "s") + " at a time" + allowed + ". " +
      b(done) + " done, " + b(active) + " in progress, " + b(SV.blocks.length - done - active) + " waiting their turn.";
    byId("sv-stats").innerHTML = "&#9935;&#65039; <b>" + Math.round(ore / 1000).toLocaleString() + "k t</b> mucked &#183; &#128165; " +
      (fired ? "<b>" + fired + " stope" + (fired > 1 ? "s" : "") + "</b> blasted today" : "Tunnel faces only today");
    drawStope(day);
  }

  function svLoop(now) {
    const dt = Math.min((now - sv.last) / 1000, 0.1);
    sv.last = now;
    if (SV.blocks.length && byId("stopeView").style.display !== "none") {
      if (sv.playing) { sv.day = (sv.day + dt * sv.speed) % SV.total; sv.anim += dt; }
      render();
    }
    requestAnimationFrame(svLoop);
  }
  if (SV.blocks.length) {
    const pp = byId("sv-pp");
    const setPlaying = on => { sv.playing = on; pp.innerHTML = on ? "&#10074;&#10074;" : "&#9654;"; };
    pp.onclick = () => setPlaying(!sv.playing);
    // Back and Next step between stope starts, the way the Whole mine clock steps between stops.
    const svStarts = [...new Set(SV.blocks.map(b => b[5]))].sort((a, b) => a - b);
    const jump = d => { sv.day = Math.min(d, SV.total - 0.01); sv.follow = true; setPlaying(false); };
    byId("sv-next").onclick = () => jump(svStarts.find(x => x > sv.day + 0.01) ?? svStarts[0]);
    byId("sv-back").onclick = () => {
      const before = svStarts.filter(x => x < sv.day - 0.01);
      jump(before.length ? before[before.length - 1] : svStarts[svStarts.length - 1]);
    };
    byId("sv-bar").onclick = e => {
      const r = e.currentTarget.getBoundingClientRect();
      jump(Math.min(Math.max((e.clientX - r.left) / r.width, 0), 0.999) * SV.total);
    };
    document.querySelectorAll(".sv-speeds button").forEach(btn => btn.onclick = () => {
      sv.speed = +btn.dataset.s;
      document.querySelectorAll(".sv-speeds button").forEach(x => x.classList.toggle("on", x === btn));
    });
    stopeSvg.addEventListener("click", e => {
      const g = e.target.closest("[data-b]");
      if (g) { sv.sel = +g.dataset.b; sv.follow = false; }
    });
    // Jump the selected stope to the middle of any step of its life, and hold there.
    document.querySelectorAll("#stopeView [data-ph]").forEach(el => el.onclick = () => {
      const i = +el.dataset.ph, b = SV.blocks[sv.sel];
      const before = SV.phases.slice(0, i).reduce((a, p) => a + p[1], 0);
      sv.day = Math.min(b[5] + before + SV.phases[i][1] / 2, SV.total - 0.01);
      sv.follow = false;
      setPlaying(false);
    });
    requestAnimationFrame(svLoop);
  }

  // Moving a slider reloads this frame. Save where everything was so the day and the trucks carry on.
  // Reset to baseline bumps the number on the key, so the saved day is left behind and the scene starts fresh.
  const KEY = "mine-explainer-scene-$reset";
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) || "null");
    if (saved) {
      clk.h = saved.h; clk.sec = saved.sec; setDayPlaying(saved.playing);
      clock.querySelectorAll(".sp button").forEach(x => x.classList.toggle("on", +x.dataset.sec === clk.sec));
      mineSvg.setCurrentTime(saved.svgT);
      if (SV.blocks.length) {
        sv.day = saved.sv.day % SV.total; sv.speed = saved.sv.speed; sv.follow = saved.sv.follow;
        if (saved.sv.sel < SV.blocks.length) sv.sel = saved.sv.sel;
        if (!saved.sv.playing) byId("sv-pp").click();
        document.querySelectorAll(".sv-speeds button").forEach(x => x.classList.toggle("on", +x.dataset.s === sv.speed));
      }
      if (saved.view) switchView(saved.view);
      if (saved.math) { mathOpen = true; show(ORDER[idx]); }
      card.style.display = saved.cardClosed ? "none" : "";
      document.getElementById("mineView").classList.toggle("showclock", !!saved.clock);
      dayTick();
    }
  } catch (e) { sessionStorage.removeItem(KEY); }
  // A fix just made pops up once, where it lands in the mine. Moving a slider redraws the frame, so
  // remember which fix was shown.
  if (DATA.event && sessionStorage.getItem(KEY + "-fix") !== String(DATA.event.n)) {
    sessionStorage.setItem(KEY + "-fix", String(DATA.event.n));
    if (document.getElementById("mineView").style.display !== "none") {
      pop(DATA.event, "fix"); holdUntil = performance.now() + 4000;
      document.querySelectorAll('.newring[data-new="' + DATA.event.what + '"]').forEach(x => x.classList.add("flash"));
    }
  }
  setInterval(() => { try { sessionStorage.setItem(KEY, JSON.stringify({
    h: clk.h, sec: clk.sec, playing: clk.playing, svgT: mineSvg.getCurrentTime(),
    math: mathOpen, cardClosed: card.style.display === "none",
    clock: document.getElementById("mineView").classList.contains("showclock"),
    view: document.getElementById("stopeView").style.display === "none" ? "mineView" : "stopeView",
    sv: { day: sv.day, speed: sv.speed, follow: sv.follow, sel: sv.sel, playing: sv.playing },
  })); } catch (e) {} }, 250);
  // Streamlit sizes this frame to fit the page, but it measures the page as at least as tall as the frame,
  // so the frame never gets shorter when the card closes. Tell it the mine's own height.
  function fit() {
    const h = Math.ceil(wrap.getBoundingClientRect().height);
    if (h > 0 && Math.abs(h - window.innerHeight) > 1) {
      window.parent.postMessage({ type: "streamlit:iframe:setSize", width: document.documentElement.clientWidth,
                                  height: h }, "*");
    }
  }
  if (window.ResizeObserver) new ResizeObserver(fit).observe(wrap);
  window.addEventListener("resize", fit);
</script>
""")


DAY_SECONDS = 90  # one 24-hour day plays in this many seconds at normal speed

# After a fix, a pop-up says what changed, placed where it happens in the drawing (1200 x 640 units).
# The second text is for adding several at once, from the hint.
FIX_NOTES = {
    "stages.hauling.truck_count": (285, 300, "&#128666; New truck on the ramp", "&#128666; {n} new trucks on the ramp"),
    "stages.hauling.payload_fill": (470, 470, "&#128230; Trucks leave the loader fuller", None),
    "stages.hauling.cycle_min": (285, 300, "&#9201;&#65039; Quicker round trips up the ramp", None),
    "stages.hauling.availability": (135, 425, "&#128295; Fewer trucks off in the workshop", None),
    "stages.loading.loader_count": (585, 470, "&#128668; New loader at the stopes", "&#128668; {n} new loaders at the stopes"),
    "stages.stoping.active_stopes": (695, 330, "&#128165; One more stope being mined", "&#128165; {n} more stopes being mined"),
    "stages.stoping.dilution": (695, 330, "&#129704; Cleaner blasts, less waste rock", None),
    "stages.stoping.cure_days": (695, 330, "&#9203; Paste sets faster", None),
    "stages.development.rate_m_per_day": (390, 555, "&#9935;&#65039; Tunnels advance faster", None),
    "stages.hoisting.rated_tph": (862, 200, "&#127959;&#65039; Faster hoist", None),
    "stages.hoisting.availability": (862, 200, "&#128295; Hoist runs more of the day", None),
    "stages.milling.rated_tph": (1060, 150, "&#9881;&#65039; Bigger mill", None),
    "stages.milling.availability": (1060, 150, "&#128295; Mill runs more of the day", None),
    "stages.milling.recovery": (1060, 150, "&#129689; More gold recovered", None),
    "time.shift_change_hours": (400, 225, "&#128338; Quicker shift change", None),
}


def _fix_note(event: dict | None) -> dict | None:
    if not event or event["path"] not in FIX_NOTES:
        return None
    x, y, one, many = FIX_NOTES[event["path"]]
    n = round(abs(event["steps"]))
    what = event["path"].split(".")[-1] if event["steps"] > 0 else None
    return {"n": event["n"], "x": x, "y": y, "what": what, "text": many.format(n=n) if many and n > 1 else one}


CHIPS = {"development": "Development", "stoping": "Stoping", "hauling": "Hauling", "hoisting": "Hoisting",
         "milling": "Milling"}


def _strip(bottleneck: str) -> str:
    # Stands in for the stage labels on a phone.
    chips = "".join(f'<button class="chip{" bottleneck" if key == bottleneck else ""}" data-key="{key}">'
                    f'{CHIPS[key]}</button>' for key in ORDER)
    return f'<div class="strip">{chips}</div>'


def _day(profile: MineProfile) -> dict:
    # Two 12-hour shifts from 06:00. Each loses half the daily shift change at its start,
    # half the meal break in the middle and half the blasting time at its end.
    t = profile.time
    sc, meal, blast = (t.shift_change_hours.value / 2, t.meal_break_hours.value / 2,
                       t.blast_clearance_hours.value / 2)
    events = []
    for start in (0, 12):
        events += [
            {"from": start, "to": start + sc, "label": "Shift change: crews travel underground and hand over. Machines sit idle"},
            {"from": start + 6 - meal / 2, "to": start + 6 + meal / 2, "label": "Meal break"},
            {"from": start + 12 - blast, "to": start + 12,
             "label": "Central blast: everyone out of the mine until the air clears"},
        ]
    return {"seconds": DAY_SECONDS, "events": [e for e in events if e["to"] > e["from"]]}


# Where each stage's backlog shows up in the drawing, and what it looks like there.
BACKLOG = {
    "development": (390, 555, "&#9935;&#65039; New ore isn't being opened fast enough"),
    "stoping": (700, 520, "&#128165; Loaders waiting for blasted ore"),
    "hauling": (285, 300, "&#128666; Every truck is busy. Broken ore waits at the stopes"),
    "hoisting": (850, 300, "&#127959;&#65039; Ore queuing for the hoist"),
    "milling": (1080, 175, "&#9881;&#65039; Stockpile growing. The mill can't keep up"),
}


def _notes(profile: MineProfile, r: Results, down: int) -> dict:
    """Pop-up notifications, each placed where it happens in the drawing (1200 x 640 units)."""
    x, y, text = BACKLOG[r.bottleneck]
    if r.bottleneck == "stoping" and r.mucking.limited_by == "loaders":
        text = "&#128165; Blasted ore waiting for loaders"
    if not profile.stages.hauling.truck_count.value:
        text = "&#128666; No trucks yet. Broken ore waits at the stopes"
    cycle = [{"x": x, "y": y, "text": text}]
    if down > 0:
        cycle.append({"x": 135, "y": 425, "text": f"&#128295; {down} truck{'s' if down > 1 else ''} in for repair"})
    events = {
        "Shift change": {"x": 400, "y": 225, "text": "&#128119; Shift change. Crews heading underground"},
        "Meal break": {"x": 400, "y": 225, "text": "&#127869;&#65039; Meal break. Machines idle"},
        "Central blast": {"x": 600, "y": 262,
                          "text": "&#128165; Central blast: tunnel faces and stopes fire together. Everyone is out of the mine"},
    }
    return {"cycle": cycle, "events": events}


def _tips(profile: MineProfile, r: Results, down: int) -> list[list[str]]:
    """Hover text for parts of the drawing. Most specific first: the first match wins."""
    s = profile.stages
    busy = {x.key: x.utilization for x in r.stages}
    trucks = int(s.hauling.truck_count.value)
    return [
        [".truck", f"Haul truck: {s.hauling.payload_rated_t.value:.0f} t rated, loaded to "
                   f"{s.hauling.payload_fill.value:.0%}. A round trip takes about {s.hauling.cycle_min.value:g} min, "
                   f"and it gets longer every year as the mine goes deeper."],
        [".truck-parked", "Truck waiting its turn at the loader."],
        ["[data-show=hauling]", f"Workshop: {down} of {trucks} trucks are out for repairs or service at any "
                                f"moment ({s.hauling.availability.value:.0%} uptime)."],
        ["[data-stage=stoping]", f"Loader filling a truck, {s.loading.bucket_rated_t.value:.0f} t per bucket. "
                                 f"{s.loading.loader_count.value:.0f} loaders share all the stopes."],
        ["#g-stoping", f"Stopes: {r.mucking.stopes_working:.0f} of "
                       f"{s.stoping.active_stopes.value:.0f} working, {s.stoping.stope_tonnes.value:,.0f} t of ore each."],
        ["#g-development", f"Development: driving {r.development_required_m:.0f} m of tunnel a day, as much as "
                           f"the ore being mined needs. Crews could do {s.development.rate_m_per_day.value:.0f}. "
                           f"Its waste rock rides the same trucks as the ore."],
        [".conveyor", "Conveyor: carries the ore the hoist brings up from the shaft into the mill. "
                      "The moving dashes are ore on the belt."],
        ["#g-hoisting", f"Shaft and hoist: lifts {s.hoisting.rated_tph.value:.0f} t/h when running, "
                        f"{busy['hoisting']:.0%} busy."],
        ["#g-milling", f"Mill: {s.milling.rated_tph.value:.0f} t/h, {busy['milling']:.0%} busy. "
                       f"Recovers {s.milling.recovery.value:.0%} of the gold."],
        ["#g-hauling", f"Ramp: {trucks} trucks carry ore and waste up to the shaft. {busy['hauling']:.0%} busy."],
    ]


def spare(res, through: float) -> str:
    """One measure for every stage: how much more ore it could handle than is getting through."""
    if through <= 0:
        return "no ore moving"
    extra = res.ore_limit_t / through - 1
    # Past 200% the exact figure stops meaning much: the stage is sized for a bigger mine.
    if extra > 2:
        return "lots of spare room"
    return "at the limit" if extra < 0.005 else f"{extra:.0%} spare"


def stage_status(key: str, res, profile: MineProfile, short: bool = False, working: float = 0.0) -> str:
    """How a stage is doing, in the words someone at the mine would use."""
    if key == "development":
        if res.utilization <= 0:
            return "no ore moving"
        return "at the limit" if res.utilization >= 0.999 else f"{1 / res.utilization - 1:.0%} ahead"
    if key == "stoping":
        active = profile.stages.stoping.active_stopes.value
        count = f"{working:.0f} of {active:.0f} stopes"
        return count if short else count + " working"
    return f"{res.utilization:.0%} busy"


CARD_FX = {
    "development": ["Ore that development opens up", "Waste rock from development"],
    "stoping": ["What the stopes allow", "What the loaders allow"],
    "hauling": ["What the trucks allow"],
    "hoisting": ["What the hoist allows"],
    "milling": ["What the mill allows"],
}


def _card_formulas(profile: MineProfile, r: Results) -> dict:
    by_title = {f.title: f for f in formulas(profile, r)}
    return {k: [(by_title[t], LEVER_PATHS) for t in titles] for k, titles in CARD_FX.items()}


def _fx(item) -> str:
    f, levers = item
    chips = []
    for part in f.parts:
        if isinstance(part, str):
            chips.append(f'<span class="op">{part}</span>')
        else:
            cls = "lv" if part.path in levers else ("dv" if part.path is None else "as")
            chips.append(f'<span class="c {cls}"><small>{part.label}</small>{part.text}</span>')
    return (f'<div class="fx"><div class="fxt">{f.title}</div>{"".join(chips)}'
            f'<span class="op">=</span><b>{f.result}</b></div>')


def _t(x: float) -> str:
    # Unrounded, so the card matches the formula underneath it to the tonne.
    return f"{x:,.0f} t/day"


def scene_html(profile: MineProfile, r: Results, reset: int = 0, event: dict | None = None) -> str:
    s = profile.stages
    by_key = {st.key: st for st in r.stages}
    m = r.mucking
    passes = math.ceil(s.hauling.payload_rated_t.value * s.hauling.payload_fill.value
                       / (s.loading.bucket_rated_t.value * s.loading.bucket_fill.value))
    trucks = int(s.hauling.truck_count.value)
    down = round(trucks * (1 - s.hauling.availability.value))
    available = trucks - down
    moving = min(available, math.ceil(available * by_key["hauling"].utilization - 1e-9))
    stages = {}
    card_fx = _card_formulas(profile, r)
    explain = {"hauling": EXPLAIN["hauling"] + " Round trips get longer every year as the mine goes deeper."}
    if r.bottleneck == "hauling" and s.hauling.payload_fill.value < 0.95:
        # Short trucks leave the loaders time to spare, so a part-full truck is a choice, not a squeeze.
        explain["hauling"] += (f" Trucks are the limit, so loaders have time to fill them. Loading past "
                               f"{s.hauling.payload_fill.value:.0%} is more ore on the same fleet.")
    for key in ORDER:
        stage = getattr(s, key)
        res = by_key[key]
        # In tonnes of ore, like the formulas. Hauling and hoisting also carry waste rock, which the
        # formula takes out, so showing their total tonnes made the card and formula disagree.
        flow = ("Ore moving / can move", f"{min(r.ore_milled_t, res.ore_limit_t):,.0f} / {_t(res.ore_limit_t)}")
        if key == "development":
            rows = [("Opens ore for", _t(res.capacity_t)), ("Mine is using", _t(res.load_t)),
                    ("Tunnel driven", f"{r.development_required_m:.0f} of {s.development.rate_m_per_day.value:.0f} m/day")]
        elif key == "stoping":
            rows = [("Stopes working", f"{m.stopes_working:.0f} of "
                                       f"{s.stoping.active_stopes.value:.0f}"),
                    ("Loaders free for ore", f"{m.on_ore:.1f} of {m.loaders:.0f}")]
        elif key == "hauling":
            rows = [flow, ("Trucks", f"{moving} hauling, {available - moving} waiting, {down} in repair"
                           if trucks else "none yet")]
        elif key == "milling":
            rows = [flow, ("Gold per year", f"{r.oz_per_year:,.0f} oz")]
        elif key == "hoisting":
            rows = [flow, ("Hoist", f"{s.hoisting.rated_tph.value:.0f} t/h, {s.hoisting.availability.value:.0%} uptime")]
        else:
            rows = [flow]
        util, tag = round(res.utilization * 100), stage_status(key, res, profile, working=m.stopes_working).upper()
        fx = "".join(_fx(f) for f in card_fx[key])
        stages[key] = {
            "label": stage.label, "explain": explain.get(key, EXPLAIN[key]), "rows": rows, "util": util, "tag": tag,
            "owner": f"Owner: {stage.owner}", "systems": ", ".join(stage.data_systems), "fx": fx,
        }

    pills = []
    for i, key in enumerate(ORDER, 1):
        x, y = ANCHORS[key]
        cls = "pill bottleneck" if key == r.bottleneck else "pill"
        status = "no trucks yet" if key == "hauling" and not trucks else spare(by_key[key], r.ore_milled_t)
        text = f"{i}. " + stages[key]["label"] + " · " + status
        pills.append(f'<button class="{cls}" data-key="{key}" '
                     f'style="left:{x / 12:.2f}%;top:{y / 6.4:.2f}%">{text}</button>')

    bx, by = ANCHORS[r.bottleneck]
    # Busier stages animate faster, so the picture speeds up and slows down with the sliders.
    def speed(key, base):
        return f"{base / max(by_key[key].utilization, 0.2):.2f}"

    haul_s = haul_seconds(s.hauling.cycle_min.value)
    # A haul shorter than 20 minutes still animates like a 20 minute one, or the loaders would crawl next to it.
    per_min = haul_s / max(s.hauling.cycle_min.value, 20.0)
    n = max(1, passes)
    pass_s = max(LOAD_PASS_MIN * per_min, MIN_PASS_S)
    loader_trip = s.loading.cycle_min.value * per_min
    loaders_short = m.limited_by == "loaders" and r.bottleneck == "stoping"
    # Trucks take turns between the loading points drawn, and each truck stops at its own one. A point
    # that gets c trucks a round trip sees one every round trip / c. When loaders are short the loader
    # trams every bucket from the drawpoint flat out. Otherwise it has time to keep its bay stocked.
    levels = 1 if moving <= 1 else len(LEVELS)
    plan, loading = [], []
    for j in range(levels):
        ranks = list(range(j, moving, levels))
        if not ranks:
            continue
        period = haul_s / len(ranks)
        p_s = min(pass_s, 0.45 * period / n)
        trip = period / n if loaders_short else min(loader_trip, max((period - n * p_s) / n, 0.3))
        load_s = load_plan(period, p_s, trip, n)[1]
        first = j * haul_s / moving
        plan += [(j, first + r * period - haul_s, load_s / haul_s) for r in range(len(ranks))]
        loading.append(_loading_point(LEVELS[j], period, first - period, p_s, trip, n,
                                      s.hauling.payload_fill.value, detail=j == 0))
    if not plan:
        loading.append(f'<g class="stage" data-stage="stoping">'
                       f'<rect x="{BAY_X - 16}" y="504" width="32" height="20" rx="3" fill="#cfd6de"/>'
                       f'<ellipse cx="{BAY_X}" cy="518" rx="13" ry="7" fill="#b8963d"/>'
                       f'<ellipse cx="614" cy="500" rx="14" ry="7" fill="#b8963d"/>'
                       f'<g transform="translate({POINT_X},500)">{_loader_shape()}</g></g>')
    loading.append(_spare_trucks(available - moving, loaders_short, r.bottleneck))
    flowing = r.ore_milled_t > 0
    svg = SVG.substitute(
        trucks=_trucks(plan, haul_s, s.hauling.payload_fill.value, trucks),
        stopes=_stoping_area(int(s.stoping.active_stopes.value),
                             r.mucking.stopes_working, r.bottleneck,
                             r.mucking.limited_by == "loaders",
                             max(0, int(s.loading.loader_count.value) - max(1, len({j for j, _, _ in plan})))),
        bx=bx, by=by,
        hoist_anim=(f'<animate attributeName="y" values="300;55;300" dur="{speed("hoisting", 6.0)}s" '
                    'repeatCount="indefinite"/>') if flowing else "",
        belt_anim=('<animate attributeName="stroke-dashoffset" values="22;0" dur="1s" repeatCount="indefinite"/>'
                   if flowing else ""),
        mill_anim=(f'<animateTransform attributeName="transform" type="rotate" values="0;360" '
                   f'dur="{speed("milling", 2.5)}s" repeatCount="indefinite"/>') if flowing else "",
        loading="".join(loading),
        workshop=_workshop(down, int(s.hauling.truck_count.value), s.hauling.availability.value),
    )
    stope_html, stope_data = stope_view(profile, r)
    bs = dev_blast_start(profile)
    return PAGE.substitute(
        reset=reset, svg=svg, development=_development(bs) + _stope_blasts(bs), pills="\n".join(pills), stopeview=stope_html,
        strip=_strip(r.bottleneck),
        stopetag='<span class="tabtag"></span>' if r.bottleneck == "stoping" else "", stopedata=json.dumps(stope_data),
        data=json.dumps({"stages": stages, "bottleneck": r.bottleneck, "day": _day(profile),
                         "tips": _tips(profile, r, down), "devSeconds": DEV_SECONDS,
                         "notes": _notes(profile, r, down), "event": _fix_note(event), 
                         "gold": {"ozDay": r.oz_recovered_per_day, "price": profile.market.gold_price_per_oz.value}}),
        order=json.dumps(ORDER),
    )
