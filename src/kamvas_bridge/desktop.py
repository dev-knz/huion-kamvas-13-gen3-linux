"""One-command desktop application installation and removal for kamvas-bridge GUI."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from typing import Mapping

from .service import _sync_runtime_package

MANAGED_LAUNCHER_MARKER = "# Managed by kamvas-bridge"
BIN_NAME = "kamvas-bridge-gui"
ICON_NAME = "kamvas-bridge.svg"
DESKTOP_ENTRY_NAME = "kamvas-bridge.desktop"
AUTOSTART_ENTRY_NAME = "kamvas-bridge-tray.desktop"

_DESKTOP_EXEC_SPECIAL = frozenset(' \t\n"\'\\><~|&;$*?#()`')


class DesktopError(RuntimeError):
    """Raised when the desktop launcher or entries cannot be installed."""


@dataclass(frozen=True, slots=True)
class DesktopPaths:
    bin_path: Path
    icon_path: Path
    desktop_entry: Path
    autostart_entry: Path
    runtime_root: Path
    applications_dir: Path
    icon_theme_root: Path

    @property
    def runtime_package(self) -> Path:
        return self.runtime_root / "kamvas_bridge"


@dataclass(frozen=True, slots=True)
class DesktopInstallResult:
    paths: DesktopPaths
    autostart_installed: bool
    bin_in_path: bool
    pyside6_installed: bool
    warnings: tuple[str, ...]


def desktop_paths(
    *,
    home: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> DesktopPaths:
    env = os.environ if environment is None else environment
    resolved_home = Path.home() if home is None else home
    bin_home = Path(env.get("XDG_BIN_HOME") or (resolved_home / ".local" / "bin"))
    data_home = Path(env.get("XDG_DATA_HOME") or (resolved_home / ".local" / "share"))
    config_home = Path(env.get("XDG_CONFIG_HOME") or (resolved_home / ".config"))
    applications_dir = data_home / "applications"
    icon_theme_root = data_home / "icons" / "hicolor"
    return DesktopPaths(
        bin_path=bin_home / BIN_NAME,
        icon_path=icon_theme_root / "scalable" / "apps" / ICON_NAME,
        desktop_entry=applications_dir / DESKTOP_ENTRY_NAME,
        autostart_entry=config_home / "autostart" / AUTOSTART_ENTRY_NAME,
        runtime_root=data_home / "kamvas-bridge" / "runtime",
        applications_dir=applications_dir,
        icon_theme_root=icon_theme_root,
    )


def _desktop_exec_quote(value: str) -> str:
    """Quote an executable path according to the FreeDesktop Desktop Entry spec."""

    if "\n" in value or "\r" in value:
        raise DesktopError("desktop Exec path cannot contain newlines")
    if not any(ch in _DESKTOP_EXEC_SPECIAL for ch in value):
        return value
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
    )
    return f'"{escaped}"'


def render_gui_launcher(
    runtime_root: Path,
    *,
    python_executable: Path | str = "/usr/bin/python",
) -> str:
    """Render a standalone POSIX shell wrapper for ``kamvas-bridge-gui``."""

    quoted_runtime = shlex.quote(str(runtime_root))
    quoted_python = shlex.quote(str(python_executable))
    return (
        "#!/bin/sh\n"
        f"{MANAGED_LAUNCHER_MARKER}\n"
        "set -eu\n"
        f"export PYTHONPATH={quoted_runtime}${{PYTHONPATH:+:$PYTHONPATH}}\n"
        f'exec {quoted_python} -m kamvas_bridge gui "$@"\n'
    )


def render_desktop_entry(bin_path: Path, *, autostart: bool = False) -> str:
    """Render a FreeDesktop ``.desktop`` entry for Kamvas Bridge."""

    exec_cmd = _desktop_exec_quote(str(bin_path))
    if autostart:
        exec_cmd = f"{exec_cmd} --minimized"
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=Kamvas Bridge",
        "GenericName=Tablet Configuration",
        "Comment=Configure Huion Kamvas 13 Gen 3 buttons, dials, and display mapping",
        f"Exec={exec_cmd}",
        "Icon=kamvas-bridge",
        "Terminal=false",
        "StartupWMClass=kamvas-bridge",
        "Categories=Settings;HardwareSettings;Utility;",
    ]
    if autostart:
        lines.append("X-GNOME-Autostart-enabled=true")
    lines.append("")
    return "\n".join(lines)


def _write_atomic(path: Path, content: str, *, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _copy_atomic(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, destination)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _refresh_desktop_caches(paths: DesktopPaths) -> None:
    """Best-effort refresh of desktop and icon caches without shell=True."""

    update_desktop = shutil.which("update-desktop-database")
    if update_desktop is not None and paths.applications_dir.is_dir():
        try:
            subprocess.run(
                [update_desktop, str(paths.applications_dir)],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    gtk_cache = shutil.which("gtk-update-icon-cache")
    if gtk_cache is not None and paths.icon_theme_root.is_dir():
        try:
            subprocess.run(
                [gtk_cache, "-q", "-t", "-f", str(paths.icon_theme_root)],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def _is_dir_in_path(directory: Path, *, environment: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environment is None else environment
    raw_path = env.get("PATH", "")
    if not raw_path:
        return False
    target = os.path.normpath(str(directory))
    for entry in raw_path.split(os.pathsep):
        if entry and os.path.normpath(os.path.expanduser(entry)) == target:
            return True
    return False


def _resolve_python_executable(python_executable: Path | str | None) -> Path | str:
    if python_executable is not None:
        return python_executable
    system_python = Path("/usr/bin/python")
    return system_python if system_python.is_file() else sys.executable


def install_desktop_app(
    *,
    autostart: bool = False,
    force: bool = False,
    paths: DesktopPaths | None = None,
    package_source: Path | None = None,
    python_executable: Path | str | None = None,
    environment: Mapping[str, str] | None = None,
) -> DesktopInstallResult:
    """Install local executable, icon, ``.desktop`` entry, and optional autostart."""

    resolved_paths = (
        desktop_paths(environment=environment) if paths is None else paths
    )
    source = Path(__file__).parent if package_source is None else package_source
    if not (source / "__main__.py").is_file():
        raise DesktopError(f"kamvas-bridge package source not found: {source}")
    icon_source = source / "gui" / "assets" / "icon.svg"
    if not icon_source.is_file():
        raise DesktopError(f"kamvas-bridge SVG icon not found: {icon_source}")

    if resolved_paths.bin_path.exists() and not force:
        try:
            existing_text = resolved_paths.bin_path.read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError as error:
            raise DesktopError(
                f"cannot read existing launcher {resolved_paths.bin_path}: {error}"
            ) from error
        if MANAGED_LAUNCHER_MARKER not in existing_text:
            raise DesktopError(
                f"{resolved_paths.bin_path} already exists and is not managed by "
                "kamvas-bridge; pass --force to overwrite it"
            )

    resolved_paths.runtime_root.mkdir(parents=True, exist_ok=True)
    if source.resolve() != resolved_paths.runtime_package.resolve():
        _sync_runtime_package(source, resolved_paths.runtime_package)

    executable = _resolve_python_executable(python_executable)
    _write_atomic(
        resolved_paths.bin_path,
        render_gui_launcher(
            resolved_paths.runtime_root, python_executable=executable
        ),
        mode=0o755,
    )
    _copy_atomic(icon_source, resolved_paths.icon_path)
    _write_atomic(
        resolved_paths.desktop_entry,
        render_desktop_entry(resolved_paths.bin_path, autostart=False),
    )
    if autostart:
        _write_atomic(
            resolved_paths.autostart_entry,
            render_desktop_entry(resolved_paths.bin_path, autostart=True),
        )

    _refresh_desktop_caches(resolved_paths)

    warnings: list[str] = []
    bin_in_path = _is_dir_in_path(
        resolved_paths.bin_path.parent, environment=environment
    )
    if not bin_in_path:
        warnings.append(
            f"{resolved_paths.bin_path.parent} is not in PATH; add it to run "
            f"'{BIN_NAME}' from a terminal (the app launcher still works)."
        )

    pyside6_installed = find_spec("PySide6") is not None
    if not pyside6_installed:
        warnings.append(
            "PySide6 is not installed in the current Python environment. "
            "Install it before opening the GUI: 'sudo pacman -S python-pyside6' "
            "on Arch/CachyOS, or 'pip install .[gui]'."
        )

    return DesktopInstallResult(
        paths=resolved_paths,
        autostart_installed=autostart,
        bin_in_path=bin_in_path,
        pyside6_installed=pyside6_installed,
        warnings=tuple(warnings),
    )


def uninstall_desktop_app(
    *,
    paths: DesktopPaths | None = None,
    environment: Mapping[str, str] | None = None,
) -> list[Path]:
    """Remove only desktop files owned by kamvas-bridge (idempotent)."""

    resolved_paths = (
        desktop_paths(environment=environment) if paths is None else paths
    )
    removed: list[Path] = []
    for target in (
        resolved_paths.bin_path,
        resolved_paths.icon_path,
        resolved_paths.desktop_entry,
        resolved_paths.autostart_entry,
    ):
        try:
            target.unlink()
            removed.append(target)
        except FileNotFoundError:
            pass
    _refresh_desktop_caches(resolved_paths)
    return removed
