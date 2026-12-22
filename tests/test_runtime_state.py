import stat
import tempfile
import unittest
from pathlib import Path

from kamvas_bridge.actions import (
    BTN_MIDDLE,
    EV_KEY,
    EV_REL,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_SPACE,
    REL_WHEEL,
    ActionEmitter,
    ActionInvocation,
    parse_action,
)
from kamvas_bridge.config import parse_config
from kamvas_bridge.runtime_state import (
    RuntimeState,
    read_runtime_state_file,
    remove_runtime_state_file,
    runtime_state_path,
    write_runtime_state_file,
)


class FakeOutput:
    def __init__(self) -> None:
        self.events: list[tuple[int, int, int] | tuple[str]] = []

    def write(self, event_type: int, code: int, value: int) -> None:
        self.events.append((event_type, code, value))

    def syn(self) -> None:
        self.events.append(("syn",))


class RuntimeStateTests(unittest.TestCase):
    def test_hold_press_ignores_duplicates_and_releases_once(self) -> None:
        pointer = FakeOutput()
        keyboard = FakeOutput()
        state = RuntimeState()
        emitter = ActionEmitter(pointer, keyboard, state=state)
        hold_space = parse_action("hold:space")

        emitter.emit(ActionInvocation(hold_space, phase="press", source="BTN_1"))
        emitter.emit(ActionInvocation(hold_space, phase="press", source="BTN_1"))
        self.assertTrue(state.has_active_holds())
        self.assertEqual(state.active_buttons(), frozenset({"BTN_1"}))
        self.assertEqual(keyboard.events, [(EV_KEY, KEY_SPACE, 1), ("syn",)])

        emitter.emit(ActionInvocation(hold_space, phase="release", source="BTN_1"))
        emitter.emit(ActionInvocation(hold_space, phase="release", source="BTN_1"))
        self.assertFalse(state.has_active_holds())
        self.assertEqual(
            keyboard.events,
            [
                (EV_KEY, KEY_SPACE, 1),
                ("syn",),
                (EV_KEY, KEY_SPACE, 0),
                ("syn",),
            ],
        )

    def test_modifier_scroll_does_not_release_active_hold_modifier(self) -> None:
        pointer = FakeOutput()
        keyboard = FakeOutput()
        state = RuntimeState()
        emitter = ActionEmitter(pointer, keyboard, state=state)
        hold_ctrl = parse_action("hold:ctrl")
        ctrl_scroll = parse_action("ctrl+scroll_up")

        emitter.emit(ActionInvocation(hold_ctrl, phase="press", source="BTN_1"))
        emitter.emit(ActionInvocation(ctrl_scroll))

        # Ctrl must remain held; no premature release after ctrl+scroll_up.
        self.assertEqual(keyboard.events, [(EV_KEY, KEY_LEFTCTRL, 1), ("syn",)])
        self.assertEqual(pointer.events, [(EV_REL, REL_WHEEL, 1), ("syn",)])
        self.assertTrue(state.has_active_holds())

        emitter.emit(ActionInvocation(hold_ctrl, phase="release", source="BTN_1"))
        self.assertEqual(
            keyboard.events,
            [
                (EV_KEY, KEY_LEFTCTRL, 1),
                ("syn",),
                (EV_KEY, KEY_LEFTCTRL, 0),
                ("syn",),
            ],
        )
        self.assertFalse(state.has_active_holds())

    def test_overlapping_holds_use_reference_counting(self) -> None:
        pointer = FakeOutput()
        keyboard = FakeOutput()
        state = RuntimeState()
        emitter = ActionEmitter(pointer, keyboard, state=state)
        hold_alt = parse_action("hold:alt")

        emitter.emit(ActionInvocation(hold_alt, phase="press", source="BTN_1"))
        emitter.emit(ActionInvocation(hold_alt, phase="press", source="BTN_2"))
        self.assertEqual(keyboard.events, [(EV_KEY, KEY_LEFTALT, 1), ("syn",)])

        emitter.emit(ActionInvocation(hold_alt, phase="release", source="BTN_1"))
        self.assertEqual(keyboard.events, [(EV_KEY, KEY_LEFTALT, 1), ("syn",)])

        emitter.emit(ActionInvocation(hold_alt, phase="release", source="BTN_2"))
        self.assertEqual(
            keyboard.events,
            [
                (EV_KEY, KEY_LEFTALT, 1),
                ("syn",),
                (EV_KEY, KEY_LEFTALT, 0),
                ("syn",),
            ],
        )

    def test_release_all_releases_keyboard_and_pointer_holds_and_clears_state(self) -> None:
        pointer = FakeOutput()
        keyboard = FakeOutput()
        state = RuntimeState()
        emitter = ActionEmitter(pointer, keyboard, state=state)

        emitter.emit(
            ActionInvocation(parse_action("hold:ctrl"), phase="press", source="BTN_1")
        )
        emitter.emit(
            ActionInvocation(parse_action("hold:space"), phase="press", source="BTN_2")
        )
        emitter.emit(
            ActionInvocation(
                parse_action("hold:middle_click"), phase="press", source="BTN_3"
            )
        )

        emitter.release_all()
        self.assertFalse(state.has_active_holds())
        self.assertEqual(
            keyboard.events,
            [
                (EV_KEY, KEY_LEFTCTRL, 1),
                ("syn",),
                (EV_KEY, KEY_SPACE, 1),
                ("syn",),
                (EV_KEY, KEY_SPACE, 0),
                (EV_KEY, KEY_LEFTCTRL, 0),
                ("syn",),
            ],
        )
        self.assertEqual(
            pointer.events,
            [
                (EV_KEY, BTN_MIDDLE, 1),
                ("syn",),
                (EV_KEY, BTN_MIDDLE, 0),
                ("syn",),
            ],
        )

        # Calling release_all again is a safe no-op.
        keyboard.events.clear()
        pointer.events.clear()
        emitter.release_all()
        self.assertEqual(keyboard.events, [])
        self.assertEqual(pointer.events, [])

    def test_cycle_dial_mode_wraps_around_and_is_noop_for_single_mode(self) -> None:
        config = parse_config(
            """
[[top_dial.modes]]
name = "Scroll"
clockwise = "scroll_up"
counterclockwise = "scroll_down"

[[top_dial.modes]]
name = "Zoom"
clockwise = "ctrl+scroll_up"
counterclockwise = "ctrl+scroll_down"

[bottom_dial]
clockwise = "zoom_in"
counterclockwise = "zoom_out"
"""
        )
        state = RuntimeState()

        first = state.cycle_dial_mode(config, "top_dial")
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual((first[0], first[1].name), (1, "Zoom"))

        wrapped = state.cycle_dial_mode(config, "top_dial")
        self.assertIsNotNone(wrapped)
        assert wrapped is not None
        self.assertEqual((wrapped[0], wrapped[1].name), (0, "Scroll"))

        # Single-mode dial returns None (silent no-op).
        self.assertIsNone(state.cycle_dial_mode(config, "bottom_dial"))

    def test_step_accumulator_divides_events_and_resets_on_reversal_or_mode_switch(self) -> None:
        config = parse_config(
            """
[[top_dial.modes]]
name = "Coarse"
clockwise = "scroll_up"
counterclockwise = "scroll_down"
step = 3

[[top_dial.modes]]
name = "Fine"
clockwise = "zoom_in"
counterclockwise = "zoom_out"
step = 2
"""
        )
        state = RuntimeState()

        # Accumulate +1, +1 -> not yet 3.
        self.assertEqual(state.consume_dial_delta(config, "top_dial", 1)[1], 0)
        self.assertEqual(state.consume_dial_delta(config, "top_dial", 1)[1], 0)
        # Reversing direction resets accumulator to 0 before adding -1.
        self.assertEqual(state.consume_dial_delta(config, "top_dial", -1)[1], 0)
        self.assertEqual(state.consume_dial_delta(config, "top_dial", -1)[1], 0)
        self.assertEqual(state.consume_dial_delta(config, "top_dial", -1)[1], -1)

        # Partial progress (+1) is discarded when cycling mode.
        self.assertEqual(state.consume_dial_delta(config, "top_dial", 1)[1], 0)
        state.cycle_dial_mode(config, "top_dial")
        self.assertEqual(state.consume_dial_delta(config, "top_dial", 1)[1], 0)
        self.assertEqual(state.consume_dial_delta(config, "top_dial", 1)[1], 1)

    def test_config_reload_clamps_out_of_range_mode_index(self) -> None:
        two_mode = parse_config(
            """
[[top_dial.modes]]
name = "A"
clockwise = "scroll_up"
counterclockwise = "scroll_down"
[[top_dial.modes]]
name = "B"
clockwise = "zoom_in"
counterclockwise = "zoom_out"
"""
        )
        one_mode = parse_config(
            '[top_dial]\nclockwise = "scroll_up"\ncounterclockwise = "scroll_down"\n'
        )
        state = RuntimeState()
        state.cycle_dial_mode(two_mode, "top_dial")
        self.assertEqual(state.active_dial_mode(two_mode, "top_dial")[0], 1)

        state.apply_config_reload(one_mode)
        self.assertEqual(state.active_dial_mode(one_mode, "top_dial")[0], 0)

    def test_writes_reads_and_removes_state_json_atomically_with_user_perms(self) -> None:
        config = parse_config("")
        state = RuntimeState()
        state.set_connected_devices({Path("/dev/input/event12")})
        state.cycle_dial_mode(config, "top_dial")
        payload = state.snapshot(config, pid=12345, status="running")

        with tempfile.TemporaryDirectory() as directory:
            env = {"XDG_RUNTIME_DIR": directory}
            expected_path = runtime_state_path(environment=env)
            self.assertEqual(
                expected_path, Path(directory) / "kamvas-bridge" / "state.json"
            )
            written = write_runtime_state_file(payload, environment=env)
            self.assertEqual(written, expected_path)
            assert written is not None
            mode = stat.S_IMODE(written.stat().st_mode)
            self.assertEqual(mode, 0o600)

            loaded = read_runtime_state_file(environment=env)
            self.assertEqual(loaded, payload)
            assert loaded is not None
            self.assertTrue(loaded["connected"])
            self.assertEqual(loaded["dials"]["top_dial"]["mode_index"], 1)

            remove_runtime_state_file(environment=env)
            self.assertIsNone(read_runtime_state_file(environment=env))


if __name__ == "__main__":
    unittest.main()
