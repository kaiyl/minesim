# ⛏️ MineSim

[![tests](https://github.com/kaiyl/minesim/actions/workflows/tests.yml/badge.svg)](https://github.com/kaiyl/minesim/actions/workflows/tests.yml)

**Try it live: [minesim.streamlit.app](https://minesim.streamlit.app)** (if it has been asleep, it takes about 30 seconds to wake up)

A mine-management sim and teaching tool: an interactive walkthrough of a fictional underground gold mine, built for someone new to mining who needs to understand how ore becomes gold and what limits it.

[![The whole-mine view: ore moves from the stopes, up the ramp by truck, up the shaft and into the mill. Hauling is red because it's the bottleneck.](docs/scene.png)](https://minesim.streamlit.app)

The mine opens with no trucks, so the ore it blasts has nowhere to go. Deploy your first truck and gold starts to flow. From there the ore moves through five stages: development, stoping, hauling, hoisting and milling. Whichever stage can handle the least ore holds the whole mine back, and it shows up red. Fix it and the red moves to the next stage. Keep going until the mine makes 880 ounces of gold a day. Each move tells you what it was worth in gold and money, and you can open the working behind every number.

## What's in it

- **The game.** Start with no trucks and get to 880 ounces of gold a day. The panel beside the mine says what holds it back and lists the fixes for that stage, each with what it costs to run a year. A move that misses the red says it added no gold. Undo takes a move back, and the hint names the next fix to make. When stoping is the bottleneck, you have to look inside the stopes to work out why. Every dial is also a slider in the sidebar, for bigger changes.
- **Whole mine.** An animated cross-section with trucks, the shaft and the mill. Hover anything for a plain explanation. A day clock shows shift changes, meal breaks and blasting, when the machines stop.
- **Inside the stopes.** Each stope's life: drill, blast, muck, scan, fill and cure. Click any block to see a close-up and follow it through its cycle.
- **Every fix, ranked.** Every lever ranked by money per year after a rough cost of making the change, and which stage becomes the bottleneck next.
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
game.py                          the moves: deploy the first truck, fix the red stage, hit the gold goal
        ↓
numbers.py, formulas.py          the working behind each number, in plain steps
        ↓
scene.py, stope_view.py          the animated SVG views
        ↓
app.py                           the Streamlit page, the game panel and the sliders
```

The engine is deterministic: the same inputs always give the same answer, and nothing calls an AI model or the internet at runtime. Inputs are benchmarked against public NI 43-101 technical reports for comparable Canadian long-hole stoping mines. Where no public figure exists, the source says "Judgment" and the confidence is marked low.

## What it leaves out

This is a teaching model, not a mine plan. It doesn't model capital spending, ventilation, power, ground conditions, grade varying across the ore body, stockpiles between stages, or permits. Big changes away from the baseline need all of those, and the app says so when you make one.

## License

MIT. See [LICENSE](LICENSE).
