def times(xs) -> str:
    return ";".join(f"{x:.4f}" for x in xs)


def window(start: float, end: float, dur: float, begin: float = 0, attr: str = "opacity") -> str:
    # Show an element only between two points of a looping cycle.
    if start <= 0:
        values, kt = "1;0", [0, end]
    elif end >= 1:
        values, kt = "0;1", [0, start]
    else:
        values, kt = "0;1;0", [0, start, end]
    return (f'<animate attributeName="{attr}" values="{values}" keyTimes="{times(kt)}" '
            f'calcMode="discrete" dur="{dur:.2f}s" begin="{begin:.2f}s" repeatCount="indefinite"/>')


ICONS = {"warn": ("#e5484d", "!"), "x": ("#e5484d", "&#10005;"), "check": ("#2fb170", "&#10003;"),
         "clock": ("#2f80ed", "&#9719;"), "pause": ("#2f80ed", "&#10074;&#10074;"), "gold": ("#e0a72e", "Au")}


def bubble(x: float, y: float, icon: str, text: str, start: float, end: float, dur: float,
           begin: float = 0, shadow: str = "shadow") -> str:
    # A callout that pops in at a moment in a looping cycle, points at (x, y), then disappears.
    color, glyph = ICONS[icon]
    w, h = 36 + 6.3 * len(text), 26
    # Pop in and out over fixed fractions of a second, whatever the loop length.
    pop = min(start + 0.2 / dur, end)
    settle = min(start + 0.35 / dur, end)
    hold = max(end - 0.2 / dur, settle)
    scale = {0.0: 0, start: 0, pop: 1.15, settle: 1, hold: 1, end: 0, 1.0: 0}
    kt = sorted(scale)
    values = ";".join(str(scale[t]) for t in kt)
    return f"""
    <g transform="translate({x:.0f},{y:.0f})"><g transform="scale(0)">
      <animateTransform attributeName="transform" type="scale" values="{values}" keyTimes="{times(kt)}"
                        dur="{dur:.2f}s" begin="{begin:.2f}s" repeatCount="indefinite"/>
      <path d="M{-w / 2:.0f},{-h - 8} h{w:.0f} v{h} h{-w / 2 + 5:.0f} l-5,7 l-5,-7 h{-w / 2 + 5:.0f} z"
            fill="#fff" stroke="#d5dbe2" filter="url(#{shadow})"/>
      <circle cx="{-w / 2 + 14:.0f}" cy="{-h / 2 - 8:.0f}" r="9" fill="{color}"/>
      <text x="{-w / 2 + 14:.0f}" y="{-h / 2 - 4:.0f}" style="font-size:10px;font-weight:700;fill:#fff;text-anchor:middle">{glyph}</text>
      <text x="{-w / 2 + 28:.0f}" y="{-h / 2 - 4:.0f}" style="font-size:11px;font-weight:600;fill:#1b2a3a">{text}</text>
    </g></g>"""


def windows(spans, dur: float) -> str:
    # Show an element during several stretches of a looping cycle. spans: sorted (start, end) fractions.
    if not spans:
        return f'<set attributeName="opacity" to="0"/>'
    pts = [(0.0, 0)]
    for a, z in spans:
        pts += [(a, 1), (z, 0)]
    if pts[1][0] <= 0:
        pts = pts[1:]
        pts[0] = (0.0, 1)
    return (f'<animate attributeName="opacity" values="{";".join(str(v) for _, v in pts)}" '
            f'keyTimes="{times([min(t, 1) for t, _ in pts])}" calcMode="discrete" dur="{dur:.2f}s" '
            f'repeatCount="indefinite"/>')
