# Sidebar groups in the order ore flows. Each group lists the engine stages it covers,
# so the group holding the bottleneck can open itself. "pct" sliders show fractions as percents.
CONTROLS = [
    ("Development", ["development"], [
        ("stages.development.rate_m_per_day", "Tunnel advance (m/day)", "int", 1),
    ]),
    ("Stoping and mucking", ["stoping"], [
        ("stages.loading.loader_count", "Loaders (they muck the stopes)", "int", 1),
    ]),
    ("Hauling", ["hauling"], [
        ("stages.hauling.truck_count", "Trucks", "int", 1),
        ("stages.hauling.cycle_min", "Truck round trip (min)", "int", 1),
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
    ]),
    # Shift change takes hours from every machine at once, so it gets its own group.
    ("Working day", [], [
        ("time.shift_change_hours", "Shift change (h/day)", "float", 0.25),
    ]),
    ("Gold price", [], [
        ("market.gold_price_per_oz", "Gold price ($/oz)", "int", 50),
    ]),
    # Still adjustable, just tucked away so the main story stays simple.
    ("More levers", [], [
        ("stages.stoping.active_stopes", "Stopes in the mine plan", "int", 1),
        ("stages.stoping.stope_tonnes", "Ore per stope (t)", "int", 1000),
        ("stages.stoping.cure_days", "Paste cure time (days)", "int", 1),
        ("stages.stoping.dilution", "Waste rock mixed in", "pct", 1),
        ("stages.milling.recovery", "Gold recovered", "pct", 1),
        ("time.blast_clearance_hours", "Blasting and re-entry (h/day)", "float", 0.25),
    ]),
]

# Which stage each More levers slider works on, so it's clear where it matters. None means it
# reaches every stage.
ACTS_ON = {
    "stages.stoping.active_stopes": "stoping",
    "stages.stoping.stope_tonnes": "stoping",
    "stages.stoping.cure_days": "stoping",
    "stages.stoping.dilution": None,
    "stages.milling.recovery": "milling",
    "time.blast_clearance_hours": None,
}

# Hover text for sliders that need more than their label.
HELP = {
    "stages.stoping.active_stopes": "How many stopes the mine plan works at once. Planners set it, but "
                                    "more needs tunnels driven ahead, fresh air and crews to work them.",
}

LEVER_PATHS = {path for _, _, controls in CONTROLS for path, *_ in controls}
