"""Lightweight desktop OSD notifications via notify-send."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field

from .actions import DialName

DIAL_LABELS: dict[DialName, str] = {
    "top_dial": "Top Dial",
    "bottom_dial": "Bottom Dial",
}
DIAL_REPLACE_IDS: dict[DialName, int] = {
    "top_dial": 25601,
    "bottom_dial": 25602,
}
_SHORT_R_FLAG = re.compile(r"(^|[\s,])\-r(\b|[\s,=])")


def _detect_replace_flag(binary: str, *, timeout: float) -> str | None:
    """Return ``'--replace-id'``, ``'-r'``, or ``None`` based on ``notify-send --help``."""

    try:
        result = subprocess.run(
            [binary, "--help"],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    help_text = f"{result.stdout}\n{result.stderr}"
    if "--replace-id" in help_text:
        return "--replace-id"
    if _SHORT_R_FLAG.search(help_text) is not None:
        return "-r"
    return None


@dataclass(slots=True)
class DesktopNotifier:
    """Send non-blocking/short-timeout desktop notifications without failing on errors."""

    timeout: float = 1.5
    expire_ms: int = 1500
    _cached_binary: str | None = field(default=None, init=False, repr=False)
    _replace_flag: str | None = field(default=None, init=False, repr=False)
    _probed: bool = field(default=False, init=False, repr=False)

    def _resolve_command_prefix(self) -> tuple[str, str | None] | None:
        binary = shutil.which("notify-send")
        if binary is None:
            return None
        if not self._probed or self._cached_binary != binary:
            self._cached_binary = binary
            self._replace_flag = _detect_replace_flag(binary, timeout=self.timeout)
            self._probed = True
        return binary, self._replace_flag

    def notify_dial_mode(
        self,
        dial: DialName,
        mode_name: str,
        *,
        mode_index: int,
        mode_count: int,
    ) -> bool:
        """Display a lightweight OSD notification for a dial mode switch.

        Returns True if ``notify-send`` exited cleanly, False otherwise.
        Never raises when ``notify-send`` or a notification daemon is absent.
        """

        resolved = self._resolve_command_prefix()
        if resolved is None:
            return False
        binary, replace_flag = resolved

        title = f"Kamvas — {DIAL_LABELS[dial]}"
        body = f"{mode_name} ({mode_index + 1}/{mode_count})"
        command = [
            binary,
            "--app-name=kamvas-bridge",
            f"--expire-time={self.expire_ms}",
        ]
        if replace_flag is not None:
            command.extend((replace_flag, str(DIAL_REPLACE_IDS[dial])))
        command.extend((title, body))

        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return result.returncode == 0
