"""Safe, reusable remapping actions and uinput emission."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Literal, Protocol

EV_KEY = 0x01
EV_REL = 0x02

REL_HWHEEL = 0x06
REL_WHEEL = 0x08

BTN_LEFT = 0x110
BTN_RIGHT = 0x111
BTN_MIDDLE = 0x112

KEY_ESC = 1
KEY_MINUS = 12
KEY_EQUAL = 13
KEY_BACKSPACE = 14
KEY_TAB = 15
KEY_LEFTBRACE = 26
KEY_RIGHTBRACE = 27
KEY_ENTER = 28
KEY_LEFTCTRL = 29
KEY_SEMICOLON = 39
KEY_APOSTROPHE = 40
KEY_GRAVE = 41
KEY_LEFTSHIFT = 42
KEY_BACKSLASH = 43
KEY_COMMA = 51
KEY_DOT = 52
KEY_SLASH = 53
KEY_LEFTALT = 56
KEY_SPACE = 57
KEY_F1 = 59
KEY_F10 = 68
KEY_F11 = 87
KEY_F12 = 88
KEY_HOME = 102
KEY_UP = 103
KEY_PAGEUP = 104
KEY_LEFT = 105
KEY_RIGHT = 106
KEY_END = 107
KEY_DOWN = 108
KEY_PAGEDOWN = 109
KEY_INSERT = 110
KEY_DELETE = 111
KEY_LEFTMETA = 125


class ActionError(ValueError):
    """Raised when a configured action is unsupported or malformed."""


@dataclass(frozen=True, slots=True)
class DisabledAction:
    """Consume a physical control without creating an output event."""


@dataclass(frozen=True, slots=True)
class ScrollAction:
    event_code: int
    value: int
    modifiers: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class MouseClickAction:
    button_code: int


@dataclass(frozen=True, slots=True)
class KeyboardShortcutAction:
    key_codes: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class HoldAction:
    target: Literal["keyboard", "pointer"]
    codes: tuple[int, ...]


Action = (
    DisabledAction
    | ScrollAction
    | MouseClickAction
    | KeyboardShortcutAction
    | HoldAction
)


@dataclass(frozen=True, slots=True)
class ActionInvocation:
    action: Action
    repeat: int = 1
    phase: Literal["trigger", "press", "release"] = "trigger"
    source: str | None = None

    def __post_init__(self) -> None:
        if self.repeat < 1:
            raise ValueError("action repeat must be at least one")


class UInputTarget(Protocol):
    def write(self, event_type: int, code: int, value: int) -> None: ...

    def syn(self) -> None: ...


_MODIFIER_CODES = {
    "ctrl": KEY_LEFTCTRL,
    "shift": KEY_LEFTSHIFT,
    "alt": KEY_LEFTALT,
    "super": KEY_LEFTMETA,
}
_MODIFIER_ALIASES = {
    "control": "ctrl",
    "meta": "super",
    "win": "super",
}
_MODIFIER_ORDER = ("ctrl", "shift", "alt", "super")

_KEY_CODES = {
    "escape": KEY_ESC,
    "minus": KEY_MINUS,
    "equal": KEY_EQUAL,
    "backspace": KEY_BACKSPACE,
    "tab": KEY_TAB,
    "leftbrace": KEY_LEFTBRACE,
    "rightbrace": KEY_RIGHTBRACE,
    "enter": KEY_ENTER,
    "semicolon": KEY_SEMICOLON,
    "apostrophe": KEY_APOSTROPHE,
    "grave": KEY_GRAVE,
    "backslash": KEY_BACKSLASH,
    "comma": KEY_COMMA,
    "dot": KEY_DOT,
    "slash": KEY_SLASH,
    "space": KEY_SPACE,
    "home": KEY_HOME,
    "up": KEY_UP,
    "pageup": KEY_PAGEUP,
    "left": KEY_LEFT,
    "right": KEY_RIGHT,
    "end": KEY_END,
    "down": KEY_DOWN,
    "pagedown": KEY_PAGEDOWN,
    "insert": KEY_INSERT,
    "delete": KEY_DELETE,
}
_KEY_ALIASES = {
    "esc": "escape",
    "return": "enter",
    "del": "delete",
    "pgup": "pageup",
    "pgdn": "pagedown",
    "-": "minus",
    "=": "equal",
    "[": "leftbrace",
    "]": "rightbrace",
    "lbracket": "leftbrace",
    "rbracket": "rightbrace",
    ";": "semicolon",
    "'": "apostrophe",
    "`": "grave",
    "backtick": "grave",
    "\\": "backslash",
    ",": "comma",
    ".": "dot",
    "period": "dot",
    "/": "slash",
}

_KEY_CODES.update(zip("1234567890", range(2, 12), strict=True))
_KEY_CODES.update(zip("qwertyuiop", range(16, 26), strict=True))
_KEY_CODES.update(zip("asdfghjkl", range(30, 39), strict=True))
_KEY_CODES.update(zip("zxcvbnm", range(44, 51), strict=True))
_KEY_CODES.update({f"f{number}": KEY_F1 + number - 1 for number in range(1, 11)})
_KEY_CODES.update({"f11": KEY_F11, "f12": KEY_F12})

SUPPORTED_KEY_CODES = frozenset((*_MODIFIER_CODES.values(), *_KEY_CODES.values()))

_SCROLL_DIRECTIONS: dict[str, tuple[int, int]] = {
    "scroll_up": (REL_WHEEL, 1),
    "scroll_down": (REL_WHEEL, -1),
    "scroll_left": (REL_HWHEEL, -1),
    "scroll_right": (REL_HWHEEL, 1),
}
_SCROLL_NAMES_BY_PAIR: dict[tuple[int, int], str] = {
    pair: name for name, pair in _SCROLL_DIRECTIONS.items()
}

_MOUSE_BUTTON_CODES: dict[str, int] = {
    "middle_click": BTN_MIDDLE,
    "right_click": BTN_RIGHT,
}
_MOUSE_BUTTON_NAMES: dict[int, str] = {
    code: name for name, code in _MOUSE_BUTTON_CODES.items()
}


def _parse_modifier_tokens(tokens: list[str], original_value: str) -> tuple[int, ...]:
    modifiers: set[str] = set()
    for original in tokens:
        token = _MODIFIER_ALIASES.get(original, original)
        if token not in _MODIFIER_CODES:
            raise ActionError(f"unknown modifier {original!r} in {original_value!r}")
        if token in modifiers:
            raise ActionError(f"duplicate modifier {original!r} in {original_value!r}")
        modifiers.add(token)
    return tuple(_MODIFIER_CODES[name] for name in _MODIFIER_ORDER if name in modifiers)


def parse_keyboard_shortcut(value: str) -> KeyboardShortcutAction:
    """Parse modifiers plus exactly one safe keyboard key."""

    tokens = [token.strip().casefold() for token in value.split("+")]
    if not tokens or any(not token for token in tokens):
        raise ActionError(
            f"invalid shortcut {value!r}; separate key names with '+'"
        )

    modifiers: set[str] = set()
    normal_key: int | None = None
    for original in tokens:
        token = _MODIFIER_ALIASES.get(original, original)
        if token in _MODIFIER_CODES:
            if token in modifiers:
                raise ActionError(f"duplicate modifier {original!r} in {value!r}")
            modifiers.add(token)
            continue

        token = _KEY_ALIASES.get(token, token)
        key_code = _KEY_CODES.get(token)
        if key_code is None:
            raise ActionError(f"unknown key or action {original!r} in {value!r}")
        if normal_key is not None:
            raise ActionError(
                f"shortcut {value!r} must contain exactly one non-modifier key"
            )
        normal_key = key_code

    if normal_key is None:
        raise ActionError(
            f"shortcut {value!r} must contain one non-modifier key"
        )
    ordered_modifiers = tuple(
        _MODIFIER_CODES[name] for name in _MODIFIER_ORDER if name in modifiers
    )
    return KeyboardShortcutAction((*ordered_modifiers, normal_key))


def parse_hold_action(target_value: str, *, original_value: str | None = None) -> HoldAction:
    """Parse a hold:<key/modifier/mouse_button> action."""

    label = original_value if original_value is not None else f"hold:{target_value}"
    normalized = target_value.strip().casefold()
    if not normalized:
        raise ActionError(f"hold action {label!r} requires a key, modifier, or mouse button")

    if normalized in _MOUSE_BUTTON_CODES:
        return HoldAction("pointer", (_MOUSE_BUTTON_CODES[normalized],))

    tokens = [token.strip().casefold() for token in normalized.split("+")]
    if not tokens or any(not token for token in tokens):
        raise ActionError(f"invalid hold action {label!r}")

    modifiers: set[str] = set()
    normal_key: int | None = None
    for original in tokens:
        token = _MODIFIER_ALIASES.get(original, original)
        if token in _MODIFIER_CODES:
            if token in modifiers:
                raise ActionError(f"duplicate modifier {original!r} in {label!r}")
            modifiers.add(token)
            continue

        token = _KEY_ALIASES.get(token, token)
        key_code = _KEY_CODES.get(token)
        if key_code is None:
            raise ActionError(f"unknown key or action {original!r} in {label!r}")
        if normal_key is not None:
            raise ActionError(
                f"hold action {label!r} may contain at most one non-modifier key"
            )
        normal_key = key_code

    ordered_modifiers = tuple(
        _MODIFIER_CODES[name] for name in _MODIFIER_ORDER if name in modifiers
    )
    codes = (*ordered_modifiers, normal_key) if normal_key is not None else ordered_modifiers
    if not codes:
        raise ActionError(f"hold action {label!r} requires a key or modifier")
    return HoldAction("keyboard", codes)


_SPECIAL_ACTIONS: dict[str, Action] = {
    "disabled": DisabledAction(),
    # These signs preserve the existing REL_WHEEL pass-through behavior.
    "scroll_up": ScrollAction(REL_WHEEL, 1),
    "scroll_down": ScrollAction(REL_WHEEL, -1),
    "scroll_left": ScrollAction(REL_HWHEEL, -1),
    "scroll_right": ScrollAction(REL_HWHEEL, 1),
    "middle_click": MouseClickAction(BTN_MIDDLE),
    "right_click": MouseClickAction(BTN_RIGHT),
    "zoom_in": KeyboardShortcutAction((KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_EQUAL)),
    "zoom_out": KeyboardShortcutAction((KEY_LEFTCTRL, KEY_MINUS)),
}


def parse_action(value: str) -> Action:
    if not isinstance(value, str):
        raise ActionError("action must be a string")
    normalized = value.strip().casefold()
    if not normalized:
        raise ActionError("action cannot be empty")
    if normalized.startswith("hold:"):
        return parse_hold_action(normalized[5:], original_value=value)
    special = _SPECIAL_ACTIONS.get(normalized)
    if special is not None:
        return special

    if "+" in normalized:
        tokens = [token.strip().casefold() for token in normalized.split("+")]
        if not tokens or any(not token for token in tokens):
            raise ActionError(
                f"invalid shortcut {value!r}; separate key names with '+'"
            )
        if tokens[-1] in _SCROLL_DIRECTIONS:
            event_code, scroll_value = _SCROLL_DIRECTIONS[tokens[-1]]
            modifiers = _parse_modifier_tokens(tokens[:-1], value)
            return ScrollAction(event_code, scroll_value, modifiers=modifiers)

    return parse_keyboard_shortcut(normalized)


_SPECIAL_ACTION_NAMES: dict[Action, str] = {
    action: name for name, action in _SPECIAL_ACTIONS.items()
}
_CODE_NAMES: dict[int, str] = {
    **{code: name for name, code in _KEY_CODES.items()},
    **{code: name for name, code in _MODIFIER_CODES.items()},
}


def format_action(action: Action) -> str:
    """Format a parsed action into a concise human-readable label."""

    special = _SPECIAL_ACTION_NAMES.get(action)
    if special is not None:
        return special
    if isinstance(action, ScrollAction):
        base = _SCROLL_NAMES_BY_PAIR.get(
            (action.event_code, action.value),
            f"scroll({action.event_code}:{action.value:+d})",
        )
        if action.modifiers:
            prefix = "+".join(
                _CODE_NAMES.get(code, str(code)) for code in action.modifiers
            )
            return f"{prefix}+{base}"
        return base
    if isinstance(action, MouseClickAction):
        return _MOUSE_BUTTON_NAMES.get(
            action.button_code, f"mouse({action.button_code})"
        )
    if isinstance(action, KeyboardShortcutAction):
        return "+".join(_CODE_NAMES.get(code, str(code)) for code in action.key_codes)
    if isinstance(action, HoldAction):
        if action.target == "pointer" and len(action.codes) == 1:
            label = _MOUSE_BUTTON_NAMES.get(action.codes[0], str(action.codes[0]))
        else:
            label = "+".join(_CODE_NAMES.get(code, str(code)) for code in action.codes)
        return f"hold:{label}"
    return repr(action)


@dataclass(slots=True)
class ActionEmitter:
    """Emit complete actions to separate pointer and keyboard devices."""

    pointer: UInputTarget
    keyboard: UInputTarget

    def emit(self, invocation: ActionInvocation) -> None:
        for _ in range(invocation.repeat):
            self._emit_once(invocation.action)

    def _emit_once(self, action: Action) -> None:
        if isinstance(action, DisabledAction):
            return
        if isinstance(action, ScrollAction):
            self._emit_scroll(action)
            return
        if isinstance(action, MouseClickAction):
            self._emit_mouse_click(action)
            return
        if isinstance(action, KeyboardShortcutAction):
            self._emit_keyboard(action)
            return

    def _emit_scroll(self, action: ScrollAction) -> None:
        if not action.modifiers:
            self.pointer.write(EV_REL, action.event_code, action.value)
            self.pointer.syn()
            return

        pressed: list[int] = []
        try:
            for key_code in action.modifiers:
                pressed.append(key_code)
                self.keyboard.write(EV_KEY, key_code, 1)
            self.keyboard.syn()
            self.pointer.write(EV_REL, action.event_code, action.value)
            self.pointer.syn()
        finally:
            self._release_codes(self.keyboard, pressed)

    def _emit_mouse_click(self, action: MouseClickAction) -> None:
        pressed: list[int] = []
        try:
            pressed.append(action.button_code)
            self.pointer.write(EV_KEY, action.button_code, 1)
            self.pointer.syn()
        finally:
            self._release_codes(self.pointer, pressed)

    def _emit_keyboard(self, action: KeyboardShortcutAction) -> None:
        pressed: list[int] = []
        try:
            for key_code in action.key_codes:
                # Track before write so an asynchronous shutdown still attempts
                # a matching release for the key being emitted.
                pressed.append(key_code)
                self.keyboard.write(EV_KEY, key_code, 1)
            self.keyboard.syn()
        finally:
            self._release_codes(self.keyboard, pressed)

    def _release_codes(self, target: UInputTarget, pressed: list[int]) -> None:
        active_error = sys.exception()
        release_error: Exception | None = None
        for key_code in reversed(pressed):
            try:
                target.write(EV_KEY, key_code, 0)
            except Exception as error:  # pragma: no cover - real device failure
                release_error = release_error or error
        if pressed:
            try:
                target.syn()
            except Exception as error:  # pragma: no cover - real device failure
                release_error = release_error or error
        if active_error is None and release_error is not None:
            raise release_error
