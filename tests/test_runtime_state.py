import unittest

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
from kamvas_bridge.runtime_state import RuntimeState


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


if __name__ == "__main__":
    unittest.main()
