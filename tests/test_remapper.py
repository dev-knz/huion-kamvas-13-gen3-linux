import asyncio
import os
import signal
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kamvas_bridge.actions import (
    BTN_LEFT,
    BTN_MIDDLE,
    BTN_RIGHT,
    KEY_LEFTCTRL,
    KEY_RIGHTBRACE,
    KEY_SPACE,
    ActionEmitter,
    ActionInvocation,
    DisabledAction,
    HoldAction,
    KeyboardShortcutAction,
    ScrollAction,
    parse_action,
)
from kamvas_bridge.config import parse_config
from kamvas_bridge.diagnostics import (
    VIRTUAL_KEYBOARD_NAME,
    VIRTUAL_KEYBOARD_PRODUCT_ID,
    VIRTUAL_POINTER_NAME,
    VIRTUAL_PRODUCT_ID,
)
from kamvas_bridge.remapper import (
    BTN_0,
    BTN_1,
    BTN_5,
    BTN_6,
    EV_KEY,
    EV_REL,
    REL_HWHEEL,
    REL_HWHEEL_HI_RES,
    REL_WHEEL,
    REL_WHEEL_HI_RES,
    EventTranslator,
    RemapperError,
    RemapperSession,
    _acquire_instance_lock,
    _create_virtual_devices,
    _format_dial_summary,
    _forward_device,
    _run_hotplug_session,
)
from kamvas_bridge.runtime_state import RuntimeState, read_runtime_state_file


class FakeUInput:
    instances: list["FakeUInput"] = []

    def __init__(self, capabilities: dict[int, list[int]], **properties: object):
        self.capabilities = capabilities
        self.properties = properties
        self.device = f"/dev/input/event{len(self.instances)}"
        self.closed = False
        self.instances.append(self)

    def close(self) -> None:
        self.closed = True


class RemapperTests(unittest.TestCase):
    def test_maps_positive_and_negative_top_dial_without_reversing_sign(self) -> None:
        translator = EventTranslator()

        positive = translator.translate(EV_REL, REL_WHEEL, 1)
        negative = translator.translate(EV_REL, REL_WHEEL, -1)

        self.assertEqual(positive, ActionInvocation(ScrollAction(REL_WHEEL, 1)))
        self.assertEqual(negative, ActionInvocation(ScrollAction(REL_WHEEL, -1)))

    def test_maps_bottom_dial_to_zoom(self) -> None:
        translator = EventTranslator()

        positive = translator.translate(EV_REL, REL_HWHEEL, 1)
        negative = translator.translate(EV_REL, REL_HWHEEL, -1)

        self.assertEqual(positive, ActionInvocation(parse_action("zoom_in")))
        self.assertEqual(negative, ActionInvocation(parse_action("zoom_out")))

    def test_ignores_high_resolution_companion_events(self) -> None:
        translator = EventTranslator()

        self.assertIsNone(translator.translate(EV_REL, REL_WHEEL_HI_RES, 120))
        self.assertIsNone(translator.translate(EV_REL, REL_HWHEEL_HI_RES, -120))

    def test_btn_zero_runs_default_ctrl_z_only_on_press(self) -> None:
        translator = EventTranslator()

        pressed = translator.translate(EV_KEY, BTN_0, 1)

        self.assertEqual(pressed, ActionInvocation(parse_action("ctrl+z")))
        self.assertIsInstance(pressed.action, KeyboardShortcutAction)
        self.assertIsNone(translator.translate(EV_KEY, BTN_0, 0))
        self.assertIsNone(translator.translate(EV_KEY, BTN_0, 2))

    def test_disabled_buttons_are_consumed_without_output_action(self) -> None:
        invocation = EventTranslator().translate(EV_KEY, BTN_1, 1)

        self.assertIsNotNone(invocation)
        assert invocation is not None
        self.assertIsInstance(invocation.action, DisabledAction)

    def test_btn_zero_through_six_are_available(self) -> None:
        translator = EventTranslator()

        for code in range(BTN_0, BTN_6 + 1):
            with self.subTest(code=code):
                self.assertIsNotNone(translator.translate(EV_KEY, code, 1))

    def test_custom_button_mapping_is_used(self) -> None:
        config = parse_config('[buttons]\nBTN_1 = "alt+tab"\n')

        invocation = EventTranslator(config).translate(EV_KEY, BTN_1, 1)

        self.assertEqual(invocation, ActionInvocation(parse_action("alt+tab")))

    def test_unmapped_key_codes_are_ignored_including_btn_stylus(self) -> None:
        translator = EventTranslator()

        self.assertIsNone(translator.translate(EV_KEY, 0x14B, 1))
        self.assertIsNone(translator.translate(EV_KEY, 999, 1))

    def test_relative_event_magnitude_repeats_configured_action(self) -> None:
        invocation = EventTranslator().translate(EV_REL, REL_HWHEEL, 3)

        self.assertEqual(invocation, ActionInvocation(parse_action("zoom_in"), repeat=3))

    def test_creates_separate_pointer_and_keyboard_devices(self) -> None:
        FakeUInput.instances = []

        pointer, keyboard = _create_virtual_devices(FakeUInput)

        self.assertIs(pointer, FakeUInput.instances[0])
        self.assertIs(keyboard, FakeUInput.instances[1])
        self.assertEqual(pointer.properties["name"], VIRTUAL_POINTER_NAME)
        self.assertEqual(pointer.properties["product"], VIRTUAL_PRODUCT_ID)
        self.assertEqual(keyboard.properties["name"], VIRTUAL_KEYBOARD_NAME)
        self.assertEqual(
            keyboard.properties["product"], VIRTUAL_KEYBOARD_PRODUCT_ID
        )
        self.assertNotEqual(
            pointer.properties["product"], keyboard.properties["product"]
        )
        self.assertEqual(
            pointer.capabilities[EV_KEY], [BTN_LEFT, BTN_RIGHT, BTN_MIDDLE]
        )
        self.assertNotIn(EV_REL, keyboard.capabilities)

    def test_hold_button_translates_press_and_release_and_ignores_autorepeat(self) -> None:
        config = parse_config('[buttons]\nBTN_1 = "hold:space"\n')
        translator = EventTranslator(config)

        pressed = translator.translate(EV_KEY, BTN_1, 1)
        repeated = translator.translate(EV_KEY, BTN_1, 2)
        released = translator.translate(EV_KEY, BTN_1, 0)

        self.assertEqual(
            pressed,
            ActionInvocation(
                HoldAction("keyboard", (KEY_SPACE,)), phase="press", source="BTN_1"
            ),
        )
        self.assertIsNone(repeated)
        self.assertEqual(
            released,
            ActionInvocation(
                HoldAction("keyboard", (KEY_SPACE,)), phase="release", source="BTN_1"
            ),
        )

    def test_forward_device_releases_active_holds_on_disconnect(self) -> None:
        events_recorded: list[tuple[int, int, int] | tuple[str]] = []

        class RecordingOutput:
            def write(self, event_type: int, code: int, value: int) -> None:
                events_recorded.append((event_type, code, value))

            def syn(self) -> None:
                events_recorded.append(("syn",))

        class DisconnectingDevice:
            def __init__(self, path: str) -> None:
                self.path = path
                self.closed = False

            async def async_read_loop(self):
                yield SimpleNamespace(type=EV_KEY, code=BTN_1, value=1)
                raise OSError("device disconnected")

            def close(self) -> None:
                self.closed = True

        config = parse_config('[buttons]\nBTN_1 = "hold:space"\n')
        state = RuntimeState()
        emitter = ActionEmitter(RecordingOutput(), RecordingOutput(), state=state)

        asyncio.run(
            _forward_device(
                Path("/dev/input/event99"),
                emitter,
                EventTranslator(config),
                DisconnectingDevice,
            )
        )

        self.assertFalse(state.has_active_holds())
        self.assertEqual(
            events_recorded,
            [
                (EV_KEY, KEY_SPACE, 1),
                ("syn",),
                (EV_KEY, KEY_SPACE, 0),
                ("syn",),
            ],
        )

    def test_formats_dial_summary_from_configured_actions(self) -> None:
        config = parse_config(
            '[top_dial]\nclockwise = "scroll_down"\ncounterclockwise = "scroll_up"\n'
            '[bottom_dial]\nclockwise = "ctrl+s"\ncounterclockwise = "disabled"\n'
        )

        self.assertEqual(
            _format_dial_summary(config),
            "top dial -> scroll_down/scroll_up; bottom dial -> ctrl+s/disabled",
        )

    def test_instance_lock_closes_file_when_lock_is_already_held(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            opened_handles: list[object] = []
            real_open = open

            def tracking_open(*args: object, **kwargs: object) -> object:
                handle = real_open(*args, **kwargs)
                opened_handles.append(handle)
                return handle

            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": directory}):
                first = _acquire_instance_lock()
                assert first is not None
                try:
                    with (
                        patch("builtins.open", side_effect=tracking_open),
                        self.assertRaisesRegex(RemapperError, "already running"),
                    ):
                        _acquire_instance_lock()
                    self.assertEqual(len(opened_handles), 1)
                    self.assertTrue(getattr(opened_handles[0], "closed"))
                finally:
                    first.close()

    def test_instance_lock_skips_when_xdg_runtime_dir_is_empty(self) -> None:
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": ""}):
            self.assertIsNone(_acquire_instance_lock())

    def test_hotplug_session_exits_cleanly_on_sigterm_and_releases_holds(self) -> None:
        keyboard_events: list[tuple[int, int, int] | tuple[str]] = []

        class RecordingOutput:
            def write(self, event_type: int, code: int, value: int) -> None:
                keyboard_events.append((event_type, code, value))

            def syn(self) -> None:
                keyboard_events.append(("syn",))

        state = RuntimeState()
        emitter = ActionEmitter(RecordingOutput(), RecordingOutput(), state=state)
        emitter.emit(
            ActionInvocation(parse_action("hold:space"), phase="press", source="BTN_1")
        )
        self.assertTrue(state.has_active_holds())

        async def run_and_terminate() -> int:
            loop = asyncio.get_running_loop()
            loop.call_later(0.02, os.kill, os.getpid(), signal.SIGTERM)
            return await _run_hotplug_session(
                emitter,
                EventTranslator(),
                object,
                scan_interval=1.0,
            )

        with patch("kamvas_bridge.remapper._keypad_devices", return_value=[]):
            status = asyncio.run(run_and_terminate())

        self.assertEqual(status, 0)
        self.assertFalse(state.has_active_holds())
        self.assertEqual(
            keyboard_events,
            [
                (EV_KEY, KEY_SPACE, 1),
                ("syn",),
                (EV_KEY, KEY_SPACE, 0),
                ("syn",),
            ],
        )

    def test_btn5_and_btn6_cycle_dial_modes_with_notifications_and_state_file(self) -> None:
        pointer_events: list[tuple[int, int, int] | tuple[str]] = []
        keyboard_events: list[tuple[int, int, int] | tuple[str]] = []
        notices: list[tuple[str, str, int, int]] = []

        class RecordingOutput:
            def __init__(self, target: list[tuple[int, int, int] | tuple[str]]) -> None:
                self.target = target

            def write(self, event_type: int, code: int, value: int) -> None:
                self.target.append((event_type, code, value))

            def syn(self) -> None:
                self.target.append(("syn",))

        class FakeNotifier:
            def notify_dial_mode(
                self,
                dial: str,
                mode_name: str,
                *,
                mode_index: int,
                mode_count: int,
            ) -> bool:
                notices.append((dial, mode_name, mode_index, mode_count))
                return True

        config = parse_config(
            """
[notifications]
enabled = true

[buttons]
BTN_5 = "cycle_top_dial"
BTN_6 = "cycle_bottom_dial"

[[top_dial.modes]]
name = "Scroll"
clockwise = "scroll_up"
counterclockwise = "scroll_down"

[[top_dial.modes]]
name = "Zoom"
clockwise = "ctrl+scroll_up"
counterclockwise = "ctrl+scroll_down"

[[bottom_dial.modes]]
name = "Zoom"
clockwise = "zoom_in"
counterclockwise = "zoom_out"

[[bottom_dial.modes]]
name = "Brush Size"
clockwise = "]"
counterclockwise = "["
"""
        )

        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            emitter = ActionEmitter(
                RecordingOutput(pointer_events),
                RecordingOutput(keyboard_events),
            )
            session = RemapperSession(
                emitter=emitter,
                translator=EventTranslator(config),
                notifier=FakeNotifier(),  # type: ignore[arg-type]
                state_path=state_path,
            )

            # Cycle top dial -> Zoom (ctrl+scroll_up)
            session.handle_event(EV_KEY, BTN_5, 1)
            session.handle_event(EV_REL, REL_WHEEL, 1)
            self.assertEqual(notices[-1], ("top_dial", "Zoom", 1, 2))
            self.assertIn((EV_KEY, KEY_LEFTCTRL, 1), keyboard_events)
            self.assertIn((EV_REL, REL_WHEEL, 1), pointer_events)

            # Cycle bottom dial -> Brush Size (])
            keyboard_events.clear()
            session.handle_event(EV_KEY, BTN_6, 1)
            session.handle_event(EV_REL, REL_HWHEEL, 1)
            self.assertEqual(notices[-1], ("bottom_dial", "Brush Size", 1, 2))
            self.assertIn((EV_KEY, KEY_RIGHTBRACE, 1), keyboard_events)

            persisted = read_runtime_state_file(path=state_path)
            self.assertIsNotNone(persisted)
            assert persisted is not None
            self.assertEqual(persisted["dials"]["top_dial"]["mode_name"], "Zoom")
            self.assertEqual(
                persisted["dials"]["bottom_dial"]["mode_name"], "Brush Size"
            )

    def test_cycle_single_mode_dial_is_silent_noop(self) -> None:
        notices: list[object] = []

        class FakeNotifier:
            def notify_dial_mode(self, *args: object, **kwargs: object) -> bool:
                notices.append((args, kwargs))
                return True

        class DummyOutput:
            def write(self, event_type: int, code: int, value: int) -> None:
                pass

            def syn(self) -> None:
                pass

        config = parse_config(
            '[buttons]\nBTN_5 = "cycle_top_dial"\n'
            '[top_dial]\nclockwise = "scroll_up"\ncounterclockwise = "scroll_down"\n'
        )
        session = RemapperSession(
            emitter=ActionEmitter(DummyOutput(), DummyOutput()),
            translator=EventTranslator(config),
            notifier=FakeNotifier(),  # type: ignore[arg-type]
        )

        session.handle_event(EV_KEY, BTN_5, 1)
        self.assertEqual(notices, [])

    def test_sighup_reloads_valid_config_releases_holds_and_ignores_invalid(self) -> None:
        keyboard_events: list[tuple[int, int, int] | tuple[str]] = []

        class RecordingOutput:
            def write(self, event_type: int, code: int, value: int) -> None:
                keyboard_events.append((event_type, code, value))

            def syn(self) -> None:
                keyboard_events.append(("syn",))

        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.toml"
            state_path = Path(directory) / "state.json"
            config_path.write_text(
                '[buttons]\nBTN_1 = "hold:space"\nBTN_5 = "cycle_top_dial"\n'
                '[[top_dial.modes]]\nname = "A"\nclockwise = "scroll_up"\ncounterclockwise = "scroll_down"\n'
                '[[top_dial.modes]]\nname = "B"\nclockwise = "zoom_in"\ncounterclockwise = "zoom_out"\n',
                encoding="utf-8",
            )
            initial = parse_config(config_path.read_text(encoding="utf-8"))
            state = RuntimeState()
            emitter = ActionEmitter(RecordingOutput(), RecordingOutput(), state=state)
            session = RemapperSession(
                emitter=emitter,
                translator=EventTranslator(initial),
                config_path=config_path,
                state_path=state_path,
            )

            # Put BTN_1 in held state and top_dial on mode index 1 ("B").
            session.handle_event(EV_KEY, BTN_1, 1)
            session.handle_event(EV_KEY, BTN_5, 1)
            self.assertTrue(state.has_active_holds())
            self.assertEqual(state.active_dial_mode(session.config, "top_dial")[0], 1)

            # Write invalid config and reload: must keep active config & holds untouched.
            config_path.write_text('[buttons]\nBTN_99 = "ctrl+z"\n', encoding="utf-8")
            self.assertFalse(session.reload_config())
            self.assertEqual(session.config, initial)
            self.assertTrue(state.has_active_holds())

            # Write valid single-mode config and trigger real SIGHUP in hotplug session.
            config_path.write_text(
                '[buttons]\nBTN_0 = "ctrl+s"\n'
                '[top_dial]\nclockwise = "scroll_down"\ncounterclockwise = "scroll_up"\n',
                encoding="utf-8",
            )

            async def run_sighup_then_sigterm() -> int:
                loop = asyncio.get_running_loop()
                loop.call_later(0.02, os.kill, os.getpid(), signal.SIGHUP)
                loop.call_later(0.05, os.kill, os.getpid(), signal.SIGTERM)
                return await _run_hotplug_session(
                    emitter,
                    session.translator,
                    object,
                    scan_interval=1.0,
                    session=session,
                )

            with patch("kamvas_bridge.remapper._keypad_devices", return_value=[]):
                status = asyncio.run(run_sighup_then_sigterm())

            self.assertEqual(status, 0)
            self.assertFalse(state.has_active_holds())
            self.assertIn((EV_KEY, KEY_SPACE, 0), keyboard_events)
            self.assertEqual(session.config.buttons["BTN_0"], parse_action("ctrl+s"))
            self.assertEqual(state.active_dial_mode(session.config, "top_dial")[0], 0)
            persisted = read_runtime_state_file(path=state_path)
            self.assertIsNotNone(persisted)
            assert persisted is not None
            self.assertEqual(persisted["dials"]["top_dial"]["mode_count"], 1)


if __name__ == "__main__":
    unittest.main()
