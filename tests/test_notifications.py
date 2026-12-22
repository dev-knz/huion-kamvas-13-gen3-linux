import subprocess
import unittest
from unittest.mock import patch

from kamvas_bridge.notifications import DIAL_REPLACE_IDS, DesktopNotifier


class NotificationTests(unittest.TestCase):
    def test_uses_replace_id_when_supported(self) -> None:
        calls: list[list[str]] = []

        def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(command)
            if command[1:] == ["--help"]:
                return subprocess.CompletedProcess(
                    command, 0, stdout="  -r, --replace-id=ID   Replace existing\n", stderr=""
                )
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        notifier = DesktopNotifier()
        with (
            patch("kamvas_bridge.notifications.shutil.which", return_value="/usr/bin/notify-send"),
            patch("kamvas_bridge.notifications.subprocess.run", side_effect=fake_run),
        ):
            ok = notifier.notify_dial_mode(
                "top_dial", "Zoom", mode_index=1, mode_count=2
            )

        self.assertTrue(ok)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], ["/usr/bin/notify-send", "--help"])
        self.assertIn("--replace-id", calls[1])
        self.assertIn(str(DIAL_REPLACE_IDS["top_dial"]), calls[1])
        self.assertIn("Kamvas — Top Dial", calls[1])
        self.assertIn("Zoom (2/2)", calls[1])

    def test_falls_back_to_short_r_or_omits_flag_when_unsupported(self) -> None:
        calls: list[list[str]] = []

        def fake_run_short(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(command)
            if command[1:] == ["--help"]:
                return subprocess.CompletedProcess(
                    command, 0, stdout="  -r ID   Replace existing\n", stderr=""
                )
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        notifier_short = DesktopNotifier()
        with (
            patch("kamvas_bridge.notifications.shutil.which", return_value="/usr/bin/notify-send"),
            patch("kamvas_bridge.notifications.subprocess.run", side_effect=fake_run_short),
        ):
            self.assertTrue(
                notifier_short.notify_dial_mode(
                    "bottom_dial", "Brush Size", mode_index=1, mode_count=2
                )
            )
        self.assertIn("-r", calls[1])

        calls.clear()

        def fake_run_plain(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(command)
            if command[1:] == ["--help"]:
                return subprocess.CompletedProcess(command, 0, stdout="Usage: notify-send\n", stderr="")
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        notifier_plain = DesktopNotifier()
        with (
            patch("kamvas_bridge.notifications.shutil.which", return_value="/usr/bin/notify-send"),
            patch("kamvas_bridge.notifications.subprocess.run", side_effect=fake_run_plain),
        ):
            self.assertTrue(
                notifier_plain.notify_dial_mode(
                    "top_dial", "Scroll", mode_index=0, mode_count=2
                )
            )
        self.assertNotIn("--replace-id", calls[1])
        self.assertNotIn("-r", calls[1])

    def test_fails_silently_when_binary_missing_or_command_errors(self) -> None:
        notifier = DesktopNotifier()
        with patch("kamvas_bridge.notifications.shutil.which", return_value=None):
            self.assertFalse(
                notifier.notify_dial_mode("top_dial", "Zoom", mode_index=1, mode_count=2)
            )

        with (
            patch("kamvas_bridge.notifications.shutil.which", return_value="/usr/bin/notify-send"),
            patch(
                "kamvas_bridge.notifications.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["notify-send"], 1.5),
            ),
        ):
            self.assertFalse(
                notifier.notify_dial_mode("top_dial", "Zoom", mode_index=1, mode_count=2)
            )


if __name__ == "__main__":
    unittest.main()
