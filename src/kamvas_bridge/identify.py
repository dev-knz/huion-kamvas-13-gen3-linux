"""Interactive read-only event monitor for identifying GS1333 controls."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TextIO

from .actions import EV_KEY, EV_REL, REL_HWHEEL, REL_WHEEL, format_action
from .config import ConfigError, RemapperConfig, load_config, user_config_path
from .diagnostics import KEYPAD_NAME, _keypad_devices
from .remapper import (
    BUTTON_NAMES_BY_CODE,
    REL_HWHEEL_HI_RES,
    REL_WHEEL_HI_RES,
    EventTranslator,
)

REL_NAMES_BY_CODE = {
    REL_WHEEL: "REL_WHEEL",
    REL_HWHEEL: "REL_HWHEEL",
    REL_WHEEL_HI_RES: "REL_WHEEL_HI_RES",
    REL_HWHEEL_HI_RES: "REL_HWHEEL_HI_RES",
}
HI_RES_REL_CODES = frozenset((REL_WHEEL_HI_RES, REL_HWHEEL_HI_RES))
KEY_VALUE_LABELS = {0: "release", 1: "press", 2: "repeat"}


class IdentifyError(RuntimeError):
    """Raised when the interactive identify monitor cannot run."""


def format_event_line(
    device_path: Path,
    event_type: int,
    code: int,
    value: int,
    translator: EventTranslator,
    *,
    include_hi_res: bool = False,
) -> str | None:
    """Format one evdev event with its raw code, value, and mapped action."""

    if event_type == EV_KEY:
        name = BUTTON_NAMES_BY_CODE.get(code, f"KEY_{code}")
        state = KEY_VALUE_LABELS.get(value, str(value))
        invocation = translator.translate(event_type, code, value)
        if invocation is not None:
            label = format_action(invocation.action)
            if invocation.phase != "trigger":
                mapped = f"{label} [{invocation.phase}]"
            else:
                mapped = label
        elif name in translator.config.buttons:
            configured = format_action(translator.config.buttons[name])
            mapped = f"(no-op; configured: {configured})"
        else:
            mapped = "(unmapped)"
        return (
            f"{device_path}  EV_KEY  {name} ({code})  "
            f"value={value} ({state})  -> {mapped}"
        )

    if event_type == EV_REL:
        if code in HI_RES_REL_CODES and not include_hi_res:
            return None
        name = REL_NAMES_BY_CODE.get(code, f"REL_{code}")
        invocation = translator.translate(event_type, code, value)
        if invocation is not None:
            dial_label = "top_dial" if code == REL_WHEEL else "bottom_dial"
            direction = "clockwise" if value > 0 else "counterclockwise"
            action_label = format_action(invocation.action)
            repeat_suffix = (
                f" x{invocation.repeat}" if invocation.repeat > 1 else ""
            )
            mapped = f"{action_label}{repeat_suffix} ({dial_label} {direction})"
        elif code in HI_RES_REL_CODES:
            mapped = "(ignored hi-res)"
        else:
            mapped = "(unmapped)"
        return f"{device_path}  EV_REL  {name} ({code})  value={value:+d}  -> {mapped}"

    return None


async def _watch_devices(
    paths: list[Path],
    translator: EventTranslator,
    input_device_class: type,
    *,
    count: int | None = None,
    include_hi_res: bool = False,
    stream: TextIO | None = None,
) -> int:
    emitted = 0
    stop_event = asyncio.Event()

    async def _read_one(path: Path) -> None:
        nonlocal emitted
        device = None
        try:
            device = input_device_class(str(path))
            async for event in device.async_read_loop():
                if stop_event.is_set():
                    break
                line = format_event_line(
                    path,
                    event.type,
                    event.code,
                    event.value,
                    translator,
                    include_hi_res=include_hi_res,
                )
                if line is None:
                    continue
                print(line, file=stream, flush=True)
                emitted += 1
                if count is not None and emitted >= count:
                    stop_event.set()
                    break
        except PermissionError as error:
            raise IdentifyError(
                f"cannot read {path}: {error}; check the kamvas-bridge udev rule"
            ) from error
        except OSError as error:
            raise IdentifyError(f"cannot read {path}: {error}") from error
        finally:
            if device is not None:
                device.close()

    tasks = [asyncio.create_task(_read_one(path)) for path in paths]
    watcher = asyncio.create_task(stop_event.wait())
    try:
        done, pending = await asyncio.wait(
            [*tasks, watcher], return_when=asyncio.FIRST_COMPLETED
        )
        for task in done:
            if task is not watcher:
                task.result()
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    finally:
        for task in [*tasks, watcher]:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, watcher, return_exceptions=True)
    return 0


def run_identify(
    *,
    device: Path | None = None,
    count: int | None = None,
    include_hi_res: bool = False,
    config: RemapperConfig | None = None,
    input_device_class: type | None = None,
    stream: TextIO | None = None,
) -> int:
    """Monitor GS1333 evdev events interactively without grabbing the device."""

    if count is not None and count < 1:
        raise IdentifyError("--count must be greater than zero")

    if config is None:
        config_path = user_config_path()
        try:
            config = load_config(config_path)
        except ConfigError as error:
            raise IdentifyError(f"invalid remapper config: {error}") from error
        config_label = str(config_path) if config_path.is_file() else "built-in defaults"
    else:
        config_label = "provided config"

    if device is not None:
        paths = [device]
    else:
        paths = [keypad.path for keypad in _keypad_devices()]
        if not paths:
            raise IdentifyError(
                f"no {KEYPAD_NAME} device found; connect the tablet or pass --device"
            )

    if input_device_class is None:
        try:
            from evdev import InputDevice
        except ImportError as error:
            raise IdentifyError(
                "python-evdev is required; run kamvas-bridge setup --apply"
            ) from error
        input_device_class = InputDevice

    translator = EventTranslator(config)
    print(f"config: {config_label}", file=stream, flush=True)
    for path in paths:
        print(f"watching: {path} ({KEYPAD_NAME})", file=stream, flush=True)
    print("press buttons or turn dials (Ctrl+C to stop)...", file=stream, flush=True)

    try:
        return asyncio.run(
            _watch_devices(
                paths,
                translator,
                input_device_class,
                count=count,
                include_hi_res=include_hi_res,
                stream=stream,
            )
        )
    except KeyboardInterrupt:
        return 130
