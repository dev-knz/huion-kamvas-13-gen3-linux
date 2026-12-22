import signal
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kamvas_bridge.config import ConfigError, default_config, load_config
from kamvas_bridge.gui.model import (
    EditableConfig,
    EditableDialMode,
    save_config_atomic,
    signal_daemon_reload,
)
from kamvas_bridge.runtime_state import write_runtime_state_file


class GuiModelTests(unittest.TestCase):
    def test_gui_model_import_does_not_require_pyside6(self) -> None:
        self.assertNotIn("PySide6", sys.modules)

    def test_round_trip_serialization_and_atomic_save(self) -> None:
        editable = EditableConfig.from_remapper_config(default_config())
        editable.notifications_enabled = False
        editable.buttons["BTN_1"] = "hold:space"
        editable.buttons["BTN_2"] = "middle_click"
        editable.top_dial_modes.append(
            EditableDialMode(
                name="Horizontal",
                clockwise="scroll_right",
                counterclockwise="scroll_left",
                step=2,
            )
        )

        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "kamvas-bridge" / "config.toml"
            saved_path, validated = save_config_atomic(editable, path=config_path)
            reloaded = load_config(config_path)

            self.assertEqual(saved_path, config_path)
            self.assertEqual(validated, reloaded)
            self.assertFalse(reloaded.notifications.enabled)
            self.assertEqual(len(reloaded.top_dial.modes), 3)
            self.assertEqual(reloaded.top_dial.modes[2].name, "Horizontal")
            self.assertEqual(reloaded.top_dial.modes[2].step, 2)
            # Ensure no temporary files remain.
            self.assertEqual(list(config_path.parent.iterdir()), [config_path])

    def test_save_config_atomic_rejects_invalid_before_writing(self) -> None:
        editable = EditableConfig.from_remapper_config(default_config())
        editable.buttons["BTN_0"] = "rm -rf /"

        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.toml"
            with self.assertRaises(ConfigError):
                save_config_atomic(editable, path=config_path)
            self.assertFalse(config_path.exists())

    def test_signal_daemon_reload_uses_state_json_pid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            write_runtime_state_file({"pid": 4242, "status": "running"}, path=state_path)

            with patch("kamvas_bridge.gui.model.os.kill") as mock_kill:
                ok, message = signal_daemon_reload(state_path=state_path)

            self.assertTrue(ok)
            self.assertIn("4242", message)
            mock_kill.assert_called_once_with(4242, signal.SIGHUP)

    def test_signal_daemon_reload_handles_stopped_daemon_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing_state = Path(directory) / "missing.json"
            with patch("kamvas_bridge.gui.model._find_service_main_pid", return_value=None):
                ok, message = signal_daemon_reload(state_path=missing_state)

            self.assertFalse(ok)
            self.assertIn("not running", message.lower())


if __name__ == "__main__":
    unittest.main()
