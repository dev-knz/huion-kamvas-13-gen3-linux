"""Main PySide6 window for the optional kamvas-bridge desktop panel."""

from __future__ import annotations

import signal
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent, QHideEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigError
from ..diagnostics import collect_diagnostics_snapshot
from .integrations import (
    apply_hyprland_monitor,
    detect_compositor_monitors,
    read_live_state_summary,
    render_niri_snippet,
)
from .model import (
    BUTTON_ACTION_PRESETS,
    DIAL_ACTION_PRESETS,
    EditableConfig,
    EditableDialMode,
    load_editable_config,
    save_config_atomic,
    signal_daemon_reload,
)
from .pressure_monitor import PressureMonitorThread
from .tablet_widget import KamvasTabletWidget
from .tray import KamvasTrayIcon, build_tray_icon

CONTROL_TITLES: dict[str, str] = {
    "BTN_0": "BTN_0 — Side Button 1 (Top)",
    "BTN_1": "BTN_1 — Side Button 2",
    "BTN_2": "BTN_2 — Side Button 3",
    "BTN_3": "BTN_3 — Side Button 4",
    "BTN_4": "BTN_4 — Side Button 5 (Bottom)",
    "BTN_5": "BTN_5 — Top Dial Center Button",
    "BTN_6": "BTN_6 — Bottom Dial Center Button",
    "top_dial": "Top Dial (REL_WHEEL)",
    "bottom_dial": "Bottom Dial (REL_HWHEEL)",
}


def _populate_action_combo(
    combo: QComboBox, presets: tuple[tuple[str, str], ...]
) -> None:
    combo.clear()
    for label, action_value in presets:
        combo.addItem(f"{label}  [{action_value}]", action_value)
    combo.addItem("Custom...", "__custom__")


def _sync_combo_to_action(combo: QComboBox, value: str) -> None:
    normalized = value.strip().casefold()
    for index in range(combo.count() - 1):
        if str(combo.itemData(index)).casefold() == normalized:
            combo.blockSignals(True)
            combo.setCurrentIndex(index)
            combo.blockSignals(False)
            return
    combo.blockSignals(True)
    combo.setCurrentIndex(combo.count() - 1)
    combo.blockSignals(False)


_PANEL_STYLESHEET = """
QGroupBox {
    border: 1px solid #484f58;
    border-radius: 6px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    font-weight: 600;
}
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QListWidget {
    border: 1px solid #484f58;
    border-radius: 4px;
    padding: 4px 6px;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QListWidget:focus {
    border: 1px solid #2b7de9;
}
"""


class KamvasMainWindow(QMainWindow):
    """Configuration, display mapping, diagnostics, and read-only pressure panel."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("kamvas-bridge — Huion Kamvas 13 Gen 3")
        self.setWindowIcon(build_tray_icon())
        self.resize(960, 620)
        self.setStyleSheet(_PANEL_STYLESHEET)

        self._quitting = False
        self._editable, self._config_path = self._load_initial_config()
        self._current_control = "BTN_0"
        self._updating_widgets = False

        self._pressure_thread = PressureMonitorThread(self)
        self._pressure_thread.pressure_changed.connect(self._on_pressure_changed)
        self._pressure_thread.status_changed.connect(self._on_pressure_status)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_controls_tab(), "Controls && Dials")
        self._tabs.addTab(self._build_display_tab(), "Display")
        self._tabs.addTab(self._build_diagnostics_tab(), "Diagnostics && Pressure")
        self._tabs.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(self._tabs)

        self._tray: KamvasTrayIcon | None = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = KamvasTrayIcon(
                on_toggle_window=self.toggle_visibility,
                on_reload_config=self._reload_daemon_only,
                on_quit_gui=self.quit_gui,
                parent=self,
            )
            self._tray.show()

        self._live_timer = QTimer(self)
        self._live_timer.setInterval(2000)
        self._live_timer.timeout.connect(self._refresh_live_banner)
        self._live_timer.start()

        self._select_control("BTN_0")
        self._refresh_monitors()
        self._refresh_diagnostics()
        self._refresh_live_banner()
        self.statusBar().showMessage(f"Config: {self._config_path}")

    def _load_initial_config(self) -> tuple[EditableConfig, object]:
        try:
            return load_editable_config()
        except ConfigError as error:
            QMessageBox.warning(
                self,
                "Invalid config.toml",
                f"Loaded built-in defaults because the existing config is invalid:\n\n{error}",
            )
            from ..config import default_config, user_config_path

            return EditableConfig.from_remapper_config(default_config()), user_config_path()

    # --- Tab 1: Controls & Dials ---

    def _build_controls_tab(self) -> QWidget:
        root = QWidget()
        outer = QVBoxLayout(root)

        self._live_banner = QLabel("Daemon status: checking...")
        self._live_banner.setStyleSheet("font-weight: 600; padding: 2px 0;")
        outer.addWidget(self._live_banner)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._tablet = KamvasTabletWidget()
        self._tablet.control_selected.connect(self._select_control)
        splitter.addWidget(self._tablet)

        editor_container = QWidget()
        editor_layout = QVBoxLayout(editor_container)
        self._control_title = QLabel()
        self._control_title.setStyleSheet("font-size: 14px; font-weight: 600;")
        editor_layout.addWidget(self._control_title)

        self._editor_stack = QStackedWidget()
        self._editor_stack.addWidget(self._build_button_editor())
        self._editor_stack.addWidget(self._build_dial_editor())
        editor_layout.addWidget(self._editor_stack, 1)

        splitter.addWidget(editor_container)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        outer.addWidget(splitter, 1)

        # Global options + Save bar
        footer = QHBoxLayout()
        self._notifications_check = QCheckBox("Show desktop OSD notification on dial mode switch")
        self._notifications_check.setChecked(self._editable.notifications_enabled)
        self._notifications_check.toggled.connect(self._on_notifications_toggled)
        footer.addWidget(self._notifications_check)
        footer.addStretch(1)

        reload_btn = QPushButton("Reload from Disk")
        reload_btn.clicked.connect(self._reload_from_disk)
        footer.addWidget(reload_btn)

        save_btn = QPushButton("Save && Apply")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save_and_apply)
        footer.addWidget(save_btn)
        outer.addLayout(footer)

        comment_note = QLabel(
            "Note: saving through the GUI writes a clean config.toml and may remove manual comments."
        )
        comment_note.setStyleSheet("color: gray; font-size: 11px;")
        outer.addWidget(comment_note)
        return root

    def _build_button_editor(self) -> QWidget:
        panel = QGroupBox("Button Action")
        form = QFormLayout(panel)

        self._btn_preset = QComboBox()
        _populate_action_combo(self._btn_preset, BUTTON_ACTION_PRESETS)
        self._btn_preset.currentIndexChanged.connect(self._on_button_preset_changed)
        form.addRow("Preset:", self._btn_preset)

        self._btn_custom = QLineEdit()
        self._btn_custom.setPlaceholderText("e.g. ctrl+z, hold:space, middle_click")
        self._btn_custom.textEdited.connect(self._on_button_custom_edited)
        form.addRow("Action:", self._btn_custom)

        hint = QLabel(
            "Supports shortcuts (ctrl+shift+z), hold actions (hold:space, hold:alt), "
            "mouse clicks (middle_click, right_click), and dial cycling (cycle_top_dial, cycle_bottom_dial)."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray; font-size: 11px;")
        form.addRow(hint)
        return panel

    def _build_dial_editor(self) -> QWidget:
        panel = QGroupBox("Dial Modes")
        layout = QVBoxLayout(panel)

        list_row = QHBoxLayout()
        self._mode_list = QListWidget()
        self._mode_list.currentRowChanged.connect(self._on_mode_selected)
        list_row.addWidget(self._mode_list, 1)

        btn_col = QVBoxLayout()
        add_btn = QPushButton("Add")
        add_btn.clicked.connect(self._add_dial_mode)
        remove_btn = QPushButton("Remove")
        remove_btn.clicked.connect(self._remove_dial_mode)
        up_btn = QPushButton("Move Up")
        up_btn.clicked.connect(lambda: self._move_dial_mode(-1))
        down_btn = QPushButton("Move Down")
        down_btn.clicked.connect(lambda: self._move_dial_mode(1))
        for btn in (add_btn, remove_btn, up_btn, down_btn):
            btn_col.addWidget(btn)
        btn_col.addStretch(1)
        list_row.addLayout(btn_col)
        layout.addLayout(list_row)

        form = QFormLayout()
        self._mode_name = QLineEdit()
        self._mode_name.textEdited.connect(self._on_mode_fields_changed)
        form.addRow("Mode name:", self._mode_name)

        self._cw_preset = QComboBox()
        _populate_action_combo(self._cw_preset, DIAL_ACTION_PRESETS)
        self._cw_preset.currentIndexChanged.connect(
            lambda: self._on_dial_preset_changed(self._cw_preset, self._cw_custom)
        )
        form.addRow("Clockwise preset:", self._cw_preset)

        self._cw_custom = QLineEdit()
        self._cw_custom.textEdited.connect(self._on_mode_fields_changed)
        form.addRow("Clockwise action:", self._cw_custom)

        self._ccw_preset = QComboBox()
        _populate_action_combo(self._ccw_preset, DIAL_ACTION_PRESETS)
        self._ccw_preset.currentIndexChanged.connect(
            lambda: self._on_dial_preset_changed(self._ccw_preset, self._ccw_custom)
        )
        form.addRow("Counterclockwise preset:", self._ccw_preset)

        self._ccw_custom = QLineEdit()
        self._ccw_custom.textEdited.connect(self._on_mode_fields_changed)
        form.addRow("Counterclockwise action:", self._ccw_custom)

        self._step_spin = QSpinBox()
        self._step_spin.setRange(1, 20)
        self._step_spin.setToolTip("Emit one action every N dial clicks.")
        self._step_spin.valueChanged.connect(self._on_mode_fields_changed)
        form.addRow("Step divisor:", self._step_spin)

        layout.addLayout(form)
        return panel

    def _active_dial_modes(self) -> list[EditableDialMode]:
        if self._current_control == "top_dial":
            return self._editable.top_dial_modes
        return self._editable.bottom_dial_modes

    def _select_control(self, control_id: str) -> None:
        self._current_control = control_id
        self._tablet.set_selected_control(control_id)
        self._control_title.setText(CONTROL_TITLES.get(control_id, control_id))

        self._updating_widgets = True
        try:
            if control_id.startswith("BTN_"):
                self._editor_stack.setCurrentIndex(0)
                value = self._editable.buttons.get(control_id, "disabled")
                self._btn_custom.setText(value)
                _sync_combo_to_action(self._btn_preset, value)
            else:
                self._editor_stack.setCurrentIndex(1)
                self._rebuild_mode_list(select_row=0)
        finally:
            self._updating_widgets = False

    def _rebuild_mode_list(self, *, select_row: int) -> None:
        modes = self._active_dial_modes()
        self._mode_list.blockSignals(True)
        self._mode_list.clear()
        for index, mode in enumerate(modes):
            self._mode_list.addItem(f"{index + 1}. {mode.name} (step={mode.step})")
        self._mode_list.blockSignals(False)
        if modes:
            clamped = max(0, min(select_row, len(modes) - 1))
            self._mode_list.setCurrentRow(clamped)
            self._populate_mode_fields(clamped)

    def _populate_mode_fields(self, row: int) -> None:
        modes = self._active_dial_modes()
        if row < 0 or row >= len(modes):
            return
        mode = modes[row]
        self._updating_widgets = True
        try:
            self._mode_name.setText(mode.name)
            self._cw_custom.setText(mode.clockwise)
            _sync_combo_to_action(self._cw_preset, mode.clockwise)
            self._ccw_custom.setText(mode.counterclockwise)
            _sync_combo_to_action(self._ccw_preset, mode.counterclockwise)
            self._step_spin.setValue(mode.step)
        finally:
            self._updating_widgets = False

    def _on_mode_selected(self, row: int) -> None:
        if not self._updating_widgets:
            self._populate_mode_fields(row)

    def _on_button_preset_changed(self) -> None:
        if self._updating_widgets:
            return
        data = str(self._btn_preset.currentData())
        if data == "__custom__":
            self._btn_custom.setFocus()
            return
        self._btn_custom.setText(data)
        self._editable.buttons[self._current_control] = data

    def _on_button_custom_edited(self, text: str) -> None:
        if self._updating_widgets:
            return
        self._editable.buttons[self._current_control] = text
        _sync_combo_to_action(self._btn_preset, text)

    def _on_dial_preset_changed(self, combo: QComboBox, edit: QLineEdit) -> None:
        if self._updating_widgets:
            return
        data = str(combo.currentData())
        if data == "__custom__":
            edit.setFocus()
            return
        edit.setText(data)
        self._on_mode_fields_changed()

    def _on_mode_fields_changed(self) -> None:
        if self._updating_widgets:
            return
        row = self._mode_list.currentRow()
        modes = self._active_dial_modes()
        if row < 0 or row >= len(modes):
            return
        mode = modes[row]
        mode.name = self._mode_name.text()
        mode.clockwise = self._cw_custom.text()
        mode.counterclockwise = self._ccw_custom.text()
        mode.step = self._step_spin.value()
        _sync_combo_to_action(self._cw_preset, mode.clockwise)
        _sync_combo_to_action(self._ccw_preset, mode.counterclockwise)
        item = self._mode_list.item(row)
        if item is not None:
            item.setText(f"{row + 1}. {mode.name} (step={mode.step})")

    def _add_dial_mode(self) -> None:
        modes = self._active_dial_modes()
        modes.append(
            EditableDialMode(
                name=f"Mode {len(modes) + 1}",
                clockwise="scroll_up",
                counterclockwise="scroll_down",
                step=1,
            )
        )
        self._rebuild_mode_list(select_row=len(modes) - 1)

    def _remove_dial_mode(self) -> None:
        modes = self._active_dial_modes()
        if len(modes) <= 1:
            QMessageBox.information(
                self, "Dial Modes", "Each dial must keep at least one mode."
            )
            return
        row = self._mode_list.currentRow()
        if 0 <= row < len(modes):
            modes.pop(row)
            self._rebuild_mode_list(select_row=max(0, row - 1))

    def _move_dial_mode(self, delta: int) -> None:
        modes = self._active_dial_modes()
        row = self._mode_list.currentRow()
        target = row + delta
        if 0 <= row < len(modes) and 0 <= target < len(modes):
            modes[row], modes[target] = modes[target], modes[row]
            self._rebuild_mode_list(select_row=target)

    def _on_notifications_toggled(self, checked: bool) -> None:
        self._editable.notifications_enabled = checked

    def _reload_from_disk(self) -> None:
        try:
            self._editable, self._config_path = load_editable_config()
        except ConfigError as error:
            QMessageBox.critical(self, "Config Error", str(error))
            return
        self._notifications_check.setChecked(self._editable.notifications_enabled)
        self._select_control(self._current_control)
        self.statusBar().showMessage(f"Reloaded from {self._config_path}", 4000)

    def _save_and_apply(self) -> None:
        try:
            saved_path, _ = save_config_atomic(self._editable)
        except ConfigError as error:
            QMessageBox.critical(self, "Invalid Configuration", str(error))
            return
        except OSError as error:
            QMessageBox.critical(self, "Save Error", f"Could not write config: {error}")
            return

        ok, detail = signal_daemon_reload()
        self.statusBar().showMessage(f"Saved {saved_path} — {detail}", 6000)
        if not ok:
            QMessageBox.information(self, "Configuration Saved", detail)
        self._refresh_live_banner()
        if self._tray is not None:
            self._tray.refresh_state()

    def _reload_daemon_only(self) -> None:
        _, detail = signal_daemon_reload()
        self.statusBar().showMessage(detail, 5000)
        self._refresh_live_banner()
        if self._tray is not None:
            self._tray.refresh_state()

    # --- Tab 2: Display ---

    def _build_display_tab(self) -> QWidget:
        root = QWidget()
        layout = QVBoxLayout(root)

        self._compositor_label = QLabel("Detecting compositor...")
        layout.addWidget(self._compositor_label)

        row = QHBoxLayout()
        self._monitor_combo = QComboBox()
        self._monitor_combo.currentTextChanged.connect(self._update_niri_snippet)
        row.addWidget(self._monitor_combo, 1)

        refresh_btn = QPushButton("Refresh Outputs")
        refresh_btn.clicked.connect(self._refresh_monitors)
        row.addWidget(refresh_btn)

        self._apply_hypr_btn = QPushButton("Apply Hyprland Mapping")
        self._apply_hypr_btn.clicked.connect(self._apply_hyprland_mapping)
        row.addWidget(self._apply_hypr_btn)
        layout.addLayout(row)

        niri_group = QGroupBox("niri config.kdl snippet (~/.config/niri/config.kdl)")
        niri_layout = QVBoxLayout(niri_group)
        niri_note = QLabel(
            "If your config.kdl already has an input { ... } block, merge only the "
            "tablet { ... } section inside it instead of adding a second input block."
        )
        niri_note.setWordWrap(True)
        niri_note.setStyleSheet("color: #9aa5b5; font-size: 11px;")
        niri_layout.addWidget(niri_note)

        self._niri_snippet = QPlainTextEdit()
        self._niri_snippet.setReadOnly(True)
        self._niri_snippet.setStyleSheet("font-family: monospace;")
        self._niri_snippet.setMaximumHeight(120)
        niri_layout.addWidget(self._niri_snippet)

        copy_btn = QPushButton("Copy niri Snippet")
        copy_btn.clicked.connect(self._copy_niri_snippet)
        niri_layout.addWidget(copy_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(niri_group)

        layout.addStretch(1)
        return root

    def _refresh_monitors(self) -> None:
        discovery = detect_compositor_monitors()
        self._compositor_label.setText(
            f"Compositor: {discovery.compositor} — {discovery.detail}"
        )
        self._monitor_combo.clear()
        for output in discovery.outputs:
            self._monitor_combo.addItem(output)
        is_hyprland = discovery.compositor == "hyprland"
        self._apply_hypr_btn.setVisible(is_hyprland)
        self._apply_hypr_btn.setEnabled(is_hyprland and bool(discovery.outputs))
        self._update_niri_snippet(self._monitor_combo.currentText())

    def _update_niri_snippet(self, output: str) -> None:
        chosen = output.strip() or "HDMI-A-1"
        self._niri_snippet.setPlainText(render_niri_snippet(chosen))

    def _copy_niri_snippet(self) -> None:
        QApplication.clipboard().setText(self._niri_snippet.toPlainText())
        self.statusBar().showMessage("Copied niri snippet to clipboard.", 3000)

    def _apply_hyprland_mapping(self) -> None:
        output = self._monitor_combo.currentText().strip()
        if not output:
            return
        ok, message = apply_hyprland_monitor(output)
        self.statusBar().showMessage(message, 6000)
        if not ok:
            QMessageBox.warning(self, "Hyprland Mapping", message)
        else:
            QMessageBox.information(self, "Hyprland Mapping", message)

    # --- Tab 3: Diagnostics & Pressure ---

    def _build_diagnostics_tab(self) -> QWidget:
        root = QWidget()
        layout = QVBoxLayout(root)

        top_row = QHBoxLayout()
        self._diag_summary = QLabel("Running diagnostics...")
        self._diag_summary.setWordWrap(True)
        top_row.addWidget(self._diag_summary, 1)

        refresh_btn = QPushButton("Refresh doctor")
        refresh_btn.clicked.connect(self._refresh_diagnostics)
        top_row.addWidget(refresh_btn)
        layout.addLayout(top_row)

        self._doctor_output = QPlainTextEdit()
        self._doctor_output.setReadOnly(True)
        self._doctor_output.setStyleSheet("font-family: monospace; font-size: 11px;")
        layout.addWidget(self._doctor_output, 1)

        pressure_group = QGroupBox("Live Pen Pressure (Read-only, no evdev grab)")
        p_layout = QVBoxLayout(pressure_group)
        self._pressure_status = QLabel("Open this tab to monitor stylus pressure.")
        self._pressure_bar = QProgressBar()
        self._pressure_bar.setRange(0, 8191)
        self._pressure_bar.setValue(0)
        self._pressure_bar.setFormat("%v / %m (%p%)")
        p_layout.addWidget(self._pressure_status)
        p_layout.addWidget(self._pressure_bar)
        layout.addWidget(pressure_group)
        return root

    def _refresh_diagnostics(self) -> None:
        snap = collect_diagnostics_snapshot()
        bpf_label = "LOADED" if snap.hid_bpf_loaded else "NOT LOADED"
        keypad_label = (
            ", ".join(str(p) for p in snap.keypad_paths)
            if snap.keypad_paths
            else "NOT FOUND"
        )
        svc_label = f"ACTIVE ({snap.service_state})" if snap.service_active else snap.service_state
        self._diag_summary.setText(
            f"HID-BPF: {bpf_label}  |  Keypad: {keypad_label}  |  Service: {svc_label}"
        )
        self._doctor_output.setPlainText(snap.raw_output)

    def _refresh_live_banner(self) -> None:
        live = read_live_state_summary()
        if not live.running:
            self._live_banner.setText("Daemon: stopped (edit and save config anytime)")
            return
        conn = "connected" if live.connected else "waiting for tablet"
        top = live.top_dial.format_label() if live.top_dial else "—"
        bottom = live.bottom_dial.format_label() if live.bottom_dial else "—"
        self._live_banner.setText(
            f"Daemon PID {live.pid} ({conn})  |  Top Dial: {top}  |  Bottom Dial: {bottom}"
        )

    # --- Pressure monitor lifecycle (strictly active only while Tab 3 is visible) ---

    def _sync_pressure_monitor(self) -> None:
        on_diag_tab = self._tabs.currentIndex() == 2
        if on_diag_tab and self.isVisible():
            if not self._pressure_thread.isRunning():
                self._pressure_thread.start()
        else:
            self._pressure_thread.stop()

    def _on_tab_changed(self, _index: int) -> None:
        self._sync_pressure_monitor()

    def _on_pressure_changed(self, value: int, maximum: int) -> None:
        if self._pressure_bar.maximum() != maximum:
            self._pressure_bar.setMaximum(maximum)
        self._pressure_bar.setValue(value)

    def _on_pressure_status(self, message: str) -> None:
        self._pressure_status.setText(message)

    # --- Window / tray lifecycle ---

    def toggle_visibility(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()

    def quit_gui(self) -> None:
        self._quitting = True
        self._pressure_thread.stop()
        if self._tray is not None:
            self._tray.hide()
        QApplication.quit()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._sync_pressure_monitor()

    def hideEvent(self, event: QHideEvent) -> None:
        self._pressure_thread.stop()
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._pressure_thread.stop()
        if not self._quitting and self._tray is not None and self._tray.isVisible():
            self.hide()
            event.ignore()
            return
        super().closeEvent(event)


def run_gui_app(*, start_minimized: bool = False) -> int:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setApplicationName("kamvas-bridge")
    app.setQuitOnLastWindowClosed(not QSystemTrayIcon.isSystemTrayAvailable())

    window = KamvasMainWindow()
    interrupted = False

    def _handle_sigint(_signum: int, _frame: object) -> None:
        nonlocal interrupted
        interrupted = True
        window.quit_gui()

    previous_sigint = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, _handle_sigint)

    # Periodic no-op timer lets Python process pending SIGINT while inside Qt's C++ event loop.
    signal_timer = QTimer()
    signal_timer.setInterval(250)
    signal_timer.timeout.connect(lambda: None)
    signal_timer.start()

    if not start_minimized:
        window.show()
    try:
        exit_code = int(app.exec())
    finally:
        signal_timer.stop()
        signal.signal(signal.SIGINT, previous_sigint)
    return 130 if interrupted else exit_code
