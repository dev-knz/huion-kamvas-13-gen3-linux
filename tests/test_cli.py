import sys
import unittest
from unittest.mock import patch

from kamvas_bridge.cli import _parser, main


class CliTests(unittest.TestCase):
    def test_setup_accepts_explicit_hyprland_output(self) -> None:
        args = _parser().parse_args(
            ["setup", "--apply", "--hyprland-output", "HDMI-A-1"]
        )

        self.assertTrue(args.apply)
        self.assertEqual(args.hyprland_output, "HDMI-A-1")

    def test_service_actions_are_explicit(self) -> None:
        args = _parser().parse_args(["service", "status"])

        self.assertEqual(args.service_action, "status")

    def test_hyprland_configure_requires_output(self) -> None:
        args = _parser().parse_args(
            ["hyprland", "configure", "--output", "DP-2"]
        )

        self.assertEqual(args.hyprland_action, "configure")
        self.assertEqual(args.output, "DP-2")

    def test_config_validate_command(self) -> None:
        args = _parser().parse_args(["config", "validate"])

        self.assertEqual(args.config_action, "validate")

    def test_identify_command_options(self) -> None:
        args = _parser().parse_args(
            ["identify", "--count", "5", "--include-hi-res"]
        )

        self.assertEqual(args.command, "identify")
        self.assertEqual(args.count, 5)
        self.assertTrue(args.include_hi_res)
        self.assertIsNone(args.device)

    def test_gui_command_and_missing_pyside6_exits_cleanly_without_traceback(self) -> None:
        args = _parser().parse_args(["gui", "--minimized"])
        self.assertEqual(args.command, "gui")
        self.assertTrue(args.minimized)

        with patch("kamvas_bridge.gui.pyside6_available", return_value=False):
            with self.assertRaises(SystemExit) as ctx:
                main(["gui"])
        message = str(ctx.exception)
        self.assertIn("python-pyside6", message)
        self.assertIn(".[gui]", message)

    def test_cli_and_remapper_do_not_import_pyside6(self) -> None:
        import kamvas_bridge.remapper  # noqa: F401

        self.assertNotIn("PySide6", sys.modules)

    def test_desktop_install_and_uninstall_options(self) -> None:
        install_args = _parser().parse_args(
            ["desktop", "install", "--autostart", "--force"]
        )
        self.assertEqual(install_args.command, "desktop")
        self.assertEqual(install_args.desktop_action, "install")
        self.assertTrue(install_args.autostart)
        self.assertTrue(install_args.force)

        uninstall_args = _parser().parse_args(["desktop", "uninstall"])
        self.assertEqual(uninstall_args.desktop_action, "uninstall")


if __name__ == "__main__":
    unittest.main()
