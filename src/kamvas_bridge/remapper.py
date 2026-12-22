"""Map normalized GS1333 evdev controls to safe configured actions."""

from __future__ import annotations

import asyncio
import os
import signal
from dataclasses import dataclass, field
from pathlib import Path

from .actions import (
    BTN_LEFT,
    BTN_MIDDLE,
    BTN_RIGHT,
    EV_KEY,
    EV_REL,
    REL_HWHEEL,
    REL_WHEEL,
    ActionEmitter,
    ActionInvocation,
    CycleDialModeAction,
    DialName,
    HoldAction,
    SUPPORTED_KEY_CODES,
    format_action,
)
from .config import ConfigError, RemapperConfig, default_config, load_config, user_config_path
from .diagnostics import (
    VIRTUAL_KEYBOARD_NAME,
    VIRTUAL_KEYBOARD_PRODUCT_ID,
    VIRTUAL_POINTER_NAME,
    VIRTUAL_PRODUCT_ID,
    VIRTUAL_VENDOR_ID,
    _keypad_devices,
)
from .notifications import DesktopNotifier
from .runtime_state import (
    RuntimeState,
    remove_runtime_state_file,
    runtime_state_path,
    write_runtime_state_file,
)

BTN_0 = 0x100
BTN_1 = 0x101
BTN_2 = 0x102
BTN_3 = 0x103
BTN_4 = 0x104
BTN_5 = 0x105
BTN_6 = 0x106

REL_X = 0x00
REL_Y = 0x01
REL_WHEEL_HI_RES = 0x0B
REL_HWHEEL_HI_RES = 0x0C

BUS_VIRTUAL = 0x06
BUTTON_NAMES_BY_CODE = {
    BTN_0: "BTN_0",
    BTN_1: "BTN_1",
    BTN_2: "BTN_2",
    BTN_3: "BTN_3",
    BTN_4: "BTN_4",
    BTN_5: "BTN_5",
    BTN_6: "BTN_6",
}


class RemapperError(RuntimeError):
    """Raised when the evdev/uinput remapper cannot start."""


@dataclass(frozen=True, slots=True)
class EventTranslator:
    """Translate normalized physical events into configured action invocations."""

    config: RemapperConfig = field(default_factory=default_config)

    def translate(
        self,
        event_type: int,
        code: int,
        value: int,
        *,
        state: RuntimeState | None = None,
    ) -> ActionInvocation | None:
        if event_type == EV_KEY:
            button_name = BUTTON_NAMES_BY_CODE.get(code)
            if button_name is None:
                return None
            action = self.config.buttons[button_name]
            if isinstance(action, HoldAction):
                if value == 1:
                    return ActionInvocation(action, phase="press", source=button_name)
                if value == 0:
                    return ActionInvocation(
                        action, phase="release", source=button_name
                    )
                # Kernel autorepeat (value == 2) must not duplicate presses.
                return None
            # Shortcuts and mode switches fire once on the physical press.
            # Releases and kernel repeat values do not create duplicate events.
            if value != 1:
                return None
            return ActionInvocation(action)

        if event_type != EV_REL or value == 0:
            return None
        dial_name: DialName
        if code == REL_WHEEL:
            dial_name = "top_dial"
        elif code == REL_HWHEEL:
            dial_name = "bottom_dial"
        else:
            # In particular, ignore the HI_RES companions to avoid two actions
            # for a single physical detent.
            return None

        if state is not None:
            mode, triggers = state.consume_dial_delta(self.config, dial_name, value)
            if triggers == 0:
                return None
            action = mode.clockwise if triggers > 0 else mode.counterclockwise
            return ActionInvocation(action, repeat=abs(triggers))

        dial = self.config.top_dial if dial_name == "top_dial" else self.config.bottom_dial
        action = dial.clockwise if value > 0 else dial.counterclockwise
        return ActionInvocation(action, repeat=abs(value))


def _safe_release_all(emitter: ActionEmitter) -> None:
    try:
        emitter.release_all()
    except OSError:
        pass


@dataclass(slots=True)
class RemapperSession:
    """Coordinate immutable translation with mutable runtime state, OSD, and reload."""

    emitter: ActionEmitter
    translator: EventTranslator
    state: RuntimeState = field(init=False)
    notifier: DesktopNotifier = field(default_factory=DesktopNotifier)
    config_path: Path | None = None
    state_path: Path | None = None

    def __post_init__(self) -> None:
        self.state = self.emitter.state

    @property
    def config(self) -> RemapperConfig:
        return self.translator.config

    def handle_event(self, event_type: int, code: int, value: int) -> None:
        invocation = self.translator.translate(
            event_type, code, value, state=self.state
        )
        if invocation is None:
            return
        if isinstance(invocation.action, CycleDialModeAction):
            self._handle_cycle_dial(invocation.action.dial)
            return
        self.emitter.emit(invocation)

    def _handle_cycle_dial(self, dial: DialName) -> None:
        switched = self.state.cycle_dial_mode(self.config, dial)
        if switched is None:
            return
        mode_index, mode = switched
        mapping = self.config.top_dial if dial == "top_dial" else self.config.bottom_dial
        mode_count = len(mapping.modes)
        print(f"{dial} mode -> {mode.name} ({mode_index + 1}/{mode_count})")
        self.publish_state()
        if self.config.notifications.enabled:
            self.notifier.notify_dial_mode(
                dial,
                mode.name,
                mode_index=mode_index,
                mode_count=mode_count,
            )

    def reload_config(self) -> bool:
        """Reload configuration from disk; keep current config active on error."""

        path = user_config_path() if self.config_path is None else self.config_path
        try:
            new_config = load_config(path)
        except ConfigError as error:
            print(f"config reload ignored (invalid config): {error}")
            return False

        _safe_release_all(self.emitter)
        self.state.apply_config_reload(new_config)
        self.translator = EventTranslator(new_config)
        print(f"remapper config reloaded: {path if path.exists() else 'built-in defaults'}")
        print(_format_dial_summary(new_config))
        self.publish_state()
        return True

    def set_connected_devices(self, devices: set[Path]) -> None:
        self.state.set_connected_devices(devices)
        self.publish_state()

    def publish_state(self) -> None:
        target = self.state_path
        if target is None:
            return
        write_runtime_state_file(self.state.snapshot(self.config), path=target)

    def clear_state(self) -> None:
        if self.state_path is None:
            return
        remove_runtime_state_file(path=self.state_path)


async def _forward_device(
    path: Path,
    emitter: ActionEmitter,
    translator: EventTranslator,
    input_device_class: type,
    *,
    session: RemapperSession | None = None,
) -> None:
    active_session = (
        session if session is not None else RemapperSession(emitter, translator)
    )
    device = None
    try:
        device = input_device_class(str(path))
        print(f"GS1333 Keypad connected: {path}")
        async for event in device.async_read_loop():
            active_session.handle_event(event.type, event.code, event.value)
    except asyncio.CancelledError:
        raise
    except PermissionError as error:
        print(f"cannot read {path}: {error}; check the kamvas-bridge udev rule")
    except OSError as error:
        print(f"GS1333 Keypad/output unavailable: {path} ({error})")
    finally:
        _safe_release_all(active_session.emitter)
        if device is not None:
            device.close()


async def _hotplug_loop(
    emitter: ActionEmitter,
    translator: EventTranslator,
    input_device_class: type,
    *,
    scan_interval: float,
    session: RemapperSession | None = None,
) -> None:
    active_session = (
        session if session is not None else RemapperSession(emitter, translator)
    )
    tasks: dict[Path, asyncio.Task[None]] = {}
    waiting_printed = False
    last_sources: set[Path] | None = None

    try:
        while True:
            for path, task in list(tasks.items()):
                if task.done():
                    try:
                        task.result()
                    except asyncio.CancelledError:
                        pass
                    del tasks[path]

            sources = {device.path for device in _keypad_devices()}
            for path in set(tasks) - sources:
                tasks[path].cancel()
            for path in sources - set(tasks):
                tasks[path] = asyncio.create_task(
                    _forward_device(
                        path,
                        active_session.emitter,
                        active_session.translator,
                        input_device_class,
                        session=active_session,
                    )
                )

            if sources != last_sources:
                active_session.set_connected_devices(sources)
                last_sources = set(sources)

            if sources:
                waiting_printed = False
            elif not waiting_printed:
                print("waiting for HUION Huion Tablet_GS1333 Keypad")
                waiting_printed = True

            await asyncio.sleep(scan_interval)
    finally:
        for task in tasks.values():
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks.values(), return_exceptions=True)
        _safe_release_all(active_session.emitter)


def _acquire_instance_lock() -> object | None:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        return None

    lock = None
    try:
        import fcntl

        lock = open(Path(runtime) / "kamvas-bridge-remapper.lock", "w")
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, ImportError) as error:
        if lock is not None:
            lock.close()
        raise RemapperError("another remapper instance is already running") from error
    return lock


def _create_virtual_devices(uinput_class: type) -> tuple[object, object]:
    pointer = uinput_class(
        {
            EV_KEY: [BTN_LEFT, BTN_RIGHT, BTN_MIDDLE],
            EV_REL: [REL_X, REL_Y, REL_WHEEL, REL_HWHEEL],
        },
        name=VIRTUAL_POINTER_NAME,
        bustype=BUS_VIRTUAL,
        vendor=VIRTUAL_VENDOR_ID,
        product=VIRTUAL_PRODUCT_ID,
        version=1,
    )
    try:
        keyboard = uinput_class(
            {EV_KEY: sorted(SUPPORTED_KEY_CODES)},
            name=VIRTUAL_KEYBOARD_NAME,
            bustype=BUS_VIRTUAL,
            vendor=VIRTUAL_VENDOR_ID,
            product=VIRTUAL_KEYBOARD_PRODUCT_ID,
            version=1,
        )
    except BaseException:
        pointer.close()
        raise
    return pointer, keyboard


def _format_dial_summary(configuration: RemapperConfig) -> str:
    top_cw = format_action(configuration.top_dial.clockwise)
    top_ccw = format_action(configuration.top_dial.counterclockwise)
    bottom_cw = format_action(configuration.bottom_dial.clockwise)
    bottom_ccw = format_action(configuration.bottom_dial.counterclockwise)
    return (
        f"top dial -> {top_cw}/{top_ccw}; "
        f"bottom dial -> {bottom_cw}/{bottom_ccw}"
    )


async def _run_hotplug_session(
    emitter: ActionEmitter,
    translator: EventTranslator,
    input_device_class: type,
    *,
    scan_interval: float,
    session: RemapperSession | None = None,
) -> int:
    active_session = (
        session if session is not None else RemapperSession(emitter, translator)
    )
    loop = asyncio.get_running_loop()
    terminated = False
    task = asyncio.create_task(
        _hotplug_loop(
            active_session.emitter,
            active_session.translator,
            input_device_class,
            scan_interval=scan_interval,
            session=active_session,
        )
    )

    def _handle_sigterm() -> None:
        nonlocal terminated
        terminated = True
        task.cancel()

    def _handle_sighup() -> None:
        active_session.reload_config()

    registered_signals: list[signal.Signals] = []
    for sig, handler in (
        (signal.SIGTERM, _handle_sigterm),
        (signal.SIGHUP, _handle_sighup),
    ):
        try:
            loop.add_signal_handler(sig, handler)
            registered_signals.append(sig)
        except (NotImplementedError, RuntimeError, ValueError):
            pass

    try:
        await task
    except asyncio.CancelledError:
        if terminated:
            return 0
        raise
    finally:
        _safe_release_all(active_session.emitter)
        for sig in registered_signals:
            loop.remove_signal_handler(sig)
    return 0


def run_remapper(*, scan_interval: float = 1.0) -> int:
    """Run the hotplug-aware configured bridge until interrupted."""

    configuration_path = user_config_path()
    try:
        configuration = load_config(configuration_path)
    except ConfigError as error:
        raise RemapperError(f"invalid remapper config: {error}") from error

    try:
        from evdev import InputDevice, UInput, UInputError
    except ImportError as error:
        raise RemapperError(
            "python-evdev is required; run kamvas-bridge setup --apply"
        ) from error

    lock = _acquire_instance_lock()
    try:
        pointer, keyboard = _create_virtual_devices(UInput)
    except (FileNotFoundError, PermissionError, OSError, UInputError) as error:
        if lock is not None:
            lock.close()
        raise RemapperError(
            "cannot create the virtual pointer/keyboard; check /dev/uinput permissions"
        ) from error

    state = RuntimeState()
    emitter = ActionEmitter(pointer, keyboard, state=state)
    session = RemapperSession(
        emitter=emitter,
        translator=EventTranslator(configuration),
        config_path=configuration_path,
        state_path=runtime_state_path(),
    )
    config_source = configuration_path if configuration_path.exists() else "built-in defaults"
    print(f"remapper config: {config_source}")
    print(f"virtual pointer created: {pointer.device}")
    print(f"virtual keyboard created: {keyboard.device}")
    print(_format_dial_summary(configuration))
    session.publish_state()

    try:
        return asyncio.run(
            _run_hotplug_session(
                emitter,
                session.translator,
                InputDevice,
                scan_interval=scan_interval,
                session=session,
            )
        )
    except KeyboardInterrupt:
        return 130
    finally:
        _safe_release_all(emitter)
        session.clear_state()
        keyboard.close()
        pointer.close()
        if lock is not None:
            lock.close()
