import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kamvas_bridge.gui.integrations import (
    detect_compositor_monitors,
    find_stylus_event_devices,
    parse_hyprland_monitors,
    parse_niri_outputs,
    read_live_state_summary,
    render_niri_snippet,
)
from kamvas_bridge.runtime_state import write_runtime_state_file


class GuiIntegrationsTests(unittest.TestCase):
    def test_integrations_import_does_not_require_pyside6(self) -> None:
        self.assertNotIn("PySide6", sys.modules)

    def test_parses_hyprland_and_niri_outputs(self) -> None:
        hypr_json = '[{"name": "DP-1"}, {"name": "HDMI-A-1"}]'
        self.assertEqual(parse_hyprland_monitors(hypr_json), ["DP-1", "HDMI-A-1"])

        niri_text = (
            'Output "Dell U2720Q" (DP-2)\n'
            "  Current mode: 3840x2160@60.000\n"
            'Output "Huion Kamvas 13" (HDMI-A-1)\n'
            "  Current mode: 1920x1080@60.000\n"
        )
        self.assertEqual(parse_niri_outputs(niri_text), ["DP-2", "HDMI-A-1"])

        niri_json = '{"HDMI-A-1": {"name": "HDMI-A-1"}, "DP-2": {"name": "DP-2"}}'
        self.assertEqual(parse_niri_outputs(niri_json), ["DP-2", "HDMI-A-1"])

        self.assertIn('map-to-output "HDMI-A-1"', render_niri_snippet("HDMI-A-1"))

    def test_detect_compositor_monitors_degrades_gracefully_when_missing(self) -> None:
        with patch("kamvas_bridge.gui.integrations.shutil.which", return_value=None):
            result = detect_compositor_monitors(environment={})

        self.assertEqual(result.compositor, "unknown")
        self.assertEqual(result.outputs, ())

    def test_reads_real_state_json_schema_and_handles_missing_file(self) -> None:
        real_payload = {
            "connected": True,
            "devices": ["/dev/input/event31"],
            "dials": {
                "bottom_dial": {
                    "mode_count": 2,
                    "mode_index": 0,
                    "mode_name": "Zoom",
                    "step": 1,
                },
                "top_dial": {
                    "mode_count": 2,
                    "mode_index": 1,
                    "mode_name": "Zoom",
                    "step": 1,
                },
            },
            "pid": 14561,
            "status": "running",
        }
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            missing = read_live_state_summary(state_path=state_path)
            self.assertFalse(missing.running)
            self.assertFalse(missing.connected)
            self.assertIsNone(missing.top_dial)

            write_runtime_state_file(real_payload, path=state_path)
            live = read_live_state_summary(state_path=state_path)
            self.assertTrue(live.running)
            self.assertTrue(live.connected)
            self.assertEqual(live.pid, 14561)
            self.assertEqual(live.devices, ("/dev/input/event31",))
            assert live.top_dial is not None
            assert live.bottom_dial is not None
            self.assertEqual(live.top_dial.format_label(), "Zoom (2/2)")
            self.assertEqual(live.bottom_dial.format_label(), "Zoom (1/2)")

    def test_finds_stylus_device_with_abs_pressure_capability(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            sysfs = Path(directory) / "sys"
            dev = Path(directory) / "dev"
            stylus = sysfs / "event9" / "device"
            (stylus / "id").mkdir(parents=True)
            (stylus / "capabilities").mkdir(parents=True)
            (stylus / "name").write_text("HUION Huion Tablet_GS1333 Stylus\n", encoding="utf-8")
            (stylus / "id" / "vendor").write_text("256c\n", encoding="utf-8")
            (stylus / "id" / "product").write_text("2008\n", encoding="utf-8")
            # Bit 24 (0x18 = ABS_PRESSURE) = 0x1000000
            (stylus / "capabilities" / "abs").write_text("1000000\n", encoding="utf-8")

            found = find_stylus_event_devices(root=sysfs, dev_root=dev)
            self.assertEqual(
                found,
                [(dev / "event9", "HUION Huion Tablet_GS1333 Stylus")],
            )


if __name__ == "__main__":
    unittest.main()
