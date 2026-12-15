# ⛏️ MineSim

[![tests](https://github.com/kaiyl/minesim/actions/workflows/tests.yml/badge.svg)](https://github.com/kaiyl/minesim/actions/workflows/tests.yml)

**Try it live: [minesim.streamlit.app](https://minesim.streamlit.app)** (if it has been asleep, it takes about 30 seconds to wake up)

A mine-management sim and teaching tool: an interactive walkthrough of a fictional underground gold mine, built for someone new to mining who needs to understand how ore becomes gold and what limits it.

[![The whole-mine view: ore moves from the stopes, up the ramp by truck, up the shaft and into the mill. Hauling is red because it's the bottleneck.](docs/scene.png)](https://minesim.streamlit.app)

You follow the ore through five stages: development, stoping, hauling, hoisting and milling. Whichever stage can handle the least ore limits the whole mine, and it shows up red. Move its sliders and the red moves to the next stage. A recommendation box names the best-paying fix on the red stage, and a counter shows the gold recovered so far today. The app tells you what each change is worth in gold and money, and shows the working behind every number.

## What's in it

- **Whole mine.** An animated cross-section with trucks, the shaft and the mill. Hover anything for a plain explanation. A day clock shows shift changes, meal breaks and blasting, when the machines stop.
- **Inside the stopes.** Each stope's life: drill, blast, muck, scan, fill and cure. Click any block to see a close-up and follow it through its cycle.
- **Recommendation.** The best-paying fix right now. Open "See all options" for every lever ranked by money per year after a rough cost of making the change, and which stage becomes the bottleneck next.
- **The math.** Every formula written out, with each input's source and how confident that source is. Money has a gold price slider, to see what a different price does to the money and to which fixes pay.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv sync
uv run streamlit run src/mine_explainer/app.py
```

Tests: `uv run pytest`

## How it's built

```
profiles/underground_gold.yaml   every input, with its unit, source, confidence and range
        ↓
context.py + validate.py         load the profile, check every value is in range
        ↓
engine.py                        capacity of each stage in tonnes a day; the smallest is the bottleneck
        ↓
numbers.py, formulas.py          the working behind each number, in plain steps
        ↓
scene.py, stope_view.py          the animated SVG views
        ↓
app.py                           the Streamlit page and sliders
```

The engine is deterministic: the same inputs always give the same answer, and nothing calls an AI model or the internet at runtime. Inputs are benchmarked against public NI 43-101 technical reports for comparable Canadian long-hole stoping mines. Where no public figure exists, the source says "Judgment" and the confidence is marked low.

## What it leaves out

This is a teaching model, not a mine plan. It doesn't model capital spending, ventilation, power, ground conditions, grade varying across the ore body, stockpiles between stages, or permits. Big changes away from the baseline need all of those, and the app says so when you make one.

## License

MIT. See [LICENSE](LICENSE).
