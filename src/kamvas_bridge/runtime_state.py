"""Mutable runtime state isolated from immutable remapper configuration."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Mapping

if TYPE_CHECKING:
    from .actions import DialName, HoldAction
    from .config import DialMapping, DialMode, RemapperConfig

TargetName = Literal["keyboard", "pointer"]
DIAL_NAMES: tuple[DialName, ...] = ("top_dial", "bottom_dial")


def runtime_state_path(
    *, environment: Mapping[str, str] | None = None
) -> Path | None:
    """Return ``$XDG_RUNTIME_DIR/kamvas-bridge/state.json`` or None if unset."""

    env = os.environ if environment is None else environment
    runtime_dir = env.get("XDG_RUNTIME_DIR")
    if not runtime_dir:
        return None
    return Path(runtime_dir) / "kamvas-bridge" / "state.json"


def read_runtime_state_file(
    *,
    path: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> dict[str, object] | None:
    """Read and parse ``state.json`` if present and valid; otherwise return None."""

    target = runtime_state_path(environment=environment) if path is None else path
    if target is None:
        return None
    try:
        raw = target.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_runtime_state_file(
    payload: Mapping[str, object],
    *,
    path: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> Path | None:
    """Atomically write ``state.json`` with user-only permissions (0600)."""

    target = runtime_state_path(environment=environment) if path is None else path
    if target is None:
        return None
    try:
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(target.parent, 0o700)
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(payload, stream, indent=2, sort_keys=True)
                stream.write("\n")
        except BaseException:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        os.replace(temporary, target)
    except OSError:
        return None
    return target


def remove_runtime_state_file(
    *,
    path: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> None:
    """Remove ``state.json`` cleanly on daemon shutdown."""

    target = runtime_state_path(environment=environment) if path is None else path
    if target is None:
        return
    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass


@dataclass(slots=True)
class RuntimeState:
    """Track active holds, ref-counted keys, dial modes, and step accumulators."""

    _held_by_button: dict[str, HoldAction] = field(default_factory=dict)
    _ref_counts: dict[tuple[TargetName, int], int] = field(default_factory=dict)
    _press_order: list[tuple[TargetName, int]] = field(default_factory=list)
    _dial_mode_indices: dict[DialName, int] = field(
        default_factory=lambda: {"top_dial": 0, "bottom_dial": 0}
    )
    _dial_accumulators: dict[DialName, int] = field(
        default_factory=lambda: {"top_dial": 0, "bottom_dial": 0}
    )
    _connected_devices: set[Path] = field(default_factory=set)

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

    def _dial_mapping(self, config: RemapperConfig, dial: DialName) -> DialMapping:
        return config.top_dial if dial == "top_dial" else config.bottom_dial

    def active_dial_mode(
        self, config: RemapperConfig, dial: DialName
    ) -> tuple[int, DialMode]:
        """Return ``(index, DialMode)`` for the dial's current mode."""

        mapping = self._dial_mapping(config, dial)
        index = self._dial_mode_indices.get(dial, 0)
        if index < 0 or index >= len(mapping.modes):
            index = 0
            self._dial_mode_indices[dial] = 0
        return index, mapping.modes[index]

    def cycle_dial_mode(
        self, config: RemapperConfig, dial: DialName
    ) -> tuple[int, DialMode] | None:
        """Advance to the next dial mode and reset its step accumulator.

        Returns ``None`` (silent no-op) when the dial has only one mode.
        """

        mapping = self._dial_mapping(config, dial)
        if len(mapping.modes) <= 1:
            return None
        current, _ = self.active_dial_mode(config, dial)
        next_index = (current + 1) % len(mapping.modes)
        self._dial_mode_indices[dial] = next_index
        self._dial_accumulators[dial] = 0
        return next_index, mapping.modes[next_index]

    def consume_dial_delta(
        self, config: RemapperConfig, dial: DialName, delta: int
    ) -> tuple[DialMode, int]:
        """Apply ``delta`` to the active mode's step divisor and return ``(mode, triggers)``.

        Resets the accumulator whenever the rotation direction reverses.
        """

        _, mode = self.active_dial_mode(config, dial)
        if delta == 0:
            return mode, 0
        if mode.step <= 1:
            self._dial_accumulators[dial] = 0
            return mode, delta

        accumulator = self._dial_accumulators.get(dial, 0)
        if accumulator != 0 and (accumulator > 0) != (delta > 0):
            accumulator = 0
        accumulator += delta
        triggers = int(accumulator / mode.step)
        self._dial_accumulators[dial] = accumulator - triggers * mode.step
        return mode, triggers

    def apply_config_reload(self, new_config: RemapperConfig) -> None:
        """Adjust dial indices for ``new_config`` and reset step accumulators."""

        for dial in DIAL_NAMES:
            mapping = self._dial_mapping(new_config, dial)
            if self._dial_mode_indices.get(dial, 0) >= len(mapping.modes):
                self._dial_mode_indices[dial] = 0
            self._dial_accumulators[dial] = 0

    def set_connected_devices(self, devices: set[Path]) -> None:
        self._connected_devices = set(devices)

    def snapshot(
        self,
        config: RemapperConfig,
        *,
        pid: int | None = None,
        status: str = "running",
    ) -> dict[str, object]:
        """Build a JSON-serializable read-only snapshot for ``state.json``."""

        dials: dict[str, dict[str, object]] = {}
        for dial in DIAL_NAMES:
            mapping = self._dial_mapping(config, dial)
            index, mode = self.active_dial_mode(config, dial)
            dials[dial] = {
                "mode_index": index,
                "mode_name": mode.name,
                "mode_count": len(mapping.modes),
                "step": mode.step,
            }
        devices = sorted(str(path) for path in self._connected_devices)
        return {
            "pid": os.getpid() if pid is None else pid,
            "status": status,
            "connected": bool(devices),
            "devices": devices,
            "dials": dials,
        }
