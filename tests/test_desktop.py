import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kamvas_bridge.desktop import (
    DesktopError,
    desktop_paths,
    install_desktop_app,
    render_desktop_entry,
    render_gui_launcher,
    uninstall_desktop_app,
)


class DesktopInstallTests(unittest.TestCase):
    def test_desktop_module_does_not_import_pyside6(self) -> None:
        self.assertNotIn("PySide6", sys.modules)

    def test_install_creates_executable_icon_desktop_entry_and_autostart(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {
                "XDG_BIN_HOME": str(root / "bin"),
                "XDG_DATA_HOME": str(root / "share"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "PATH": f"{root / 'bin'}:/usr/bin",
            }
            paths = desktop_paths(home=root, environment=env)

            with (
                patch("kamvas_bridge.desktop.shutil.which", return_value=None),
                patch("kamvas_bridge.desktop.find_spec", return_value=object()),
            ):
                result = install_desktop_app(
                    autostart=True,
                    paths=paths,
                    python_executable="/usr/bin/python",
                    environment=env,
                )

            self.assertTrue(result.autostart_installed)
            self.assertTrue(result.bin_in_path)
            self.assertTrue(result.pyside6_installed)
            self.assertEqual(result.warnings, ())

            # Wrapper exists and is executable (0755)
            self.assertTrue(paths.bin_path.is_file())
            self.assertEqual(stat.S_IMODE(paths.bin_path.stat().st_mode), 0o755)
            launcher = paths.bin_path.read_text(encoding="utf-8")
            self.assertIn("PYTHONPATH=", launcher)
            self.assertIn("-m kamvas_bridge gui", launcher)

            # Managed runtime copy exists independently of checkout
            self.assertTrue((paths.runtime_package / "__main__.py").is_file())

            # Icon installed
            self.assertTrue(paths.icon_path.is_file())
            self.assertIn("<svg", paths.icon_path.read_text(encoding="utf-8"))

            # Desktop entry + autostart entry
            entry_text = paths.desktop_entry.read_text(encoding="utf-8")
            self.assertIn(f"Exec={paths.bin_path}", entry_text)
            self.assertIn("Icon=kamvas-bridge", entry_text)
            self.assertIn("Terminal=false", entry_text)
            self.assertIn("StartupWMClass=kamvas-bridge", entry_text)
            self.assertIn("Categories=Settings;HardwareSettings;Utility;", entry_text)

            autostart_text = paths.autostart_entry.read_text(encoding="utf-8")
            self.assertIn(f"Exec={paths.bin_path} --minimized", autostart_text)
            self.assertIn("X-GNOME-Autostart-enabled=true", autostart_text)

            # Uninstall is idempotent and removes only desktop files
            removed = uninstall_desktop_app(paths=paths, environment=env)
            self.assertEqual(len(removed), 4)
            self.assertFalse(paths.bin_path.exists())
            self.assertFalse(paths.icon_path.exists())
            self.assertFalse(paths.desktop_entry.exists())
            self.assertFalse(paths.autostart_entry.exists())
            # Second uninstall is a clean no-op
            self.assertEqual(uninstall_desktop_app(paths=paths, environment=env), [])

    def test_quotes_paths_with_spaces_in_wrapper_and_desktop_entry(self) -> None:
        bin_path = Path("/home/my user/.local/bin/kamvas-bridge-gui")
        runtime_root = Path("/home/my user/.local/share/kamvas-bridge/runtime")

        launcher = render_gui_launcher(runtime_root, python_executable="/usr/bin/python")
        self.assertIn("'/home/my user/.local/share/kamvas-bridge/runtime'", launcher)

        entry = render_desktop_entry(bin_path, autostart=True)
        self.assertIn('Exec="/home/my user/.local/bin/kamvas-bridge-gui" --minimized', entry)

    def test_warns_when_bin_not_in_path_or_pyside6_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {
                "XDG_BIN_HOME": str(root / "custom-bin"),
                "XDG_DATA_HOME": str(root / "share"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "PATH": "/usr/bin:/bin",
            }
            paths = desktop_paths(home=root, environment=env)

            with (
                patch("kamvas_bridge.desktop.shutil.which", return_value=None),
                patch("kamvas_bridge.desktop.find_spec", return_value=None),
            ):
                result = install_desktop_app(
                    autostart=False,
                    paths=paths,
                    python_executable="/usr/bin/python",
                    environment=env,
                )

            self.assertFalse(result.bin_in_path)
            self.assertFalse(result.pyside6_installed)
            self.assertEqual(len(result.warnings), 2)
            self.assertFalse(paths.autostart_entry.exists())

    def test_refuses_unmanaged_existing_launcher_without_force(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {
                "XDG_BIN_HOME": str(root / "bin"),
                "XDG_DATA_HOME": str(root / "share"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "PATH": str(root / "bin"),
            }
            paths = desktop_paths(home=root, environment=env)
            paths.bin_path.parent.mkdir(parents=True, exist_ok=True)
            paths.bin_path.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")

            with patch("kamvas_bridge.desktop.shutil.which", return_value=None):
                with self.assertRaisesRegex(DesktopError, "--force"):
                    install_desktop_app(paths=paths, environment=env)

                install_desktop_app(force=True, paths=paths, environment=env)
                self.assertIn("Managed by kamvas-bridge", paths.bin_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
