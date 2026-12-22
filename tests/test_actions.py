import unittest

from kamvas_bridge.actions import (
    BTN_MIDDLE,
    BTN_RIGHT,
    EV_KEY,
    EV_REL,
    ActionEmitter,
    ActionError,
    ActionInvocation,
    CycleDialModeAction,
    DisabledAction,
    HoldAction,
    KEY_EQUAL,
    KEY_LEFTALT,
    KEY_LEFTBRACE,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_MINUS,
    KEY_RIGHTBRACE,
    KEY_SLASH,
    KEY_SPACE,
    KeyboardShortcutAction,
    MouseClickAction,
    REL_WHEEL,
    SUPPORTED_KEY_CODES,
    ScrollAction,
    format_action,
    parse_action,
    parse_keyboard_shortcut,
)


class FakeOutput:
    def __init__(self) -> None:
        self.events: list[tuple[int, int, int] | tuple[str]] = []

    def write(self, event_type: int, code: int, value: int) -> None:
        self.events.append((event_type, code, value))

    def syn(self) -> None:
        self.events.append(("syn",))


class FailingKeyboard(FakeOutput):
    def write(self, event_type: int, code: int, value: int) -> None:
        super().write(event_type, code, value)
        if code == 44 and value == 1:
            raise OSError("simulated output failure")


class ActionTests(unittest.TestCase):
    def test_parses_case_insensitive_modifiers_and_one_key(self) -> None:
        shortcut = parse_keyboard_shortcut("Shift+CTRL+Z")

        self.assertEqual(
            shortcut,
            KeyboardShortcutAction((KEY_LEFTCTRL, KEY_LEFTSHIFT, 44)),
        )

    def test_supports_named_single_keys(self) -> None:
        self.assertIsInstance(parse_action("space"), KeyboardShortcutAction)
        self.assertIsInstance(parse_action("Escape"), KeyboardShortcutAction)

    def test_supports_documented_shortcut_examples(self) -> None:
        for value in (
            "ctrl+z",
            "ctrl+shift+z",
            "ctrl+s",
            "ctrl+c",
            "ctrl+v",
            "ctrl+a",
            "shift+x",
            "alt+tab",
            "space",
            "escape",
            "enter",
            "delete",
            "backspace",
            "tab",
        ):
            with self.subTest(value=value):
                self.assertIsInstance(parse_action(value), KeyboardShortcutAction)

    def test_rejects_unknown_or_unsafe_actions(self) -> None:
        with self.assertRaisesRegex(ActionError, "unknown key or action"):
            parse_action("rm -rf /home/user")

    def test_rejects_two_normal_keys(self) -> None:
        with self.assertRaisesRegex(ActionError, "exactly one non-modifier"):
            parse_action("ctrl+z+x")

    def test_ctrl_z_press_and_release_order(self) -> None:
        pointer = FakeOutput()
        keyboard = FakeOutput()
        emitter = ActionEmitter(pointer, keyboard)

        emitter.emit(ActionInvocation(parse_action("ctrl+z")))

        self.assertEqual(
            keyboard.events,
            [
                (EV_KEY, KEY_LEFTCTRL, 1),
                (EV_KEY, 44, 1),
                ("syn",),
                (EV_KEY, 44, 0),
                (EV_KEY, KEY_LEFTCTRL, 0),
                ("syn",),
            ],
        )
        self.assertEqual(pointer.events, [])

    def test_zoom_in_press_and_release_order(self) -> None:
        keyboard = FakeOutput()
        emitter = ActionEmitter(FakeOutput(), keyboard)

        emitter.emit(ActionInvocation(parse_action("zoom_in")))

        self.assertEqual(
            keyboard.events,
            [
                (EV_KEY, KEY_LEFTCTRL, 1),
                (EV_KEY, KEY_LEFTSHIFT, 1),
                (EV_KEY, KEY_EQUAL, 1),
                ("syn",),
                (EV_KEY, KEY_EQUAL, 0),
                (EV_KEY, KEY_LEFTSHIFT, 0),
                (EV_KEY, KEY_LEFTCTRL, 0),
                ("syn",),
            ],
        )

    def test_zoom_out_press_and_release_order(self) -> None:
        keyboard = FakeOutput()
        emitter = ActionEmitter(FakeOutput(), keyboard)

        emitter.emit(ActionInvocation(parse_action("zoom_out")))

        self.assertEqual(
            keyboard.events,
            [
                (EV_KEY, KEY_LEFTCTRL, 1),
                (EV_KEY, KEY_MINUS, 1),
                ("syn",),
                (EV_KEY, KEY_MINUS, 0),
                (EV_KEY, KEY_LEFTCTRL, 0),
                ("syn",),
            ],
        )

    def test_disabled_action_emits_nothing(self) -> None:
        pointer = FakeOutput()
        keyboard = FakeOutput()

        ActionEmitter(pointer, keyboard).emit(ActionInvocation(DisabledAction()))

        self.assertEqual(pointer.events, [])
        self.assertEqual(keyboard.events, [])

    def test_scroll_action_uses_only_virtual_pointer(self) -> None:
        pointer = FakeOutput()
        keyboard = FakeOutput()

        ActionEmitter(pointer, keyboard).emit(
            ActionInvocation(parse_action("scroll_down"))
        )

        self.assertEqual(pointer.events, [(EV_REL, REL_WHEEL, -1), ("syn",)])
        self.assertEqual(keyboard.events, [])

    def test_pressed_modifiers_are_released_after_output_failure(self) -> None:
        keyboard = FailingKeyboard()

        with self.assertRaisesRegex(OSError, "simulated output failure"):
            ActionEmitter(FakeOutput(), keyboard).emit(
                ActionInvocation(parse_action("ctrl+z"))
            )

        self.assertIn((EV_KEY, 44, 0), keyboard.events)
        self.assertIn((EV_KEY, KEY_LEFTCTRL, 0), keyboard.events)

    def test_formats_special_and_shortcut_actions(self) -> None:
        self.assertEqual(format_action(parse_action("disabled")), "disabled")
        self.assertEqual(format_action(parse_action("scroll_up")), "scroll_up")
        self.assertEqual(format_action(parse_action("zoom_in")), "zoom_in")
        self.assertEqual(format_action(parse_action("Shift+Ctrl+Z")), "ctrl+shift+z")

    def test_supports_bracket_and_punctuation_keys(self) -> None:
        self.assertEqual(parse_action("["), KeyboardShortcutAction((KEY_LEFTBRACE,)))
        self.assertEqual(parse_action("]"), KeyboardShortcutAction((KEY_RIGHTBRACE,)))
        self.assertEqual(
            parse_action("lbracket"), KeyboardShortcutAction((KEY_LEFTBRACE,))
        )
        self.assertEqual(
            parse_action("rbracket"), KeyboardShortcutAction((KEY_RIGHTBRACE,))
        )
        self.assertEqual(
            parse_action("ctrl+/"),
            KeyboardShortcutAction((KEY_LEFTCTRL, KEY_SLASH)),
        )
        for token in (";", "'", "`", "backtick", "\\", ",", ".", "period", "/"):
            with self.subTest(token=token):
                parsed = parse_action(token)
                self.assertIsInstance(parsed, KeyboardShortcutAction)
                assert isinstance(parsed, KeyboardShortcutAction)
                self.assertTrue(set(parsed.key_codes) <= SUPPORTED_KEY_CODES)
        self.assertIn(KEY_LEFTBRACE, SUPPORTED_KEY_CODES)
        self.assertIn(KEY_RIGHTBRACE, SUPPORTED_KEY_CODES)

    def test_mouse_click_actions_use_virtual_pointer(self) -> None:
        pointer = FakeOutput()
        keyboard = FakeOutput()
        emitter = ActionEmitter(pointer, keyboard)

        middle = parse_action("middle_click")
        right = parse_action("right_click")
        self.assertEqual(middle, MouseClickAction(BTN_MIDDLE))
        self.assertEqual(right, MouseClickAction(BTN_RIGHT))
        self.assertEqual(format_action(middle), "middle_click")
        self.assertEqual(format_action(right), "right_click")

        emitter.emit(ActionInvocation(middle))
        emitter.emit(ActionInvocation(right))

        self.assertEqual(
            pointer.events,
            [
                (EV_KEY, BTN_MIDDLE, 1),
                ("syn",),
                (EV_KEY, BTN_MIDDLE, 0),
                ("syn",),
                (EV_KEY, BTN_RIGHT, 1),
                ("syn",),
                (EV_KEY, BTN_RIGHT, 0),
                ("syn",),
            ],
        )
        self.assertEqual(keyboard.events, [])

    def test_modifier_scroll_flushes_keyboard_then_pointer_then_releases(self) -> None:
        timeline: list[tuple[str, tuple[object, ...]]] = []

        class RecordingOutput:
            def __init__(self, label: str) -> None:
                self.label = label

            def write(self, event_type: int, code: int, value: int) -> None:
                timeline.append((self.label, (event_type, code, value)))

            def syn(self) -> None:
                timeline.append((self.label, ("syn",)))

        pointer = RecordingOutput("pointer")
        keyboard = RecordingOutput("keyboard")
        emitter = ActionEmitter(pointer, keyboard)

        action = parse_action("ctrl+scroll_up")
        self.assertEqual(action, ScrollAction(REL_WHEEL, 1, modifiers=(KEY_LEFTCTRL,)))
        self.assertEqual(format_action(action), "ctrl+scroll_up")
        self.assertEqual(
            format_action(parse_action("alt+shift+scroll_down")),
            "shift+alt+scroll_down",
        )

        emitter.emit(ActionInvocation(action))

        self.assertEqual(
            timeline,
            [
                ("keyboard", (EV_KEY, KEY_LEFTCTRL, 1)),
                ("keyboard", ("syn",)),
                ("pointer", (EV_REL, REL_WHEEL, 1)),
                ("pointer", ("syn",)),
                ("keyboard", (EV_KEY, KEY_LEFTCTRL, 0)),
                ("keyboard", ("syn",)),
            ],
        )

    def test_modifier_scroll_releases_modifier_if_pointer_fails(self) -> None:
        class FailingPointer(FakeOutput):
            def write(self, event_type: int, code: int, value: int) -> None:
                raise OSError("pointer failed")

        keyboard = FakeOutput()
        with self.assertRaisesRegex(OSError, "pointer failed"):
            ActionEmitter(FailingPointer(), keyboard).emit(
                ActionInvocation(parse_action("ctrl+scroll_down"))
            )

        self.assertEqual(
            keyboard.events,
            [
                (EV_KEY, KEY_LEFTCTRL, 1),
                ("syn",),
                (EV_KEY, KEY_LEFTCTRL, 0),
                ("syn",),
            ],
        )

    def test_parses_and_formats_hold_actions(self) -> None:
        self.assertEqual(
            parse_action("hold:space"), HoldAction("keyboard", (KEY_SPACE,))
        )
        self.assertEqual(
            parse_action("hold:alt"), HoldAction("keyboard", (KEY_LEFTALT,))
        )
        self.assertEqual(
            parse_action("hold:shift"), HoldAction("keyboard", (KEY_LEFTSHIFT,))
        )
        self.assertEqual(
            parse_action("hold:ctrl"), HoldAction("keyboard", (KEY_LEFTCTRL,))
        )
        self.assertEqual(
            parse_action("hold:middle_click"), HoldAction("pointer", (BTN_MIDDLE,))
        )
        self.assertEqual(format_action(parse_action("hold:space")), "hold:space")
        self.assertEqual(format_action(parse_action("hold:alt")), "hold:alt")
        self.assertEqual(
            format_action(parse_action("hold:middle_click")), "hold:middle_click"
        )

        for invalid in ("hold:", "hold:   ", "hold:not_a_key", "hold:a+b"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ActionError):
                    parse_action(invalid)

    def test_parses_and_formats_cycle_dial_actions(self) -> None:
        top = parse_action("cycle_top_dial")
        bottom = parse_action("cycle_bottom_dial")

        self.assertEqual(top, CycleDialModeAction("top_dial"))
        self.assertEqual(bottom, CycleDialModeAction("bottom_dial"))
        self.assertEqual(format_action(top), "cycle_top_dial")
        self.assertEqual(format_action(bottom), "cycle_bottom_dial")


if __name__ == "__main__":
    unittest.main()
