import math
from dataclasses import dataclass
from itertools import pairwise

from mine_explainer.context import MineProfile
from mine_explainer.engine import Results
from mine_explainer.svgkit import bubble, times, window, windows

ROWS = 3
ROW_Y = [118, 262, 406]
CELL_H, X0, GRID_W = 112, 40, 760
DAYS_PER_SECOND = 5
SHADOW = "sv-shadow"
DEVELOPED_SHARE_AT_START = 0.5  # real mines keep tunnels well ahead of stoping
# A stope is fired in a few rounds, each mucked out before the next. Stopes differ, so the count varies.
ROUND_PATTERN = (3, 2, 4, 3, 2, 3, 4)
PHASE_LABEL = {"Muck": "Blast + muck"}

PHASE_STYLE = {
    "Drill": ("#e9d9a6", "Drill rigs"),
    "Muck": ("#c9a94f", "Explosives crew, then loaders (shared)"),
    "Scan": ("#2f80ed", "Survey scanner"),
    "Fill": ("#b8c5d2", "Paste plant"),
    "Cure": ("#8fa3b8", "Nothing but time"),
}


@dataclass
class Block:
    row: int
    col: int
    developed_at: float
    start: float = 0.0

    @property
    def rounds(self) -> int:
        return ROUND_PATTERN[(self.row * 5 + self.col * 3) % len(ROUND_PATTERN)]

    @property
    def primary(self) -> bool:
        return self.col % 2 == 0


@dataclass
class Layout:
    cols: int

    @property
    def pitch(self) -> float:
        return GRID_W / self.cols

    @property
    def cell_w(self) -> float:
        return self.pitch - 6

    def x(self, col: int) -> float:
        return X0 + col * self.pitch


@dataclass
class Pace:
    stoping_days: float
    development_days: float
    needed_days: float


def phases(profile: MineProfile, muck_days: float | None = None) -> list[tuple[str, float]]:
    # Same total as the engine's stope cycle: the scan day comes out of mucking, the first blast out of
    # drilling. "Muck" covers every blast round and the mucking between them.
    # Pass the engine's mucking time when too few loaders stretch it past the profile's minimum.
    st = profile.stages.stoping
    muck = muck_days if muck_days is not None else st.muck_days.value
    return [
        ("Drill", max(st.drill_blast_days.value - 1, 1)),
        ("Muck", 1 + max(round(muck) - 1, 1)),
        ("Scan", 1),
        ("Fill", st.backfill_days.value),
        ("Cure", st.cure_days.value),
    ]


def pace(profile: MineProfile, results: Results) -> Pace:
    st, dev = profile.stages.stoping, profile.stages.development
    cycle = sum(d for _, d in phases(profile, results.mucking.days))
    m_per_stope = dev.required_m_per_kt_ore.value * st.stope_tonnes.value / 1000
    return Pace(
        stoping_days=cycle / st.active_stopes.value,
        development_days=m_per_stope / dev.rate_m_per_day.value,
        needed_days=st.stope_tonnes.value / results.ore_mined_t,
    )


def layout_for(profile: MineProfile) -> Layout:
    # Show enough of the mine that the window never runs out of blocks before the sequence settles,
    # and no more, so a small mine reads as a small grid.
    active = profile.stages.stoping.active_stopes.value
    cols = min(16, max(4, math.ceil(2 * active / ROWS)))
    return Layout(cols + cols % 2)


def schedule(profile: MineProfile, results: Results,
             layout: Layout | None = None) -> tuple[list[Block], list[tuple[float, float, str]]]:
    """Start a stope each time the mine needs more ore. A block must be developed first, and a
    secondary must wait until both neighbors are mined and their paste has cured.
    Returns the blocks and any gaps where the next stope had to wait, with the reason."""
    layout = layout or layout_for(profile)
    p = pace(profile, results)
    cycle = sum(d for _, d in phases(profile, results.mucking.days))
    cap = int(profile.stages.stoping.active_stopes.value)
    head_start = max(3, round(layout.cols * DEVELOPED_SHARE_AT_START)) * ROWS

    # Development advances along the level, so blocks open column by column.
    order = [(r, c) for c in range(layout.cols) for r in range(ROWS)]
    blocks = {rc: Block(*rc, developed_at=max(0, k - head_start + 1) * p.development_days)
              for k, rc in enumerate(order)}
    pending = list(order)
    started: dict[tuple[int, int], float] = {}
    waits = []
    t = 0.0

    def cured_at(rc):
        r, c = rc
        if c % 2 == 0:
            return 0.0
        neighbors = [(r, n) for n in (c - 1, c + 1) if 0 <= n < layout.cols]
        if any(nb not in started for nb in neighbors):
            return math.inf
        return max(started[nb] + cycle for nb in neighbors)

    while pending:
        running = [s for s in started.values() if s <= t < s + cycle]
        if len(running) >= cap:
            t = min(s + cycle for s in running)
            continue
        ready = [rc for rc in pending if blocks[rc].developed_at <= t and cured_at(rc) <= t]
        if not ready:
            options = [(max(blocks[rc].developed_at, cured_at(rc)), rc) for rc in pending]
            next_t, rc = min(options)
            if math.isinf(next_t):
                t += p.needed_days
                continue
            reason = "development" if blocks[rc].developed_at >= cured_at(rc) else "paste"
            # Waits after the last primary starts are just the edge of the drawing, not the mine.
            if any(c % 2 == 0 for _, c in pending):
                waits.append((t, next_t, reason))
            t = next_t
            continue
        # Mine secondaries as soon as they're free so the sequence stays compact.
        rc = min(ready, key=lambda x: (x[1] % 2 == 0, order.index(x)))
        started[rc] = t
        blocks[rc].start = t
        pending.remove(rc)
        t += p.needed_days

    return list(blocks.values()), waits


def round_starts(b: Block, ph: list[tuple[str, float]]) -> list[float]:
    """Days this stope fires a blast round: evenly spread across its blast-and-muck phase."""
    first = b.start + ph[0][1]
    return [first + k * ph[1][1] / b.rounds for k in range(b.rounds)]


def loader_turns(blocks: list[Block], ph: list[tuple[str, float]], crews: int) -> list[list[tuple[float, float]]]:
    """When each stope has a loader. Loaders work the stopes with broken ore oldest first, and the rest
    wait their turn, so the drawing never shows more loaders than the mine has free for ore."""
    wins = [(b.start + ph[0][1], b.start + ph[0][1] + ph[1][1]) for b in blocks]
    edges = sorted({t for w in wins for t in w})
    turns: list[list[tuple[float, float]]] = [[] for _ in blocks]
    for a, z in pairwise(edges):
        waiting = sorted((i for i, (s, e) in enumerate(wins) if s <= a and e >= z), key=lambda i: wins[i][0])
        for i in waiting[:crews]:
            if turns[i] and abs(turns[i][-1][1] - a) < 1e-9:
                turns[i][-1] = (turns[i][-1][0], z)
            else:
                turns[i].append((a, z))
    return turns


def _gaps(spans, a: float, z: float):
    out, at = [], a
    for s, e in spans:
        if s > at + 1e-9:
            out.append((at, s))
        at = max(at, e)
    if z > at + 1e-9:
        out.append((at, z))
    return out


def _cell(i: int, b: Block, lay: Layout, ph: list[tuple[str, float]], total: float, loop: float,
          turns: list[tuple[float, float]]) -> str:
    x, y, w = lay.x(b.col), ROW_Y[b.row], lay.cell_w
    edges = [b.start]
    for _, d in ph:
        edges.append(edges[-1] + d)
    f = [e / total for e in edges]
    drill_end, muck_end, scan_end, fill_end, cure_end = f[1:]
    cid = f"{b.row}_{b.col}"
    dev_end = b.developed_at / total
    fired = [r / total for r in round_starts(b, ph)]
    flash = 1 / total  # each round's flash and "Blast" label last about a day

    # Rounds are fired across the stope one slice at a time. Broken ore sits in the fired slices until the
    # loaders pull it out, so the empty part trails the fired part.
    def label(text, a, z):
        return (f'<text x="{x + w / 2:.1f}" y="{y + CELL_H / 2 + 4}" class="lbl" style="font-weight:600" '
                f'opacity="0">{text}{window(a, z, loop)}</text>')

    labels = [label(n, f[k], f[k + 1]) for k, (n, _) in enumerate(ph) if n != "Muck"]
    for k, t in enumerate(fired):
        nxt = fired[k + 1] if k + 1 < len(fired) else muck_end
        labels += [label("Blast", t, min(t + flash, nxt)), label("Muck", min(t + flash, nxt), nxt)]
    flashes = "".join(
        f'<circle cx="{x + w * (k + 0.5) / b.rounds:.1f}" cy="{y + CELL_H / 2}" r="{min(22, w / 2):.0f}" '
        f'fill="#ffd166" opacity="0"><animate attributeName="opacity" values="0;0;1;0;0" '
        f'keyTimes="{times([0, t, t + flash / 4, t + flash, 1])}" dur="{loop:.2f}s" repeatCount="indefinite"/></circle>'
        for k, t in enumerate(fired))
    broken = ";".join(f"{w * k / b.rounds:.1f}" for k in range(b.rounds + 1))

    def clip(cid_, attr, values, kt, mode=""):
        return (f'<clipPath id="{cid_}"><rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="{CELL_H}">'
                f'<animate attributeName="{attr}" values="{values}" keyTimes="{times(kt)}" dur="{loop:.2f}s" '
                f'{mode}repeatCount="indefinite"/></rect></clipPath>')

    rect = f'x="{x:.1f}" y="{y}" width="{w:.1f}" height="{CELL_H}"'
    on = [(a / total, z / total) for a, z in turns]
    undeveloped = ""
    if dev_end > 0:
        undeveloped = f"""
    <rect {rect} fill="#d3d9e0" stroke="#aab4bf" stroke-dasharray="4 3">{window(0, dev_end, loop)}</rect>"""
    return f"""
  <g data-b="{i}" style="cursor:pointer">
    {clip("svb" + cid, "width", broken, [0] + fired, 'calcMode="discrete" ')}
    {clip("svv" + cid, "width", f"0;0;{w:.1f};{w:.1f}", [0, drill_end, muck_end, 1])}
    {clip("svr" + cid, "y", f"{y + CELL_H};{y + CELL_H};{y};{y}", [0, scan_end, fill_end, 1])}
    <rect {rect} fill="#f1e3b8" stroke="#c9b98a">{window(0, muck_end, loop)}</rect>
    <rect {rect} fill="url(#sv-drill)" opacity="0">{window(f[0], muck_end, loop)}</rect>
    <rect {rect} fill="url(#sv-rubble)" clip-path="url(#svb{cid})" opacity="0">{window(drill_end, muck_end, loop)}</rect>
    <rect {rect} fill="#dde3e9" stroke="#9aa7b4" clip-path="url(#svv{cid})" opacity="0">{window(drill_end, 1, loop)}</rect>
    <rect {rect} fill="#cfe0f8" stroke="#2f80ed" stroke-width="1.5" stroke-dasharray="4 3" opacity="0">{window(muck_end, scan_end, loop)}</rect>
    <rect {rect} fill="#b8c5d2" clip-path="url(#svr{cid})" opacity="0">{window(scan_end, 1, loop)}</rect>
    <rect {rect} fill="url(#sv-hatch)" opacity="0">{window(fill_end, cure_end, loop)}</rect>
    {undeveloped}
    {flashes}
    <text x="{x + w / 2:.1f}" y="{y + CELL_H - 6}" style="font-size:8.5px;font-weight:600;fill:#8a6700;text-anchor:middle"
          opacity="0">no loader{windows(_gaps(on, drill_end, muck_end), loop)}</text>
    <g opacity="0">{windows(on, loop)}
      <g transform="translate({x + w / 2 - 8:.1f},{y + CELL_H + 4})">
        <animateTransform attributeName="transform" type="translate" additive="sum" values="0,0;7,0;0,0" dur="1.4s" repeatCount="indefinite"/>
        <path d="M-7,-1 L0,-1 L0,5 L-8,5 Z" fill="#c9a94f" stroke="#b98900" stroke-width="1"/>
        <rect x="0" y="0" width="17" height="6" rx="1.5" fill="#f2b705"/>
        <rect x="10" y="-4" width="6" height="4" rx="1" fill="#b98900"/>
        <circle cx="4" cy="7" r="2.2" fill="#33414f"/><circle cx="14" cy="7" r="2.2" fill="#33414f"/>
      </g>
    </g>
    <text x="{x + w / 2:.1f}" y="{y + CELL_H / 2 + 5}" style="font-size:16px;fill:#5b6876;text-anchor:middle" opacity="0">&#10003;{window(cure_end, 1, loop)}</text>
    <text x="{x + 5:.1f}" y="{y + 13}" style="font-size:9px;font-weight:700;fill:#8a7a4a">{"P" if b.primary else "S"}</text>
    {"".join(labels)}
  </g>"""


def _svg(profile: MineProfile, ph, lay: Layout, blocks, waits, total: float, loop: float, turns) -> str:
    cells = "".join(_cell(i, b, lay, ph, total, loop, turns[i]) for i, b in enumerate(blocks))
    # The grid is a stretch of the ore body, not the stopes being worked, so say both numbers.
    planned, active = len(blocks), profile.stages.stoping.active_stopes.value
    right = lay.x(lay.cols - 1) + lay.cell_w + 6
    drives = "".join(
        f'<line x1="{X0 - 6}" y1="{y - 5}" x2="{right:.0f}" y2="{y - 5}" stroke="#cfd6de" stroke-width="5"/>'
        f'<line x1="{X0 - 6}" y1="{y + CELL_H + 6}" x2="{right:.0f}" y2="{y + CELL_H + 6}" stroke="#cfd6de" stroke-width="5"/>'
        for y in ROW_Y)

    def frac(day):
        return day / total

    by_start = sorted(blocks, key=lambda b: b.start)
    first = by_start[0]
    cx = lambda b: lay.x(b.col) + lay.cell_w / 2
    edges = [first.start]
    for _, d in ph:
        edges.append(edges[-1] + d)
    bubbles = [
        bubble(cx(first) + 120, ROW_Y[first.row] + CELL_H - 6, "pause", "Mucking shares the loaders with every other stope",
               frac(edges[1] + 1), frac(edges[1] + 1) + 0.07, loop, shadow=SHADOW),
        bubble(cx(first) + 60, ROW_Y[first.row] + 20, "clock", "Filling waits on the paste plant",
               frac(edges[3]), frac(edges[3]) + 0.06, loop, shadow=SHADOW),
    ]
    secondary = next((b for b in by_start if not b.primary), None)
    if secondary:
        bubbles.append(bubble(cx(secondary), ROW_Y[secondary.row] + 20, "check", "Neighbors cured, clear to mine",
                              frac(secondary.start), frac(secondary.start) + 0.07, loop, shadow=SHADOW))
    shown = set()
    for a, b, reason in waits:
        if reason in shown or b - a < 2:
            continue
        shown.add(reason)
        text = ("Next stope waits on development" if reason == "development"
                else "Next stope waits on neighbors' paste")
        bubbles.append(bubble(560, 128, "pause", text, frac(a), max(frac(b), frac(a) + 0.06), loop, shadow=SHADOW))

    swatches = [("No tunnel", 'fill="#d3d9e0" stroke="#aab4bf" stroke-dasharray="2 2"'),
                ("Not started", 'fill="#f1e3b8"'), ("Drill", 'fill="url(#sv-drill)"'),
                ("Blast + muck", 'fill="url(#sv-rubble)"'), ("Scan", 'fill="#cfe0f8" stroke="#2f80ed" stroke-dasharray="2 2"'),
                ("Fill", 'fill="#b8c5d2"'), ("Cure", 'fill="url(#sv-hatch)"'), ("Done &#10003;", 'fill="#b8c5d2"'),
                ("Loader", 'fill="#f2b705" y="539" height="7"')]
    legend = "".join(
        f'<rect x="{40 + i * 88 + (14 if i > 3 else 0)}" {attrs if name.startswith("Loader") else 'y="535" height="14" ' + attrs} width="14" rx="2"/>'
        f'<text x="{60 + i * 88 + (14 if i > 3 else 0)}" y="546" style="font-size:11px;fill:#4a5866">{name}</text>'
        for i, (name, attrs) in enumerate(swatches))

    return f"""
<svg class="sv-grid" viewBox="0 0 1200 640" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <pattern id="sv-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="8" height="8" fill="#c8d3de"/><line x1="0" y1="0" x2="0" y2="8" stroke="#aebdcc" stroke-width="3"/>
    </pattern>
    <pattern id="sv-rubble" width="12" height="12" patternUnits="userSpaceOnUse">
      <rect width="12" height="12" fill="#efe0b0"/>
      <circle cx="3" cy="4" r="2.2" fill="#c9a94f"/><circle cx="9" cy="9" r="2.6" fill="#b8963d"/>
    </pattern>
    <pattern id="sv-drill" width="10" height="120" patternUnits="userSpaceOnUse">
      <rect width="10" height="120" fill="#f1e3b8"/><line x1="5" y1="0" x2="5" y2="120" stroke="#a88a3a" stroke-dasharray="3 3"/>
    </pattern>
    <filter id="{SHADOW}" x="-20%" y="-20%" width="140%" height="160%">
      <feDropShadow dx="0" dy="2" stdDeviation="2.5" flood-color="#1b2a3a" flood-opacity="0.18"/>
    </filter>
  </defs>
  <rect width="1200" height="640" fill="#eef1f4"/>
  <text x="40" y="58" style="font-size:15px;font-weight:700;fill:#1b2a3a">Long section: looking at the ore body face-on</text>
  <!-- Filled in live as the days run, so the counts always match the blocks. -->
  <text id="sv-live" x="40" y="78" style="font-size:13px;fill:#1b2a3a">The mine plan allows up to {active:.0f} stopes to be mined at once.</text>
  <text x="40" y="96" style="font-size:11.5px;fill:#6b7785">Each block is one stope, <tspan style="font-weight:700;fill:#1b2a3a">{planned} stopes in this part of the ore body</tspan>. P is mined first, S waits for both neighbours. <tspan style="font-weight:700;fill:#2f80ed">Click a block to look inside.</tspan></text>
  {drives}
  {cells}
  <rect id="sv-nb0" fill="none" stroke="#f5a524" stroke-width="3" stroke-dasharray="6 3" rx="3" display="none"/>
  <rect id="sv-nb1" fill="none" stroke="#f5a524" stroke-width="3" stroke-dasharray="6 3" rx="3" display="none"/>
  <rect id="sv-sel" fill="none" stroke="#2f80ed" stroke-width="3.5" rx="3" display="none"/>
  {legend}
  {"".join(bubbles)}
</svg>"""


CLOSEUP = """
<svg class="sv-cu" viewBox="0 0 320 176" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <pattern id="cu-rubble" width="12" height="12" patternUnits="userSpaceOnUse">
      <rect width="12" height="12" fill="#efe0b0"/>
      <circle cx="3" cy="4" r="2.2" fill="#c9a94f"/><circle cx="9" cy="9" r="2.6" fill="#b8963d"/>
    </pattern>
    <pattern id="cu-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="8" height="8" fill="#c8d3de"/><line x1="0" y1="0" x2="0" y2="8" stroke="#aebdcc" stroke-width="3"/>
    </pattern>
  </defs>
  <rect width="320" height="176" rx="8" fill="#dfe4ea"/>
  <rect id="cu-l" x="66" y="30" width="60" height="116" stroke="#9aa7b4"/>
  <rect id="cu-r" x="194" y="30" width="60" height="116" stroke="#9aa7b4"/>
  <rect id="cu-ore" x="130" y="30" width="60" height="116" fill="#f1e3b8"/>
  <rect id="cu-void" x="130" y="30" width="60" height="116" fill="#c3cbd4"/>
  <rect id="cu-rub" x="130" y="30" width="60" height="116" fill="url(#cu-rubble)"/>
  <rect id="cu-paste" x="130" y="146" width="60" height="0" fill="#b8c5d2"/>
  <rect id="cu-cure" x="130" y="30" width="60" height="116" fill="url(#cu-hatch)"/>
  <g id="cu-holes" stroke="#6b5418" stroke-width="1.8">
    <line x1="139" y1="30" x2="139" y2="30"/><line x1="151" y1="30" x2="151" y2="30"/>
    <line x1="163" y1="30" x2="163" y2="30"/><line x1="175" y1="30" x2="175" y2="30"/>
  </g>
  <path id="cu-scan" d="M130,30 L190,30 L199,66 L191,104 L190,146 L130,146 L125,92 Z" fill="#cfe0f8"
        stroke="#2f80ed" stroke-width="2" stroke-dasharray="5 3"/>
  <text id="cu-scanlbl" x="202" y="70" style="font-size:9px;fill:#2f80ed">overbreak</text>
  <circle id="cu-flash" cx="160" cy="88" r="30" fill="#ffd166"/>
  <rect id="cu-out" x="130" y="30" width="60" height="116" fill="none" stroke="#2f80ed" stroke-width="2"/>
  <rect id="cu-top" x="0" y="14" width="320" height="16" fill="#cfd6de"/>
  <rect id="cu-bot" x="0" y="146" width="320" height="16" fill="#cfd6de"/>
  <text x="8" y="25.5" style="font-size:9.5px;fill:#4a5866">Drill level</text>
  <text x="8" y="157.5" style="font-size:9.5px;fill:#4a5866">Mucking level</text>
  <g id="cu-rig">
    <line id="cu-rod" x1="0" y1="30" x2="0" y2="30" stroke="#4a5866" stroke-width="2.5" stroke-dasharray="4 2">
      <animate attributeName="stroke-dashoffset" values="0;6" dur="0.25s" repeatCount="indefinite"/>
    </line>
    <circle id="cu-bit" cx="0" cy="30" r="2.6" fill="#33414f"/>
    <rect x="-24" y="18" width="30" height="8" rx="2" fill="#f5a524"/>
    <rect x="-22" y="13" width="8" height="6" rx="1" fill="#a86f00"/>
    <rect x="-2.5" y="12" width="5" height="18" fill="#7d8a97"/>
    <circle cx="-18" cy="27" r="3" fill="#33414f"/><circle cx="1" cy="27" r="3" fill="#33414f"/>
    <text x="-9" y="10" style="font-size:8.5px;font-weight:700;fill:#a86f00;text-anchor:middle">Drill rig</text>
  </g>
  <line id="cu-pipe" x1="160" y1="14" x2="160" y2="146" stroke="#7d8a97" stroke-width="3"/>
  <g id="cu-ld">
    <path d="M-12,150 L-2,150 L-2,159 L-14,159 Z" fill="#c9a94f" stroke="#b98900" stroke-width="1.5"/>
    <rect x="-2" y="151" width="30" height="8" rx="2" fill="#f2b705"/>
    <rect x="16" y="146" width="9" height="6" rx="1" fill="#b98900"/>
    <circle cx="4" cy="160" r="3" fill="#33414f"/><circle cx="22" cy="160" r="3" fill="#33414f"/>
    <text x="12" y="144" style="font-size:8.5px;font-weight:700;fill:#8a6700;text-anchor:middle">Loader</text>
  </g>
  <g style="font-size:9px;font-weight:600;fill:#5b6876;text-anchor:middle;paint-order:stroke;stroke:#ffffff;stroke-width:3px">
    <text id="cu-nbl" x="96" y="42">Next stope</text>
    <text id="cu-nbr" x="224" y="42">Next stope</text>
    <text id="cu-lbl" x="160" y="132" style="font-size:10.5px;fill:#1b2a3a"></text>
    <text id="cu-pipelbl" x="166" y="10" style="text-anchor:start;fill:#4a5866">Paste pipe</text>
  </g>
  <text id="cu-msg" x="160" y="92" style="font-size:22px;fill:#5b6876;text-anchor:middle"></text>
</svg>"""


def _panel(profile: MineProfile, base: Results, p: Pace) -> str:
    ph = phases(profile, base.mucking.days)
    cycle = sum(d for _, d in ph)
    m = base.mucking

    bar = "".join(
        f'<div data-ph="{i}" style="flex:{d};background:{PHASE_STYLE[n][0]}" title="{PHASE_LABEL.get(n, n)}: {d:.0f} days"></div>'
        for i, (n, d) in enumerate(ph))
    steps = " &#183; ".join(f'<a data-ph="{i}">{PHASE_LABEL.get(n, n)} {d:.0f}</a>' for i, (n, d) in enumerate(ph))
    short = ""
    if m.days > m.min_days + 0.5:
        short = (f'<div class="sv-note" style="color:#e5484d">Short of loaders: only {m.on_ore:.1f} free for ore, '
                 f'so mucking takes <b>{m.days:.0f} days</b> instead of {m.min_days:.0f}.</div>')


    return f"""
<div class="sv-panel">
  <h3>Inside one stope{_status(base)}</h3>
  <div class="sv-who" id="sv-who"></div>
  {CLOSEUP}
  <div class="sv-what" id="sv-what"></div>
  <div class="sv-sub">One stope's life &#183; {cycle:.0f} days</div>
  <div class="sv-bar">{bar}<span id="sv-mark"></span></div>
  <div class="sv-note">{steps} days. <i>Click a step to jump to it.</i></div>
  {short}
  <div class="sv-sub">A new stope every {max(p.stoping_days, p.development_days, p.needed_days):.1f} days</div>
  <div class="sv-note">Set by <b>{_who(base)}</b>, the slowest of: stope crews {p.stoping_days:.1f} days, tunnels {p.development_days:.1f}, the rest of the mine {p.needed_days:.1f}.</div>
  {_sliders(profile, base, cycle)}
</div>"""


def _sliders(profile: MineProfile, base: Results, cycle: float) -> str:
    st, m = profile.stages.stoping, base.mucking
    n = st.active_stopes.value
    loaders = (f"too few, so mucking takes <b>{m.days:.0f} days</b>, not {m.min_days:.0f}."
               if m.days > m.min_days + 0.5 else f"enough for the fastest {m.min_days:.0f}-day muck.")
    return f"""
  <div class="sv-sub">Your sliders here</div>
  <div class="sv-note"><b>Stopes mined at once ({n:.0f}):</b> the most that can be busy at the same time. Each lives {cycle:.0f} days, so one can start every {cycle / n:.1f} days.</div>
  <div class="sv-note"><b>Loaders ({m.loaders:.0f}):</b> {loaders}</div>
  <div class="sv-note"><b>More inputs:</b> ore per stope, paste cure time, waste rock mixed in.</div>"""


def _status(base: Results) -> str:
    if base.bottleneck == "stoping":
        return ' <span class="sv-tag">BOTTLENECK</span>'
    label = next(s.label for s in base.stages if s.key == base.bottleneck)
    return f'<small class="sv-ok">Not the bottleneck today. {label} is.</small>'


def _who(base: Results) -> str:
    if base.bottleneck == "stoping":
        return "loaders" if base.mucking.limited_by == "loaders" else "the stopes themselves"
    return {"development": "development"}.get(base.bottleneck, base.bottleneck)


def _playbar(total: float, starts: list[float]) -> str:
    # Same card and buttons as the Whole mine clock, laid out wide so it fits under the grid.
    speeds = "".join(f'<button data-s="{v}"{" class=on" if v == DAYS_PER_SECOND else ""}>{n}</button>'
                     for n, v in (("Slow", 2), ("Normal", DAYS_PER_SECOND), ("Fast", 12)))
    ticks = "".join(f'<span class="sv-tick" style="left:{d / total * 100:.2f}%"></span>' for d in starts)
    return f"""
<div class="clock sv-clock" id="sv-clock" title="Each tick on the bar is a stope starting.">
  <div class="sv-crow">
    <span id="sv-day">&#128197; <b>Day 0</b></span>
    <div class="sv-barwrap">
      <div class="daybar sv-daybar" id="sv-bar">{ticks}<i id="sv-mark2"></i></div>
      <div class="dayleg"><span>Day 0</span><span>Day {total / 2:.0f}</span><span>Day {total:.0f}</span></div>
    </div>
  </div>
  <div class="sv-crow">
    <div class="daybtns"><button id="sv-pp">&#10074;&#10074;</button><button id="sv-back" title="Previous stope start">&#8249; Back</button><button id="sv-next" title="Next stope start">Next &#8250;</button><span class="sp sv-speeds">{speeds}</span></div>
    <div class="poured" id="sv-stats"></div>
  </div>
</div>"""


def _why(profile: MineProfile, base: Results) -> str:
    # The two things that can hold stoping back, side by side, so a player can read off which to fix.
    m = base.mucking
    top = max(m.loader_cap_t, m.cycle_cap_t) or 1
    cure = profile.stages.stoping.cure_days.value

    def bar(label: str, detail: str, t: float, color: str) -> str:
        return (f'<div style="margin-top:6px"><div style="display:flex;justify-content:space-between;gap:8px;'
                f'font-size:12px;color:#1b2a3a"><span><b>{label}</b> <span style="color:#6b7785">{detail}</span></span>'
                f'<b>{t:,.0f} t a day</b></div><div style="height:9px;background:#eef1f4;border-radius:5px">'
                f'<div style="height:9px;width:{t / top:.1%};background:{color};border-radius:5px"></div></div></div>')

    return ('<div class="sv-why" style="margin:48px 0 4px 2.5%;max-width:61%;background:#fff;border:1px solid #e3d9b3;'
            'border-radius:12px;padding:10px 14px;box-shadow:0 2px 10px rgba(20,30,50,0.10)">'
            '<div style="font-size:13px;font-weight:700;color:#1b2a3a">What can the stopes get through in a day?'
            ' <span style="font-weight:400;color:#6b7785">The shorter bar is what\'s holding them back.</span></div>'
            + bar("&#128668; Loaders", f"{m.loaders:.0f} digging", m.loader_cap_t, "#e0a800")
            + bar("&#9203; Paste", f"each stope waits {cure:.0f} days for it to set", m.cycle_cap_t, "#7d8a97")
            + '</div>')


def stope_view(profile: MineProfile, base: Results) -> tuple[str, dict]:
    if base.ore_mined_t <= 0:
        label = next(s.label for s in base.stages if s.key == base.bottleneck)
        why = ("the mine has <b>no trucks</b> to carry it" if not profile.stages.hauling.truck_count.value
               else f"<b>{label}</b> has no capacity")
        html = (f'<div style="padding:100px 24px;font-size:15px;color:#4a5866;text-align:center">'
                f'No ore is moving yet: {why}, so no stope can start.</div>')
        return html, {"blocks": [], "phases": [], "total": 1, "dps": DAYS_PER_SECOND}
    lay = layout_for(profile)
    blocks, waits = schedule(profile, base, lay)
    ph = phases(profile, base.mucking.days)
    cycle = sum(d for _, d in ph)
    total = max(b.start for b in blocks) + cycle + 8
    loop = total / DAYS_PER_SECOND
    p = pace(profile, base)
    m = base.mucking
    crews = max(1, math.ceil(m.loaders - m.on_development - 1e-9))
    turns = loader_turns(blocks, ph, crews)
    html = (_why(profile, base) + _svg(profile, ph, lay, blocks, waits, total, loop, turns) + _playbar(total, sorted(b.start for b in blocks)) + _panel(profile, base, p))
    data = {
        # row, col, x, y, width, start day, day its tunnel arrives, primary, blast rounds
        "blocks": [[b.row, b.col, round(lay.x(b.col), 1), ROW_Y[b.row], round(lay.cell_w, 1),
                    round(b.start, 3), round(b.developed_at, 3), b.primary, b.rounds] for b in blocks],
        "phases": [[n, d] for n, d in ph],
        "cellH": CELL_H,
        "cycle": cycle,
        "muckStart": ph[0][1],
        "muckDays": ph[1][1],
        "loadersOre": round(base.mucking.on_ore, 1),
        "crews": crews,
        "turns": [[[round(a, 2), round(z, 2)] for a, z in t] for t in turns],
        "dilution": round(profile.stages.stoping.dilution.value * 100),
        "tonnes": profile.stages.stoping.stope_tonnes.value,
        "active": profile.stages.stoping.active_stopes.value,
        "planned": len(blocks),
        "every": round(max(p.stoping_days, p.development_days, p.needed_days), 1),
        "who": _who(base),
        "total": total,
        "dps": DAYS_PER_SECOND,
    }
    return html, data
