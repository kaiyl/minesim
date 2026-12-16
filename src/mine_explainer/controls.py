# Sidebar groups in the order ore flows. Each group lists the engine stages it covers,
# so the group holding the bottleneck can open itself. "pct" sliders show fractions as percents.
CONTROLS = [
    ("Development", ["development"], [
        ("stages.development.rate_m_per_day", "Tunnel advance (m/day)", "int", 1),
    ]),
    ("Stoping and mucking", ["stoping"], [
        ("stages.loading.loader_count", "Loaders (they muck the stopes)", "int", 1),
        ("stages.stoping.active_stopes", "Stopes mined at once", "int", 1),
        ("stages.stoping.stope_tonnes", "Ore per stope (t)", "int", 1000),
        ("stages.stoping.cure_days", "Paste cure time (days)", "int", 1),
        ("stages.stoping.dilution", "Waste rock mixed in", "pct", 1),
    ]),
    ("Hauling", ["hauling"], [
        ("stages.hauling.truck_count", "Trucks", "int", 1),
        ("stages.hauling.cycle_min", "Truck round trip (min)", "float", 0.5),
        ("stages.hauling.payload_fill", "How full trucks are loaded", "pct", 1),
        ("stages.hauling.availability", "Truck uptime", "pct", 1),
    ]),
    ("Hoisting", ["hoisting"], [
        ("stages.hoisting.rated_tph", "Hoist rate (t/h)", "int", 10),
        ("stages.hoisting.availability", "Hoist uptime", "pct", 1),
    ]),
    ("Milling", ["milling"], [
        ("stages.milling.rated_tph", "Mill rate (t/h)", "int", 10),
        ("stages.milling.availability", "Mill uptime", "pct", 1),
        ("stages.milling.recovery", "Gold recovered", "pct", 1),
    ]),
    # Shift change and blasting take hours from every machine at once, so they get their own group.
    ("Working day", [], [
        ("time.shift_change_hours", "Shift change (h/day)", "float", 0.25),
        ("time.blast_clearance_hours", "Blasting and re-entry (h/day)", "float", 0.25),
    ]),
    ("Gold price", [], [
        ("market.gold_price_per_oz", "Gold price ($/oz)", "int", 50),
    ]),
]

# Sliders that sit in a folded "More inputs" section of their group: usually set by the mine
# plan or the equipment, rather than the first thing a manager would change.
SECONDARY = {
    "stages.stoping.stope_tonnes",
    "stages.stoping.cure_days",
    "stages.stoping.dilution",
    "stages.hauling.payload_fill",
    "stages.hauling.availability",
    "stages.hoisting.availability",
    "stages.milling.availability",
    "stages.milling.recovery",
}

# Hover text for sliders that need more than their label.
HELP = {
    "stages.stoping.active_stopes": "How many stopes the mine plan works at once. Planners set it, but "
                                    "more needs tunnels driven ahead, fresh air and crews to work them.",
    "market.gold_price_per_oz": "Changes the money only, never how much gold comes out or which stage is the "
                                "bottleneck. At a lower price, some fixes stop paying for themselves.",
}

# Sliders shown under The math › Money instead of the sidebar. A mine can't set the gold price,
# so it isn't one of the levers there.
IN_MONEY = {"market.gold_price_per_oz"}

LEVER_PATHS = {path for _, _, controls in CONTROLS for path, *_ in controls}

KIND = {path: kind for _, _, controls in CONTROLS for path, _, kind, _ in controls}


def to_widget(path: str, value: float):
    """What a slider holds for a profile value: percents for fractions, whole numbers where it counts."""
    kind = KIND[path]
    if kind == "pct":
        return round(value * 100)
    return int(round(value)) if kind == "int" else float(value)


def from_widget(path: str, value) -> float:
    return value / 100 if KIND[path] == "pct" else float(value)
