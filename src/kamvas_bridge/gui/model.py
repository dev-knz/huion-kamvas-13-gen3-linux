"""Headless configuration editing, validation, atomic TOML saving, and SIGHUP reload."""

from __future__ import annotations

import os
import signal
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ..actions import ActionError, format_action, parse_action
from ..config import (
    BUTTON_NAMES,
    ConfigError,
    RemapperConfig,
    load_config,
    parse_config,
    user_config_path,
)
from ..runtime_state import read_runtime_state_file
from ..service import SERVICE_NAME

BUTTON_ACTION_PRESETS: tuple[tuple[str, str], ...] = (
    ("Disabled", "disabled"),
    ("Undo (Ctrl+Z)", "ctrl+z"),
    ("Redo (Ctrl+Shift+Z)", "ctrl+shift+z"),
    ("Save (Ctrl+S)", "ctrl+s"),
    ("Space (Pan / Play)", "space"),
    ("Hold Space (Pan)", "hold:space"),
    ("Hold Alt (Eyedropper)", "hold:alt"),
    ("Hold Shift", "hold:shift"),
    ("Hold Ctrl", "hold:ctrl"),
    ("Middle Click", "middle_click"),
    ("Right Click", "right_click"),
    ("Hold Middle Click", "hold:middle_click"),
    ("Hold Right Click", "hold:right_click"),
    ("Cycle Top Dial Mode", "cycle_top_dial"),
    ("Cycle Bottom Dial Mode", "cycle_bottom_dial"),
)

DIAL_ACTION_PRESETS: tuple[tuple[str, str], ...] = (
    ("Scroll Up", "scroll_up"),
    ("Scroll Down", "scroll_down"),
    ("Scroll Left", "scroll_left"),
    ("Scroll Right", "scroll_right"),
    ("Ctrl + Scroll Up (Smooth Zoom In)", "ctrl+scroll_up"),
    ("Ctrl + Scroll Down (Smooth Zoom Out)", "ctrl+scroll_down"),
    ("Zoom In (Ctrl+Shift+=)", "zoom_in"),
    ("Zoom Out (Ctrl+-)", "zoom_out"),
    ("Brush Larger (])", "]"),
    ("Brush Smaller ([)", "["),
    ("Shift + Scroll Up", "shift+scroll_up"),
    ("Shift + Scroll Down", "shift+scroll_down"),
    ("Disabled", "disabled"),
)


def _toml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


@dataclass(slots=True)
class EditableDialMode:
    name: str
    clockwise: str
    counterclockwise: str
    step: int = 1


@dataclass(slots=True)
class EditableConfig:
    """Mutable GUI representation of ``config.toml``."""

    notifications_enabled: bool = True
    buttons: dict[str, str] = field(default_factory=dict)
    top_dial_modes: list[EditableDialMode] = field(default_factory=list)
    bottom_dial_modes: list[EditableDialMode] = field(default_factory=list)

    @classmethod
    def from_remapper_config(cls, config: RemapperConfig) -> EditableConfig:
        return cls(
            notifications_enabled=config.notifications.enabled,
            buttons={
                name: format_action(config.buttons[name]) for name in BUTTON_NAMES
            },
            top_dial_modes=[
                EditableDialMode(
                    name=mode.name,
                    clockwise=format_action(mode.clockwise),
                    counterclockwise=format_action(mode.counterclockwise),
                    step=mode.step,
                )
                for mode in config.top_dial.modes
            ],
            bottom_dial_modes=[
                EditableDialMode(
                    name=mode.name,
                    clockwise=format_action(mode.clockwise),
                    counterclockwise=format_action(mode.counterclockwise),
                    step=mode.step,
                )
                for mode in config.bottom_dial.modes
            ],
        )

    def to_toml(self) -> str:
        """Render clean TOML text (note: manual comments are not preserved)."""

        lines = [
            "# kamvas-bridge mappings (saved by kamvas-bridge gui)",
            "",
            "[notifications]",
            f"enabled = {'true' if self.notifications_enabled else 'false'}",
            "",
            "[buttons]",
        ]
        for name in BUTTON_NAMES:
            action_text = self.buttons.get(name, "disabled").strip()
            lines.append(f"{name} = {_toml_quote(action_text)}")

        for table_name, modes in (
            ("top_dial", self.top_dial_modes),
            ("bottom_dial", self.bottom_dial_modes),
        ):
            for mode in modes:
                lines.extend(
                    (
                        "",
                        f"[[{table_name}.modes]]",
                        f"name = {_toml_quote(mode.name.strip())}",
                        f"clockwise = {_toml_quote(mode.clockwise.strip())}",
                        f"counterclockwise = {_toml_quote(mode.counterclockwise.strip())}",
                        f"step = {int(mode.step)}",
                    )
                )
        lines.append("")
        return "\n".join(lines)

    def validate(self, *, source: str = "config.toml") -> RemapperConfig:
        """Validate this editable model through the canonical TOML parser."""

        return parse_config(self.to_toml(), source=source)


def load_editable_config(path: Path | None = None) -> tuple[EditableConfig, Path]:
    target = user_config_path() if path is None else path
    config = load_config(target)
    return EditableConfig.from_remapper_config(config), target


def save_config_atomic(
    editable: EditableConfig,
    *,
    path: Path | None = None,
) -> tuple[Path, RemapperConfig]:
    """Validate with ``parse_config`` and write ``config.toml`` atomically."""

    target = user_config_path() if path is None else path
    rendered = editable.to_toml()
    validated = parse_config(rendered, source=str(target))

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(rendered, encoding="utf-8", newline="\n")
        os.replace(temporary, target)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target, validated


def _find_service_main_pid() -> int | None:
    try:
        result = subprocess.run(
            [
                "systemctl",
                "--user",
                "show",
                "-p",
                "MainPID",
                "--value",
                SERVICE_NAME,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=2.0,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    try:
        pid = int(result.stdout.strip())
    except ValueError:
        return None
    return pid if pid > 0 else None


def resolve_daemon_pid(*, state_path: Path | None = None) -> int | None:
    """Resolve the active remapper PID from ``state.json`` or systemd."""

    state = read_runtime_state_file(path=state_path)
    if state is not None:
        raw_pid = state.get("pid")
        if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) and raw_pid > 0:
            return raw_pid
    return _find_service_main_pid()


def signal_daemon_reload(*, state_path: Path | None = None) -> tuple[bool, str]:
    """Send ``SIGHUP`` to the running remapper daemon, if active."""

    pid = resolve_daemon_pid(state_path=state_path)
    if pid is None:
        return False, "Daemon is not running (configuration saved for next start)."
    try:
        os.kill(pid, signal.SIGHUP)
    except ProcessLookupError:
        return False, "Daemon process is no longer running (configuration saved)."
    except PermissionError as error:
        return False, f"Cannot signal daemon PID {pid}: {error}"
    except OSError as error:
        return False, f"Failed to send SIGHUP to PID {pid}: {error}"
    return True, f"Configuration reloaded live (SIGHUP sent to PID {pid})."


_MODIFIER_ONLY_KEYS = frozenset(
    ("ctrl", "control", "shift", "alt", "super", "meta", "win", "altgr")
)
_MODIFIER_CANONICAL_ORDER = ("ctrl", "shift", "alt", "super")
_SHIFTED_SYMBOL_MAP: dict[str, str] = {
    "+": "=",
    "_": "-",
    "{": "[",
    "}": "]",
    ":": ";",
    '"': "'",
    "~": "`",
    "<": ",",
    ">": ".",
    "?": "/",
    "|": "\\",
}
_QT_KEY_NAME_ALIASES: dict[str, str] = {
    "return": "enter",
    "enter": "enter",
    "esc": "escape",
    "escape": "escape",
    "del": "delete",
    "delete": "delete",
    "backspace": "backspace",
    "tab": "tab",
    "backtab": "tab",
    "space": "space",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pgup": "pageup",
    "pagedown": "pagedown",
    "pgdown": "pagedown",
    "pgdn": "pagedown",
    "insert": "insert",
    "ins": "insert",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "plus": "=",
    "equal": "=",
    "minus": "-",
    "underscore": "-",
    "bracketleft": "[",
    "bracketright": "]",
    "braceleft": "[",
    "braceright": "]",
    "semicolon": ";",
    "colon": ";",
    "apostrophe": "'",
    "quotedbl": "'",
    "quoteleft": "`",
    "asciitilde": "`",
    "backslash": "\\",
    "bar": "\\",
    "comma": ",",
    "less": ",",
    "period": ".",
    "greater": ".",
    "slash": "/",
    "question": "/",
}


def format_recorded_shortcut(
    modifiers: Sequence[str],
    key_name: str,
) -> str | None:
    """Convert captured modifier names and a key name into a valid config shortcut.

    Returns ``None`` if the press is modifier-only or not supported by ``parse_action``.
    """

    cleaned_key = key_name.strip().casefold()
    if not cleaned_key or cleaned_key in _MODIFIER_ONLY_KEYS:
        return None

    mapped_key = _SHIFTED_SYMBOL_MAP.get(cleaned_key, cleaned_key)
    mapped_key = _QT_KEY_NAME_ALIASES.get(mapped_key, mapped_key)

    mod_set: set[str] = set()
    for raw_mod in modifiers:
        normalized = raw_mod.strip().casefold()
        if normalized == "control":
            normalized = "ctrl"
        elif normalized in ("meta", "win"):
            normalized = "super"
        if normalized in _MODIFIER_CANONICAL_ORDER:
            mod_set.add(normalized)

    parts = [mod for mod in _MODIFIER_CANONICAL_ORDER if mod in mod_set]
    parts.append(mapped_key)
    candidate = "+".join(parts)
    try:
        parsed = parse_action(candidate)
    except ActionError:
        return None
    return format_action(parsed)


def summarize_controls(editable: EditableConfig) -> list[tuple[str, str, str]]:
    """Return ``(control_id, label, mapped_summary)`` rows for the overview list."""

    def _dial_summary(modes: list[EditableDialMode]) -> str:
        if not modes:
            return "No modes"
        if len(modes) == 1:
            mode = modes[0]
            return f"{mode.name}: {mode.clockwise} / {mode.counterclockwise}"
        names = ", ".join(mode.name.strip() or f"Mode {i + 1}" for i, mode in enumerate(modes))
        return f"{len(modes)} modes: {names}"

    return [
        ("BTN_0", "B0 · Side 1", editable.buttons.get("BTN_0", "disabled")),
        ("BTN_1", "B1 · Side 2", editable.buttons.get("BTN_1", "disabled")),
        ("BTN_2", "B2 · Side 3", editable.buttons.get("BTN_2", "disabled")),
        ("BTN_3", "B3 · Side 4", editable.buttons.get("BTN_3", "disabled")),
        ("BTN_4", "B4 · Side 5", editable.buttons.get("BTN_4", "disabled")),
        ("top_dial", "Top Dial (turn)", _dial_summary(editable.top_dial_modes)),
        ("BTN_5", "Top Dial (press / B5)", editable.buttons.get("BTN_5", "disabled")),
        ("bottom_dial", "Bottom Dial (turn)", _dial_summary(editable.bottom_dial_modes)),
        ("BTN_6", "Bottom Dial (press / B6)", editable.buttons.get("BTN_6", "disabled")),
    ]


__all__ = [
    "BUTTON_ACTION_PRESETS",
    "ConfigError",
    "DIAL_ACTION_PRESETS",
    "EditableConfig",
    "EditableDialMode",
    "format_recorded_shortcut",
    "load_editable_config",
    "resolve_daemon_pid",
    "save_config_atomic",
    "signal_daemon_reload",
    "summarize_controls",
]
