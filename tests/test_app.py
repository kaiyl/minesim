from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).parent.parent / "src" / "mine_explainer" / "app.py"
TRUCKS = "stages.hauling.truck_count"


def says(at, text):
    return any(text in m.value for m in at.markdown)


def test_the_game_starts_with_the_first_truck_and_a_move_can_be_undone():
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    assert not at.exception
    # The first screen has one thing to do.
    assert says(at, "Nothing is moving the ore") and at.button(key="deploy")
    assert at.get("progress")[0].value == 0

    at.button(key="deploy").click().run()
    assert says(at, "Your first truck is hauling") and says(at, "Hauling is the bottleneck")
    assert at.session_state[TRUCKS] == 1
    assert "240 of 880 oz a day" in at.get("progress")[0].proto.text

    at.button(key=f"fix_{TRUCKS}").click().run()
    assert says(at, "Hauling is still the bottleneck") and at.session_state[TRUCKS] == 2

    at.button(key="undo").click().run()
    assert says(at, "Your first truck is hauling") and at.session_state[TRUCKS] == 1

    at.button(key="start_over").click().run()
    assert says(at, "Nothing is moving the ore") and not at.session_state["moves"]
    # Every slider is told to move back, not just the engine. One that isn't keeps showing its old value,
    # and the next click sends that value back.
    assert all(s.proto.set_value for s in at.slider) and at.slider(key=TRUCKS).value == 0
    assert not at.exception and not at.warning


def test_undoing_the_first_truck_takes_its_slider_back_to_no_trucks():
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    at.button(key="deploy").click().run()
    at.button(key="undo").click().run()
    trucks = at.slider(key=TRUCKS)
    assert trucks.value == 0 and trucks.proto.set_value
    assert says(at, "Nothing is moving the ore")


def test_stoping_fixes_stay_hidden_until_the_player_looks_inside():
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    at.button(key="deploy").click().run()
    for _ in range(2):
        at.button(key=f"fix_{TRUCKS}").click().run()
    assert says(at, "Now stoping is the bottleneck") and not says(at, "You need more loaders")
    loader, paste = "fix_stages.loading.loader_count", "fix_stages.stoping.cure_days"
    keys = [b.key for b in at.button]
    assert "look_inside" in keys and loader not in keys and paste not in keys
    at.button(key="look_inside").click().run()
    keys = [b.key for b in at.button]
    assert loader in keys and paste in keys and "look_inside" not in keys
    assert not at.exception
