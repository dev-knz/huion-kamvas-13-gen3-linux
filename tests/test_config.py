import tempfile
import unittest
from pathlib import Path

from kamvas_bridge.actions import (
    DisabledAction,
    KeyboardShortcutAction,
    ScrollAction,
    parse_action,
)
from kamvas_bridge.config import (
    BUTTON_NAMES,
    ConfigError,
    default_config,
    ensure_user_config,
    load_config,
    parse_config,
    user_config_path,
)


class ConfigTests(unittest.TestCase):
    def test_defaults_cover_all_buttons_and_dials(self) -> None:
        config = default_config()

        self.assertEqual(tuple(config.buttons), BUTTON_NAMES)
        self.assertEqual(config.buttons["BTN_0"], parse_action("ctrl+z"))
        for name in ("BTN_1", "BTN_2", "BTN_3", "BTN_4"):
            self.assertIsInstance(config.buttons[name], DisabledAction)
        self.assertEqual(config.buttons["BTN_5"], parse_action("cycle_top_dial"))
        self.assertEqual(config.buttons["BTN_6"], parse_action("cycle_bottom_dial"))
        self.assertTrue(config.notifications.enabled)
        self.assertEqual(config.top_dial.clockwise, ScrollAction(8, 1))
        self.assertEqual(config.top_dial.counterclockwise, ScrollAction(8, -1))
        self.assertEqual(len(config.top_dial.modes), 2)
        self.assertEqual(config.bottom_dial.clockwise, parse_action("zoom_in"))
        self.assertEqual(
            config.bottom_dial.counterclockwise, parse_action("zoom_out")
        )
        self.assertEqual(len(config.bottom_dial.modes), 2)

    def test_partial_toml_overrides_merge_with_defaults(self) -> None:
        config = parse_config(
            """
[buttons]
BTN_1 = "ctrl+shift+z"
BTN_4 = "space"

[bottom_dial]
clockwise = "scroll_right"
"""
        )

        self.assertEqual(config.buttons["BTN_1"], parse_action("ctrl+shift+z"))
        self.assertIsInstance(config.buttons["BTN_4"], KeyboardShortcutAction)
        self.assertIsInstance(config.buttons["BTN_2"], DisabledAction)
        self.assertEqual(config.buttons["BTN_6"], parse_action("cycle_bottom_dial"))
        self.assertEqual(len(config.bottom_dial.modes), 1)
        self.assertEqual(config.bottom_dial.clockwise, parse_action("scroll_right"))
        self.assertEqual(
            config.bottom_dial.counterclockwise, parse_action("zoom_out")
        )

    def test_rejects_invalid_toml(self) -> None:
        with self.assertRaisesRegex(ConfigError, "invalid TOML"):
            parse_config("[buttons\nBTN_0 = 'ctrl+z'")

    def test_rejects_unknown_button(self) -> None:
        with self.assertRaisesRegex(ConfigError, "BTN_7"):
            parse_config('[buttons]\nBTN_7 = "ctrl+s"\n')

    def test_rejects_invalid_action_with_location(self) -> None:
        with self.assertRaisesRegex(ConfigError, r"\[buttons\]\.BTN_2"):
            parse_config('[buttons]\nBTN_2 = "launch firefox"\n')

    def test_uses_xdg_config_home(self) -> None:
        path = user_config_path(
            home=Path("/home/fallback"),
            environment={"XDG_CONFIG_HOME": "/custom/config"},
        )

        self.assertEqual(path, Path("/custom/config/kamvas-bridge/config.toml"))

    def test_empty_xdg_config_home_falls_back_to_home(self) -> None:
        path = user_config_path(
            home=Path("/home/fallback"),
            environment={"XDG_CONFIG_HOME": ""},
        )

        self.assertEqual(path, Path("/home/fallback/.config/kamvas-bridge/config.toml"))

    def test_missing_file_uses_internal_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = load_config(Path(directory) / "missing.toml")

        self.assertEqual(config, default_config())

    def test_repeated_setup_does_not_overwrite_user_config(self) -> None:
        custom = '[buttons]\nBTN_0 = "ctrl+s"\n'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "kamvas-bridge" / "config.toml"
            first_path, first_created = ensure_user_config(path)
            path.write_text(custom, encoding="utf-8")
            second_path, second_created = ensure_user_config(path)

            preserved = path.read_text(encoding="utf-8")

        self.assertEqual(first_path, second_path)
        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(preserved, custom)

    def test_allows_hold_on_buttons_and_rejects_hold_on_dials(self) -> None:
        config = parse_config('[buttons]\nBTN_1 = "hold:space"\nBTN_2 = "hold:alt"\n')
        self.assertEqual(config.buttons["BTN_1"], parse_action("hold:space"))
        self.assertEqual(config.buttons["BTN_2"], parse_action("hold:alt"))

        with self.assertRaisesRegex(ConfigError, "only supported on buttons"):
            parse_config('[top_dial]\nclockwise = "hold:space"\n')

    def test_parses_multimode_dials_step_and_notifications(self) -> None:
        config = parse_config(
            """
[notifications]
enabled = false

[buttons]
BTN_5 = "cycle_top_dial"
BTN_6 = "cycle_bottom_dial"

[[top_dial.modes]]
name = "Scroll"
clockwise = "scroll_up"
counterclockwise = "scroll_down"
step = 2

[[top_dial.modes]]
name = "Zoom"
clockwise = "ctrl+scroll_up"
counterclockwise = "ctrl+scroll_down"

[[bottom_dial.modes]]
name = "Brush Size"
clockwise = "]"
counterclockwise = "["
step = 3
"""
        )

        self.assertFalse(config.notifications.enabled)
        self.assertEqual(len(config.top_dial.modes), 2)
        self.assertEqual(config.top_dial.modes[0].name, "Scroll")
        self.assertEqual(config.top_dial.modes[0].step, 2)
        self.assertEqual(config.top_dial.modes[1].name, "Zoom")
        self.assertEqual(config.top_dial.modes[1].step, 1)
        self.assertEqual(
            config.top_dial.modes[1].clockwise, parse_action("ctrl+scroll_up")
        )
        self.assertEqual(len(config.bottom_dial.modes), 1)
        self.assertEqual(config.bottom_dial.modes[0].step, 3)

    def test_rejects_invalid_multimode_step_and_mixed_dial_syntax(self) -> None:
        with self.assertRaisesRegex(ConfigError, "cannot mix 'modes'"):
            parse_config(
                """
[top_dial]
clockwise = "scroll_up"
[[top_dial.modes]]
name = "Scroll"
clockwise = "scroll_up"
counterclockwise = "scroll_down"
"""
            )
        with self.assertRaisesRegex(ConfigError, "integer >= 1"):
            parse_config('[top_dial]\nclockwise = "scroll_up"\ncounterclockwise = "scroll_down"\nstep = 0\n')
        with self.assertRaisesRegex(ConfigError, "integer >= 1"):
            parse_config('[top_dial]\nclockwise = "scroll_up"\ncounterclockwise = "scroll_down"\nstep = true\n')
        with self.assertRaisesRegex(ConfigError, "boolean"):
            parse_config('[notifications]\nenabled = "yes"\n')
        with self.assertRaisesRegex(ConfigError, "only supported on buttons"):
            parse_config('[top_dial]\nclockwise = "cycle_top_dial"\ncounterclockwise = "scroll_down"\n')


if __name__ == "__main__":
    unittest.main()
