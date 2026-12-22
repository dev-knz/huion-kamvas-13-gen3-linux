"""Headless compositor, live-state, and read-only stylus discovery helpers for the GUI."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from ..diagnostics import (
    INPUT_CLASS_ROOT,
    INPUT_DEVICE_ROOT,
    KEYPAD_PRODUCT_ID,
    KEYPAD_VENDOR_ID,
    _parse_capability_bitmap,
)
from ..hyprland import HyprlandError, configure_hyprland
from ..runtime_state import read_runtime_state_file

ABS_PRESSURE = 0x18
_NIRI_OUTPUT_HEADER = re.compile(r'^Output\s+".*?"\s+\(([^)]+)\)\s*$')


@dataclass(frozen=True, slots=True)
class MonitorDiscovery:
    compositor: str
    outputs: tuple[str, ...]
    detail: str


@dataclass(frozen=True, slots=True)
class DialLiveState:
    mode_name: str
    mode_index: int
    mode_count: int
    step: int

    def format_label(self) -> str:
        return f"{self.mode_name} ({self.mode_index + 1}/{self.mode_count})"


@dataclass(frozen=True, slots=True)
class LiveStateSummary:
    running: bool
    connected: bool
    pid: int | None
    devices: tuple[str, ...]
    top_dial: DialLiveState | None
    bottom_dial: DialLiveState | None


def _run_tool(command: list[str], *, timeout: float = 2.5) -> str | None:
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def parse_hyprland_monitors(raw_json: str) -> list[str]:
    try:
        data = json.loads(raw_json)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    names: list[str] = []
    for entry in data:
        if isinstance(entry, dict):
            name = entry.get("name")
            if isinstance(name, str) and name.strip():
                names.append(name.strip())
    return names


def parse_niri_outputs(raw_text: str) -> list[str]:
    """Parse outputs from either ``niri msg -j outputs`` or ``niri msg outputs``."""

    stripped = raw_text.strip()
    if not stripped:
        return []
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, dict):
            return sorted(str(key) for key in data if isinstance(key, str) and key.strip())

    names: list[str] = []
    for line in stripped.splitlines():
        match = _NIRI_OUTPUT_HEADER.match(line.strip())
        if match is not None:
            names.append(match.group(1).strip())
    return names


def detect_compositor_monitors(
    *, environment: Mapping[str, str] | None = None
) -> MonitorDiscovery:
    """Detect active monitors via Hyprland or niri without using a shell."""

    env = os.environ if environment is None else environment
    desktop = " ".join(
        (
            env.get("XDG_CURRENT_DESKTOP", ""),
            env.get("XDG_SESSION_DESKTOP", ""),
        )
    ).lower()

    prefer_niri = bool(env.get("NIRI_SOCKET")) or "niri" in desktop
    prefer_hypr = bool(env.get("HYPRLAND_INSTANCE_SIGNATURE")) or "hyprland" in desktop

    probes = (
        ("niri", _probe_niri) if prefer_niri and not prefer_hypr else ("hyprland", _probe_hyprland),
        ("hyprland", _probe_hyprland) if prefer_niri and not prefer_hypr else ("niri", _probe_niri),
    )

    for compositor, probe in probes:
        outputs = probe()
        if outputs is not None:
            detail = (
                f"Detected {len(outputs)} output(s) via {compositor}."
                if outputs
                else f"{compositor} responded, but no active outputs were reported."
            )
            return MonitorDiscovery(
                compositor=compositor,
                outputs=tuple(outputs),
                detail=detail,
            )

    return MonitorDiscovery(
        compositor="unknown",
        outputs=(),
        detail="Neither Hyprland (hyprctl) nor niri (niri msg) is active or available.",
    )


def _probe_hyprland() -> list[str] | None:
    binary = shutil.which("hyprctl")
    if binary is None:
        return None
    output = _run_tool([binary, "-j", "monitors"])
    if output is None:
        return None
    return parse_hyprland_monitors(output)


def _probe_niri() -> list[str] | None:
    binary = shutil.which("niri")
    if binary is None:
        return None
    for args in ([binary, "msg", "-j", "outputs"], [binary, "msg", "outputs"]):
        output = _run_tool(args)
        if output is not None:
            parsed = parse_niri_outputs(output)
            if parsed:
                return parsed
    return None


def apply_hyprland_monitor(output: str) -> tuple[bool, str]:
    try:
        paths = configure_hyprland(output)
    except HyprlandError as error:
        return False, str(error)
    return True, f"Hyprland stylus mapped to {output} ({paths.fragment})."


def render_niri_snippet(output: str) -> str:
    return (
        "input {\n"
        "    tablet {\n"
        f'        map-to-output "{output}"\n'
        "    }\n"
        "}\n"
    )


def _parse_dial_live(raw: object) -> DialLiveState | None:
    if not isinstance(raw, dict):
        return None
    mode_name = raw.get("mode_name")
    mode_index = raw.get("mode_index")
    mode_count = raw.get("mode_count")
    step = raw.get("step", 1)
    if (
        not isinstance(mode_name, str)
        or not isinstance(mode_index, int)
        or not isinstance(mode_count, int)
        or not isinstance(step, int)
    ):
        return None
    return DialLiveState(
        mode_name=mode_name,
        mode_index=mode_index,
        mode_count=mode_count,
        step=step,
    )


def read_live_state_summary(
    *,
    state_path: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> LiveStateSummary:
    """Parse ``state.json`` into a typed summary; degrade cleanly if absent."""

    data = read_runtime_state_file(path=state_path, environment=environment)
    if data is None:
        return LiveStateSummary(
            running=False,
            connected=False,
            pid=None,
            devices=(),
            top_dial=None,
            bottom_dial=None,
        )

    status = data.get("status")
    raw_pid = data.get("pid")
    pid = raw_pid if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) else None
    raw_devices = data.get("devices")
    devices = (
        tuple(str(item) for item in raw_devices if isinstance(item, str))
        if isinstance(raw_devices, list)
        else ()
    )
    dials = data.get("dials")
    top_dial = _parse_dial_live(dials.get("top_dial")) if isinstance(dials, dict) else None
    bottom_dial = _parse_dial_live(dials.get("bottom_dial")) if isinstance(dials, dict) else None
    return LiveStateSummary(
        running=(status == "running"),
        connected=bool(data.get("connected")),
        pid=pid,
        devices=devices,
        top_dial=top_dial,
        bottom_dial=bottom_dial,
    )


def find_stylus_event_devices(
    *,
    root: Path = INPUT_CLASS_ROOT,
    dev_root: Path = INPUT_DEVICE_ROOT,
) -> list[tuple[Path, str]]:
    """Locate GS1333 stylus evdev nodes exposing ``ABS_PRESSURE`` (read-only discovery)."""

    if not root.exists():
        return []

    matches: list[tuple[int, Path, str]] = []
    for event in sorted(root.glob("event*")):
        try:
            name = (event / "device" / "name").read_text(
                encoding="utf-8", errors="replace"
            ).strip()
            vendor_id = int(
                (event / "device" / "id" / "vendor").read_text().strip(), 16
            )
            product_id = int(
                (event / "device" / "id" / "product").read_text().strip(), 16
            )
            abs_text = (event / "device" / "capabilities" / "abs").read_text(
                encoding="ascii", errors="replace"
            )
        except (OSError, ValueError):
            continue
        if vendor_id != KEYPAD_VENDOR_ID or product_id != KEYPAD_PRODUCT_ID:
            continue
        abs_codes = _parse_capability_bitmap(abs_text)
        if ABS_PRESSURE not in abs_codes:
            continue
        lower = name.lower()
        priority = 0 if "stylus" in lower else (1 if "pen" in lower else 2)
        matches.append((priority, dev_root / event.name, name))

    matches.sort(key=lambda item: (item[0], str(item[1])))
    return [(path, name) for _, path, name in matches]
