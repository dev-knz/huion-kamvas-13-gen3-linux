"""Read-only live pen pressure monitor (strictly without evdev grab)."""

from __future__ import annotations

import select
import threading

from PySide6.QtCore import QThread, Signal

from .integrations import ABS_PRESSURE, find_stylus_event_devices

EV_ABS = 0x03


class PressureMonitorThread(QThread):
    """Read ``ABS_PRESSURE`` from the GS1333 stylus without grabbing it."""

    pressure_changed = Signal(int, int)  # (current_value, max_value)
    status_changed = Signal(str)

    def __init__(self, parent: object | None = None) -> None:
        super().__init__(parent)  # type: ignore[arg-type]
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()
        if self.isRunning():
            self.wait(1000)

    def run(self) -> None:
        self._stop_event.clear()
        try:
            from evdev import InputDevice
        except ImportError:
            self.status_changed.emit("python-evdev is not installed.")
            return

        devices = find_stylus_event_devices()
        if not devices:
            self.status_changed.emit(
                "No GS1333 stylus device detected (tablet disconnected or HID-BPF unloaded)."
            )
            return

        path, name = devices[0]
        device = None
        try:
            # Open strictly read-only without calling device.grab().
            device = InputDevice(str(path))
            abs_info = device.absinfo(ABS_PRESSURE)
            max_pressure = max(1, int(getattr(abs_info, "max", 8191) or 8191))
            self.status_changed.emit(
                f"Listening read-only on {path} ({name}, max={max_pressure})."
            )
            self.pressure_changed.emit(0, max_pressure)

            while not self._stop_event.is_set():
                readable, _, _ = select.select([device.fd], [], [], 0.1)
                if not readable:
                    continue
                for event in device.read():
                    if self._stop_event.is_set():
                        break
                    if event.type == EV_ABS and event.code == ABS_PRESSURE:
                        value = max(0, min(max_pressure, int(event.value)))
                        self.pressure_changed.emit(value, max_pressure)
        except PermissionError:
            self.status_changed.emit(
                f"No read permission for {path} ({name}). "
                "The stylus remains untouched by kamvas-bridge."
            )
        except OSError as error:
            self.status_changed.emit(f"Stylus unavailable ({path}): {error}")
        finally:
            if device is not None:
                try:
                    device.close()
                except OSError:
                    pass
            self.pressure_changed.emit(0, 8191)
