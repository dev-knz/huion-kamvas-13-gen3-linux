"""XDG-aware TOML configuration for physical controls and logical actions."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from .actions import (
    Action,
    ActionError,
    CycleDialModeAction,
    HoldAction,
    parse_action,
)

BUTTON_NAMES = tuple(f"BTN_{number}" for number in range(7))
SIMPLE_DIAL_KEYS = ("clockwise", "counterclockwise", "step")
DIAL_MODE_KEYS = ("name", "clockwise", "counterclockwise", "step")
NOTIFICATION_KEYS = ("enabled",)
ALLOWED_TABLES = frozenset(("notifications", "buttons", "top_dial", "bottom_dial"))

DEFAULT_BUTTON_ACTIONS: dict[str, str] = {
    "BTN_0": "ctrl+z",
    "BTN_1": "disabled",
    "BTN_2": "disabled",
    "BTN_3": "disabled",
    "BTN_4": "disabled",
    "BTN_5": "cycle_top_dial",
    "BTN_6": "cycle_bottom_dial",
}

DEFAULT_DIAL_MODES: dict[str, tuple[dict[str, object], ...]] = {
    # Positive REL_WHEEL is clockwise in the confirmed GS1333 protocol model;
    # mapping it to scroll_up preserves the physically tested pass-through sign.
    "top_dial": (
        {
            "name": "Scroll",
            "clockwise": "scroll_up",
            "counterclockwise": "scroll_down",
            "step": 1,
        },
        {
            "name": "Zoom",
            "clockwise": "ctrl+scroll_up",
            "counterclockwise": "ctrl+scroll_down",
            "step": 1,
        },
    ),
    "bottom_dial": (
        {
            "name": "Zoom",
            "clockwise": "zoom_in",
            "counterclockwise": "zoom_out",
            "step": 1,
        },
        {
            "name": "Brush Size",
            "clockwise": "]",
            "counterclockwise": "[",
            "step": 1,
        },
    ),
}

DEFAULT_CONFIG_TEXT = """# kamvas-bridge mappings
# Shortcuts are case-insensitive: modifiers joined with one key using '+'.

[notifications]
enabled = true

[buttons]
BTN_0 = "ctrl+z"
BTN_1 = "disabled"
BTN_2 = "disabled"
BTN_3 = "disabled"
BTN_4 = "disabled"
BTN_5 = "cycle_top_dial"
BTN_6 = "cycle_bottom_dial"

[[top_dial.modes]]
name = "Scroll"
clockwise = "scroll_up"
counterclockwise = "scroll_down"
step = 1

[[top_dial.modes]]
name = "Zoom"
clockwise = "ctrl+scroll_up"
counterclockwise = "ctrl+scroll_down"
step = 1

[[bottom_dial.modes]]
name = "Zoom"
clockwise = "zoom_in"
counterclockwise = "zoom_out"
step = 1

[[bottom_dial.modes]]
name = "Brush Size"
clockwise = "]"
counterclockwise = "["
step = 1
"""


class ConfigError(ValueError):
    """Raised when the user configuration is unreadable or invalid."""


@dataclass(frozen=True, slots=True)
class NotificationConfig:
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class DialMode:
    name: str
    clockwise: Action
    counterclockwise: Action
    step: int = 1

    def __post_init__(self) -> None:
        if self.step < 1:
            raise ValueError("dial step must be at least one")


@dataclass(frozen=True, slots=True)
class DialMapping:
    modes: tuple[DialMode, ...]

    def __post_init__(self) -> None:
        if not self.modes:
            raise ValueError("dial mapping must define at least one mode")

    @property
    def name(self) -> str:
        return self.modes[0].name

    @property
    def clockwise(self) -> Action:
        return self.modes[0].clockwise

    @property
    def counterclockwise(self) -> Action:
        return self.modes[0].counterclockwise

    @property
    def step(self) -> int:
        return self.modes[0].step

    def mode_at(self, index: int) -> DialMode:
        return self.modes[index % len(self.modes)]


@dataclass(frozen=True, slots=True)
class RemapperConfig:
    buttons: Mapping[str, Action]
    top_dial: DialMapping
    bottom_dial: DialMapping
    notifications: NotificationConfig = field(default_factory=NotificationConfig)


def user_config_path(
    *,
    home: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> Path:
    environment = os.environ if environment is None else environment
    home = Path.home() if home is None else home
    config_home = Path(environment.get("XDG_CONFIG_HOME") or (home / ".config"))
    return config_home / "kamvas-bridge" / "config.toml"


def _action(value: object, location: str, *, allow_button_only: bool = True) -> Action:
    if not isinstance(value, str):
        raise ConfigError(f"{location} must be a string action")
    try:
        action = parse_action(value)
    except ActionError as error:
        raise ConfigError(f"{location}: {error}") from error
    if not allow_button_only and isinstance(action, (HoldAction, CycleDialModeAction)):
        raise ConfigError(f"{location}: action is only supported on buttons")
    return action


def _parse_step(value: object, location: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(f"{location} must be an integer >= 1")
    return value


def _parse_notifications(document: dict[str, object], source: str) -> NotificationConfig:
    raw = document.get("notifications")
    if raw is None:
        return NotificationConfig(enabled=True)
    if not isinstance(raw, dict):
        raise ConfigError(f"{source}: [notifications] must be a TOML table")
    unknown = sorted(set(raw) - set(NOTIFICATION_KEYS))
    if unknown:
        raise ConfigError(
            f"{source}: unknown [notifications] setting(s): {', '.join(unknown)}"
        )
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ConfigError(f"{source} [notifications].enabled must be a boolean")
    return NotificationConfig(enabled=enabled)


def _parse_buttons(document: dict[str, object], source: str) -> Mapping[str, Action]:
    raw = document.get("buttons", {})
    if not isinstance(raw, dict):
        raise ConfigError(f"{source}: [buttons] must be a TOML table")
    unknown = sorted(set(raw) - set(BUTTON_NAMES))
    if unknown:
        raise ConfigError(
            f"{source}: unknown [buttons] setting(s): {', '.join(unknown)}"
        )
    merged: dict[str, object] = dict(DEFAULT_BUTTON_ACTIONS)
    merged.update(raw)
    return MappingProxyType(
        {
            name: _action(merged[name], f"{source} [buttons].{name}")
            for name in BUTTON_NAMES
        }
    )


def _parse_dial_mode(
    raw_mode: object,
    location: str,
    *,
    default_name: str,
    defaults: Mapping[str, object] | None = None,
) -> DialMode:
    if not isinstance(raw_mode, dict):
        raise ConfigError(f"{location} must be a TOML table")
    unknown = sorted(set(raw_mode) - set(DIAL_MODE_KEYS))
    if unknown:
        raise ConfigError(
            f"{location}: unknown setting(s): {', '.join(unknown)}"
        )

    merged: dict[str, object] = dict(defaults) if defaults is not None else {}
    merged.update(raw_mode)

    name_raw = merged.get("name", default_name)
    if not isinstance(name_raw, str) or not name_raw.strip():
        raise ConfigError(f"{location}.name must be a non-empty string")
    if "clockwise" not in merged:
        raise ConfigError(f"{location}.clockwise is required")
    if "counterclockwise" not in merged:
        raise ConfigError(f"{location}.counterclockwise is required")

    step = _parse_step(merged.get("step", 1), f"{location}.step")
    return DialMode(
        name=name_raw.strip(),
        clockwise=_action(
            merged["clockwise"], f"{location}.clockwise", allow_button_only=False
        ),
        counterclockwise=_action(
            merged["counterclockwise"],
            f"{location}.counterclockwise",
            allow_button_only=False,
        ),
        step=step,
    )


def _parse_dial(
    document: dict[str, object], table_name: str, source: str
) -> DialMapping:
    default_modes = DEFAULT_DIAL_MODES[table_name]
    raw = document.get(table_name)
    if raw is None:
        return DialMapping(
            tuple(
                _parse_dial_mode(
                    mode,
                    f"{source} [{table_name}].modes[{index}]",
                    default_name=f"Mode {index + 1}",
                )
                for index, mode in enumerate(default_modes)
            )
        )
    if not isinstance(raw, dict):
        raise ConfigError(f"{source}: [{table_name}] must be a TOML table")

    has_modes = "modes" in raw
    simple_present = set(raw) & set(SIMPLE_DIAL_KEYS)
    unknown = sorted(set(raw) - (set(SIMPLE_DIAL_KEYS) | {"modes"}))
    if unknown:
        raise ConfigError(
            f"{source}: unknown [{table_name}] setting(s): {', '.join(unknown)}"
        )
    if has_modes and simple_present:
        raise ConfigError(
            f"{source}: [{table_name}] cannot mix 'modes' with "
            f"{', '.join(sorted(simple_present))}"
        )

    if has_modes:
        modes_raw = raw["modes"]
        if not isinstance(modes_raw, list) or not modes_raw:
            raise ConfigError(
                f"{source}: [[{table_name}.modes]] must be a non-empty list of tables"
            )
        parsed_modes = tuple(
            _parse_dial_mode(
                entry,
                f"{source} [[{table_name}.modes]][{index}]",
                default_name=f"Mode {index + 1}",
            )
            for index, entry in enumerate(modes_raw)
        )
        return DialMapping(parsed_modes)

    # Simple [top_dial] / [bottom_dial] table: merge missing directions with mode 0 defaults.
    base_default = default_modes[0]
    mode = _parse_dial_mode(
        raw,
        f"{source} [{table_name}]",
        default_name=str(base_default["name"]),
        defaults=base_default,
    )
    return DialMapping((mode,))


def parse_config(text: str, *, source: str = "config.toml") -> RemapperConfig:
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{source}: invalid TOML: {error}") from error

    unknown_tables = sorted(set(document) - ALLOWED_TABLES)
    if unknown_tables:
        raise ConfigError(f"{source}: unknown table(s): {', '.join(unknown_tables)}")

    return RemapperConfig(
        buttons=_parse_buttons(document, source),
        top_dial=_parse_dial(document, "top_dial", source),
        bottom_dial=_parse_dial(document, "bottom_dial", source),
        notifications=_parse_notifications(document, source),
    )


def default_config() -> RemapperConfig:
    return parse_config(DEFAULT_CONFIG_TEXT, source="built-in defaults")


def load_config(path: Path | None = None) -> RemapperConfig:
    path = user_config_path() if path is None else path
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default_config()
    except OSError as error:
        raise ConfigError(f"cannot read {path}: {error}") from error
    return parse_config(text, source=str(path))


def ensure_user_config(path: Path | None = None) -> tuple[Path, bool]:
    """Create the documented defaults once, never replacing user content."""

    path = user_config_path() if path is None else path
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(DEFAULT_CONFIG_TEXT)
    except FileExistsError:
        load_config(path)
        return path, False
    except OSError as error:
        raise ConfigError(f"cannot create {path}: {error}") from error
    return path, True
