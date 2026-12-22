"""Persistent GUI-only preferences stored separately from config.toml."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal, Mapping

ThemeName = Literal["light", "dark"]
DEFAULT_THEME: ThemeName = "light"


def gui_preferences_path(
    *,
    home: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> Path:
    """Return ``$XDG_CONFIG_HOME/kamvas-bridge/gui.json`` (or ``~/.config/...``)."""

    env = os.environ if environment is None else environment
    resolved_home = Path.home() if home is None else home
    config_home = Path(env.get("XDG_CONFIG_HOME") or (resolved_home / ".config"))
    return config_home / "kamvas-bridge" / "gui.json"


def load_gui_theme(
    *,
    path: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> ThemeName:
    """Load the persisted GUI theme, defaulting to ``'light'``."""

    target = gui_preferences_path(environment=environment) if path is None else path
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DEFAULT_THEME
    if isinstance(data, dict) and data.get("theme") in ("light", "dark"):
        return data["theme"]
    return DEFAULT_THEME


def save_gui_theme(
    theme: ThemeName,
    *,
    path: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> Path | None:
    """Atomically save the GUI theme preference to ``gui.json``."""

    if theme not in ("light", "dark"):
        raise ValueError(f"unsupported theme: {theme!r}")
    target = gui_preferences_path(environment=environment) if path is None else path
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[str, object] = {}
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, ValueError):
            pass
        existing["theme"] = theme
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        try:
            temporary.write_text(
                json.dumps(existing, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            os.replace(temporary, target)
        except BaseException:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise
    except OSError:
        return None
    return target
