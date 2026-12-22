"""System tray icon for kamvas-bridge GUI (reads state.json periodically)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QBrush, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .integrations import read_live_state_summary

APP_ICON_PATH = Path(__file__).parent / "assets" / "icon.svg"


def build_tray_icon() -> QIcon:
    """Load the packaged Kamvas SVG icon, falling back to ``input-tablet``."""

    if APP_ICON_PATH.is_file():
        icon = QIcon(str(APP_ICON_PATH))
        if not icon.isNull():
            return icon

    themed = QIcon.fromTheme("input-tablet")
    if not themed.isNull():
        return themed

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor("#8cc0ff"), 4))
    painter.setBrush(QBrush(QColor("#1f2329")))
    painter.drawRoundedRect(6, 12, 52, 40, 8, 8)
    painter.setPen(QPen(QColor("#2b7de9"), 3))
    painter.setBrush(QBrush(QColor("#2b7de9")))
    painter.drawEllipse(14, 20, 12, 12)
    painter.drawEllipse(14, 34, 12, 12)
    painter.setPen(QPen(QColor("#eef2f7"), 3))
    painter.drawLine(34, 24, 50, 40)
    painter.end()
    return QIcon(pixmap)


class KamvasTrayIcon(QSystemTrayIcon):
    """Tray icon displaying live dial modes and controlling only the GUI."""

    def __init__(
        self,
        *,
        on_toggle_window: Callable[[], None],
        on_reload_config: Callable[[], None],
        on_quit_gui: Callable[[], None],
        parent: object | None = None,
    ) -> None:
        super().__init__(build_tray_icon(), parent)  # type: ignore[arg-type]
        self._on_toggle_window = on_toggle_window

        menu = QMenu()
        self._status_action = QAction("Daemon: checking...", menu)
        self._status_action.setEnabled(False)
        self._top_dial_action = QAction("Top Dial: —", menu)
        self._top_dial_action.setEnabled(False)
        self._bottom_dial_action = QAction("Bottom Dial: —", menu)
        self._bottom_dial_action.setEnabled(False)

        toggle_action = QAction("Open / Hide Panel", menu)
        toggle_action.triggered.connect(on_toggle_window)
        reload_action = QAction("Reload Config (SIGHUP)", menu)
        reload_action.triggered.connect(on_reload_config)
        quit_action = QAction("Quit GUI (keep daemon running)", menu)
        quit_action.triggered.connect(on_quit_gui)

        menu.addAction(self._status_action)
        menu.addAction(self._top_dial_action)
        menu.addAction(self._bottom_dial_action)
        menu.addSeparator()
        menu.addAction(toggle_action)
        menu.addAction(reload_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.setContextMenu(menu)

        self.activated.connect(self._handle_activated)

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh_state)
        self._timer.start()
        self.refresh_state()

    def _handle_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._on_toggle_window()

    def refresh_state(self) -> None:
        live = read_live_state_summary()
        if not live.running:
            self._status_action.setText("Daemon: stopped")
            self._top_dial_action.setText("Top Dial: —")
            self._bottom_dial_action.setText("Bottom Dial: —")
            self.setToolTip("kamvas-bridge (daemon stopped)")
            return

        conn = "connected" if live.connected else "waiting for tablet"
        self._status_action.setText(f"Daemon: running ({conn})")
        top_text = live.top_dial.format_label() if live.top_dial else "—"
        bottom_text = live.bottom_dial.format_label() if live.bottom_dial else "—"
        self._top_dial_action.setText(f"Top Dial: {top_text}")
        self._bottom_dial_action.setText(f"Bottom Dial: {bottom_text}")
        self.setToolTip(
            f"kamvas-bridge ({conn})\nTop: {top_text}\nBottom: {bottom_text}"
        )
