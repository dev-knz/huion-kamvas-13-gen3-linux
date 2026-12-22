"""Optional PySide6 desktop panel for kamvas-bridge.

This package intentionally avoids importing PySide6 at module import time so
headless utilities, unit tests, and the background remapper daemon never depend
on Qt.
"""

from __future__ import annotations

from importlib.util import find_spec


class GuiUnavailableError(RuntimeError):
    """Raised when the optional PySide6 dependency is not installed."""


def pyside6_available() -> bool:
    """Return True if PySide6 can be imported in the current Python environment."""

    return find_spec("PySide6") is not None


def launch_gui(*, start_minimized: bool = False) -> int:
    """Launch the optional PySide6 configuration panel."""

    if not pyside6_available():
        raise GuiUnavailableError(
            "PySide6 is not installed.\n"
            "Install it via your system package manager on Arch/CachyOS:\n"
            "  sudo pacman -S python-pyside6\n"
            "or via pip extra (avoid duplicating Qt in a venv when using system Python):\n"
            "  pip install '.[gui]'"
        )

    from .window import run_gui_app

    return run_gui_app(start_minimized=start_minimized)
