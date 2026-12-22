"""Mutable runtime state isolated from immutable remapper configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .actions import HoldAction

TargetName = Literal["keyboard", "pointer"]


@dataclass(slots=True)
class RuntimeState:
    """Track active holds and ref-counted virtual key/button states."""

    _held_by_button: dict[str, HoldAction] = field(default_factory=dict)
    _ref_counts: dict[tuple[TargetName, int], int] = field(default_factory=dict)
    _press_order: list[tuple[TargetName, int]] = field(default_factory=list)

    def acquire_code(self, target: TargetName, code: int) -> bool:
        """Increment ref-count for ``(target, code)``; return True on 0 -> 1."""

        key = (target, code)
        count = self._ref_counts.get(key, 0)
        self._ref_counts[key] = count + 1
        if count == 0:
            self._press_order.append(key)
            return True
        return False

    def release_code(self, target: TargetName, code: int) -> bool:
        """Decrement ref-count for ``(target, code)``; return True on 1 -> 0."""

        key = (target, code)
        count = self._ref_counts.get(key, 0)
        if count <= 0:
            return False
        if count == 1:
            del self._ref_counts[key]
            try:
                self._press_order.remove(key)
            except ValueError:
                pass
            return True
        self._ref_counts[key] = count - 1
        return False

    def begin_button_hold(self, button_name: str, action: HoldAction) -> bool:
        """Register a physical button hold; return False if already held."""

        if button_name in self._held_by_button:
            return False
        self._held_by_button[button_name] = action
        return True

    def rollback_button_hold(self, button_name: str) -> None:
        """Remove a button hold registration without altering ref-counts."""

        self._held_by_button.pop(button_name, None)

    def end_button_hold(self, button_name: str) -> HoldAction | None:
        """Pop and return the active hold for ``button_name``, if any."""

        return self._held_by_button.pop(button_name, None)

    def has_active_holds(self) -> bool:
        """Return True if any virtual key or button is currently held."""

        return bool(self._ref_counts or self._held_by_button)

    def active_buttons(self) -> frozenset[str]:
        """Return the names of physical buttons currently holding actions."""

        return frozenset(self._held_by_button)

    def drain_all(self) -> tuple[list[int], list[int]]:
        """Clear all hold state and return ``(keyboard_codes, pointer_codes)`` to release.

        Codes are returned in reverse acquisition order so modifiers are released
        after keys that were pressed later.
        """

        keyboard_codes: list[int] = []
        pointer_codes: list[int] = []
        for target, code in reversed(self._press_order):
            if self._ref_counts.get((target, code), 0) > 0:
                if target == "keyboard":
                    keyboard_codes.append(code)
                else:
                    pointer_codes.append(code)
        self._held_by_button.clear()
        self._ref_counts.clear()
        self._press_order.clear()
        return keyboard_codes, pointer_codes
