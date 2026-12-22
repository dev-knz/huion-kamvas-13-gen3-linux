"""Main PySide6 window for the optional kamvas-bridge desktop panel."""

from __future__ import annotations

import signal
import sys

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QCloseEvent,
    QColor,
    QHideEvent,
    QKeyEvent,
    QKeySequence,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QSystemTrayIcon,
    QTabBar,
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
    format_recorded_shortcut,
    load_editable_config,
    save_config_atomic,
    signal_daemon_reload,
    summarize_controls,
)
from .preferences import ThemeName, load_gui_theme, save_gui_theme
from .pressure_monitor import PressureMonitorThread
from .tablet_widget import KamvasTabletWidget
from .theme import build_stylesheet, get_palette
from .tray import KamvasTrayIcon, build_tray_icon

# (Friendly title, technical subtitle)
CONTROL_META: dict[str, tuple[str, str]] = {
    "BTN_0": ("Side Button 1 (Top)", "BTN_0"),
    "BTN_1": ("Side Button 2", "BTN_1"),
    "BTN_2": ("Side Button 3", "BTN_2"),
    "BTN_3": ("Side Button 4", "BTN_3"),
    "BTN_4": ("Side Button 5 (Bottom)", "BTN_4"),
    "BTN_5": ("Top Dial — Center Button", "BTN_5"),
    "BTN_6": ("Bottom Dial — Center Button", "BTN_6"),
    "top_dial": ("Top Dial — Rotation", "REL_WHEEL"),
    "bottom_dial": ("Bottom Dial — Rotation", "REL_HWHEEL"),
}

# Explicit cross-links between dial rotation and its center button
CONTROL_PARTNER_LINKS: dict[str, tuple[str, str]] = {
    "top_dial": ("BTN_5", "Edit center button (B5)"),
    "BTN_5": ("top_dial", "Edit dial rotation modes (Top Dial)"),
    "bottom_dial": ("BTN_6", "Edit center button (B6)"),
    "BTN_6": ("bottom_dial", "Edit dial rotation modes (Bottom Dial)"),
}

_QT_MODIFIER_KEYS = frozenset(
    (
        Qt.Key.Key_Control,
        Qt.Key.Key_Shift,
        Qt.Key.Key_Alt,
        Qt.Key.Key_AltGr,
        Qt.Key.Key_Meta,
        Qt.Key.Key_Super_L,
        Qt.Key.Key_Super_R,
    )
)
_QT_SPECIAL_KEY_NAMES: dict[int, str] = {
    int(Qt.Key.Key_Space): "space",
    int(Qt.Key.Key_Return): "enter",
    int(Qt.Key.Key_Enter): "enter",
    int(Qt.Key.Key_Tab): "tab",
    int(Qt.Key.Key_Backtab): "tab",
    int(Qt.Key.Key_Backspace): "backspace",
    int(Qt.Key.Key_Delete): "delete",
    int(Qt.Key.Key_Insert): "insert",
    int(Qt.Key.Key_Home): "home",
    int(Qt.Key.Key_End): "end",
    int(Qt.Key.Key_PageUp): "pageup",
    int(Qt.Key.Key_PageDown): "pagedown",
    int(Qt.Key.Key_Up): "up",
    int(Qt.Key.Key_Down): "down",
    int(Qt.Key.Key_Left): "left",
    int(Qt.Key.Key_Right): "right",
    int(Qt.Key.Key_BracketLeft): "[",
    int(Qt.Key.Key_BracketRight): "]",
    int(Qt.Key.Key_BraceLeft): "[",
    int(Qt.Key.Key_BraceRight): "]",
    int(Qt.Key.Key_Minus): "-",
    int(Qt.Key.Key_Underscore): "-",
    int(Qt.Key.Key_Equal): "=",
    int(Qt.Key.Key_Plus): "+",
    int(Qt.Key.Key_Semicolon): ";",
    int(Qt.Key.Key_Colon): ":",
    int(Qt.Key.Key_Apostrophe): "'",
    int(Qt.Key.Key_QuoteDbl): '"',
    int(Qt.Key.Key_QuoteLeft): "`",
    int(Qt.Key.Key_AsciiTilde): "~",
    int(Qt.Key.Key_Backslash): "\\",
    int(Qt.Key.Key_Bar): "|",
    int(Qt.Key.Key_Comma): ",",
    int(Qt.Key.Key_Less): "<",
    int(Qt.Key.Key_Period): ".",
    int(Qt.Key.Key_Greater): ">",
    int(Qt.Key.Key_Slash): "/",
    int(Qt.Key.Key_Question): "?",
}


def _qt_event_to_shortcut(event: QKeyEvent) -> str | None:
    key = event.key()
    if key in _QT_MODIFIER_KEYS or key == Qt.Key.Key_unknown:
        return None

    mods: list[str] = []
    qt_mods = event.modifiers()
    if qt_mods & Qt.KeyboardModifier.ControlModifier:
        mods.append("ctrl")
    if qt_mods & Qt.KeyboardModifier.ShiftModifier:
        mods.append("shift")
    if qt_mods & Qt.KeyboardModifier.AltModifier:
        mods.append("alt")
    if qt_mods & Qt.KeyboardModifier.MetaModifier:
        mods.append("super")

    key_name = _QT_SPECIAL_KEY_NAMES.get(int(key))
    if key_name is None:
        key_name = QKeySequence(key).toString(QKeySequence.SequenceFormat.PortableText)
    if not key_name:
        key_name = event.text()
    return format_recorded_shortcut(mods, key_name)


class ShortcutRecordButton(QPushButton):
    """Button that captures a real keyboard chord and emits a canonical shortcut."""

    shortcut_recorded = Signal(str)
    recording_feedback = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Record", parent)
        self._recording = False
        self.setToolTip("Click and press a keyboard shortcut (Esc to cancel)")
        self.setMinimumWidth(92)
        self.clicked.connect(self._toggle_recording)

    def _set_recording(self, active: bool) -> None:
        self._recording = active
        self.setText("Press keys..." if active else "Record")
        self.setProperty("role", "recording" if active else "")
        self.style().unpolish(self)
        self.style().polish(self)
        if active:
            self.setFocus(Qt.FocusReason.OtherFocusReason)
            self.recording_feedback.emit("Recording shortcut — press keys or Esc to cancel.")

    def _toggle_recording(self) -> None:
        self._set_recording(not self._recording)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._recording:
            super().keyPressEvent(event)
            return

        if event.key() == Qt.Key.Key_Escape and not event.modifiers():
            self._set_recording(False)
            self.recording_feedback.emit("Shortcut recording cancelled.")
            event.accept()
            return

        if event.key() in _QT_MODIFIER_KEYS:
            event.accept()
            return

        shortcut = _qt_event_to_shortcut(event)
        self._set_recording(False)
        if shortcut is None:
            self.recording_feedback.emit(
                "Key not supported for remapping; choose a preset or standard key."
            )
        else:
            self.shortcut_recorded.emit(shortcut)
            self.recording_feedback.emit(f"Recorded shortcut: {shortcut}")
        event.accept()

    def focusOutEvent(self, event: object) -> None:
        if self._recording:
            self._set_recording(False)
        super().focusOutEvent(event)  # type: ignore[arg-type]


def _populate_action_combo(
    combo: QComboBox, presets: tuple[tuple[str, str], ...]
) -> None:
    combo.clear()
    for label, action_value in presets:
        combo.addItem(f"{label}  ({action_value})", action_value)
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


def _make_section(title: str, *, spacing: int = 8) -> tuple[QFrame, QVBoxLayout]:
    """Create a borderless surface-contrasted section container."""

    section = QFrame()
    section.setObjectName("section")
    layout = QVBoxLayout(section)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(spacing)
    heading = QLabel(title)
    heading.setProperty("role", "sectionTitle")
    layout.addWidget(heading)
    return section, layout


def _make_divider() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    line.setFrameShape(QFrame.Shape.HLine)
    return line


class KamvasMainWindow(QMainWindow):
    """Configuration, display mapping, diagnostics, and read-only pressure panel."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("kamvas-bridge — Huion Kamvas 13 Gen 3")
        self.setWindowIcon(build_tray_icon())
        self.resize(1040, 720)

        self._quitting = False
        self._theme: ThemeName = load_gui_theme()
        self._editable, self._config_path = self._load_initial_config()
        self._current_control = "BTN_0"
        self._updating_widgets = False
        self._live_dial_indices: dict[str, int | None] = {
            "top_dial": None,
            "bottom_dial": None,
        }

        self._pressure_thread = PressureMonitorThread(self)
        self._pressure_thread.pressure_changed.connect(self._on_pressure_changed)
        self._pressure_thread.status_changed.connect(self._on_pressure_status)

        # Unified top header bar: underline QTabBar on left, segmented Light|Dark pill on right.
        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("topHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 4, 16, 0)
        header_layout.setSpacing(12)

        self._tab_bar = QTabBar()
        self._tab_bar.setObjectName("navTabs")
        self._tab_bar.setDrawBase(False)
        self._tab_bar.setExpanding(False)
        self._tab_bar.addTab("Controls && Dials")
        self._tab_bar.addTab("Display")
        self._tab_bar.addTab("Diagnostics && Pressure")
        self._tab_bar.currentChanged.connect(self._on_tab_changed)
        header_layout.addWidget(self._tab_bar)
        header_layout.addStretch(1)

        seg_frame = QFrame()
        seg_frame.setObjectName("themeSegment")
        seg_layout = QHBoxLayout(seg_frame)
        seg_layout.setContentsMargins(2, 2, 2, 2)
        seg_layout.setSpacing(2)
        self._light_btn = QPushButton("Light")
        self._light_btn.clicked.connect(lambda: self._apply_theme("light", persist=True))
        self._dark_btn = QPushButton("Dark")
        self._dark_btn.clicked.connect(lambda: self._apply_theme("dark", persist=True))
        seg_layout.addWidget(self._light_btn)
        seg_layout.addWidget(self._dark_btn)
        header_layout.addWidget(seg_frame, alignment=Qt.AlignmentFlag.AlignVCenter)
        central_layout.addWidget(header)

        self._pages = QStackedWidget()
        self._pages.addWidget(self._build_controls_tab())
        self._pages.addWidget(self._build_display_tab())
        self._pages.addWidget(self._build_diagnostics_tab())
        central_layout.addWidget(self._pages, 1)
        self.setCentralWidget(central)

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
        self._live_timer.timeout.connect(self._refresh_live_state)
        self._live_timer.start()

        self._apply_theme(self._theme, persist=False)
        self._refresh_overview()
        self._select_control("BTN_0")
        self._refresh_monitors()
        self._refresh_diagnostics()
        self._refresh_live_state()
        self.statusBar().setSizeGripEnabled(False)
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

    def _apply_theme(self, theme: ThemeName, *, persist: bool = True) -> None:
        self._theme = theme
        app = QApplication.instance()
        qss = build_stylesheet(theme)
        if app is not None:
            app.setStyleSheet(qss)
        else:
            self.setStyleSheet(qss)
        self._tablet.set_theme(theme)
        self._light_btn.setProperty(
            "role", "segActive" if theme == "light" else "segInactive"
        )
        self._dark_btn.setProperty(
            "role", "segActive" if theme == "dark" else "segInactive"
        )
        for btn in (self._light_btn, self._dark_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._refresh_live_state()
        if self._current_control in ("top_dial", "bottom_dial"):
            self._rebuild_mode_list(select_row=max(0, self._mode_list.currentRow()))
        if persist:
            save_gui_theme(theme)

    # --- Tab 1: Controls & Dials ---

    def _build_controls_tab(self) -> QWidget:
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 12, 16, 14)
        outer.setSpacing(12)

        # Quiet live status bar (8px solid dot + normal-case text + spaced metadata)
        banner_row = QHBoxLayout()
        banner_row.setSpacing(8)
        self._status_dot = QLabel()
        self._status_dot.setFixedSize(8, 8)
        banner_row.addWidget(self._status_dot)

        self._status_label = QLabel("Checking...")
        self._status_label.setProperty("role", "statusText")
        banner_row.addWidget(self._status_label)

        banner_row.addSpacing(12)
        self._meta_pid = QLabel("")
        self._meta_pid.setProperty("role", "muted")
        banner_row.addWidget(self._meta_pid)

        banner_row.addSpacing(12)
        self._meta_top = QLabel("")
        self._meta_top.setProperty("role", "muted")
        banner_row.addWidget(self._meta_top)

        banner_row.addSpacing(12)
        self._meta_bottom = QLabel("")
        self._meta_bottom.setProperty("role", "muted")
        banner_row.addWidget(self._meta_bottom)
        banner_row.addStretch(1)
        outer.addLayout(banner_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left column: matte-glass Kamvas illustration + clickable Overview list
        left_col = QWidget()
        left_layout = QVBoxLayout(left_col)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(12)

        self._tablet = KamvasTabletWidget()
        self._tablet.control_selected.connect(self._select_control)
        left_layout.addWidget(self._tablet, 3)

        overview_section, overview_layout = _make_section("Control Overview", spacing=6)
        self._overview_list = QListWidget()
        self._overview_list.setObjectName("overviewList")
        self._overview_list.setSpacing(1)
        self._overview_list.setMinimumHeight(252)
        self._overview_list.currentRowChanged.connect(self._on_overview_selected)
        overview_layout.addWidget(self._overview_list)
        left_layout.addWidget(overview_section, 2)
        splitter.addWidget(left_col)

        # Right column: contextual editor
        editor_container = QWidget()
        editor_layout = QVBoxLayout(editor_container)
        editor_layout.setContentsMargins(8, 0, 0, 0)
        editor_layout.setSpacing(10)

        header_row = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self._control_title = QLabel()
        self._control_title.setProperty("role", "title")
        self._control_subtitle = QLabel()
        self._control_subtitle.setProperty("role", "caption")
        title_col.addWidget(self._control_title)
        title_col.addWidget(self._control_subtitle)
        header_row.addLayout(title_col, 1)

        self._partner_btn = QPushButton()
        self._partner_btn.setProperty("role", "link")
        self._partner_btn.clicked.connect(self._jump_to_partner)
        self._partner_btn.setVisible(False)
        header_row.addWidget(self._partner_btn, alignment=Qt.AlignmentFlag.AlignRight)
        editor_layout.addLayout(header_row)

        self._editor_stack = QStackedWidget()
        self._editor_stack.addWidget(self._build_button_editor())
        self._editor_stack.addWidget(self._build_dial_editor())
        editor_layout.addWidget(self._editor_stack, 1)

        splitter.addWidget(editor_container)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        outer.addWidget(splitter, 1)

        outer.addWidget(_make_divider())

        # Global options + Save bar
        footer = QHBoxLayout()
        self._notifications_check = QCheckBox(
            "Show desktop notification when cycling dial modes"
        )
        self._notifications_check.setChecked(self._editable.notifications_enabled)
        self._notifications_check.toggled.connect(self._on_notifications_toggled)
        footer.addWidget(self._notifications_check)
        footer.addStretch(1)

        reload_btn = QPushButton("Reload from Disk")
        reload_btn.clicked.connect(self._reload_from_disk)
        footer.addWidget(reload_btn)

        save_btn = QPushButton("Save && Apply")
        save_btn.setProperty("role", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save_and_apply)
        footer.addWidget(save_btn)
        outer.addLayout(footer)

        comment_note = QLabel(
            "Saving through the GUI writes a clean config.toml and may remove manual comments."
        )
        comment_note.setProperty("role", "caption")
        outer.addWidget(comment_note)
        return root

    def _build_button_editor(self) -> QWidget:
        wrapper = QWidget()
        wrap_layout = QVBoxLayout(wrapper)
        wrap_layout.setContentsMargins(0, 0, 0, 0)

        panel, panel_layout = _make_section("Button Action", spacing=10)
        form = QFormLayout()
        form.setSpacing(10)

        self._btn_preset = QComboBox()
        _populate_action_combo(self._btn_preset, BUTTON_ACTION_PRESETS)
        self._btn_preset.currentIndexChanged.connect(self._on_button_preset_changed)
        form.addRow("Action preset:", self._btn_preset)

        custom_row = QHBoxLayout()
        self._btn_custom = QLineEdit()
        self._btn_custom.setProperty("role", "code")
        self._btn_custom.setPlaceholderText("ctrl+z, hold:space, middle_click...")
        self._btn_custom.textEdited.connect(self._on_button_custom_edited)
        custom_row.addWidget(self._btn_custom, 1)

        self._btn_record = ShortcutRecordButton()
        self._btn_record.shortcut_recorded.connect(self._on_button_shortcut_recorded)
        self._btn_record.recording_feedback.connect(self._show_status_message)
        custom_row.addWidget(self._btn_record)
        form.addRow("Shortcut / code:", custom_row)

        hint = QLabel(
            "Pick a preset above, click Record to capture a keyboard shortcut, or type an "
            "action code directly (e.g. hold:space, middle_click, cycle_top_dial)."
        )
        hint.setWordWrap(True)
        hint.setProperty("role", "caption")
        form.addRow(hint)
        panel_layout.addLayout(form)

        wrap_layout.addWidget(panel)
        wrap_layout.addStretch(1)
        return wrapper

    def _build_dial_editor(self) -> QWidget:
        wrapper = QWidget()
        wrap_layout = QVBoxLayout(wrapper)
        wrap_layout.setContentsMargins(0, 0, 0, 0)

        panel, layout = _make_section("Dial Modes", spacing=10)

        list_row = QHBoxLayout()
        self._mode_list = QListWidget()
        self._mode_list.setObjectName("modeList")
        self._mode_list.setMinimumHeight(88)
        self._mode_list.setMaximumHeight(136)
        self._mode_list.currentRowChanged.connect(self._on_mode_selected)
        list_row.addWidget(self._mode_list, 1)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(5)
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
        form.setSpacing(8)
        self._mode_name = QLineEdit()
        self._mode_name.textEdited.connect(self._on_mode_fields_changed)
        form.addRow("Mode name:", self._mode_name)

        # Clockwise: preset dropdown + compact code/record row
        cw_block = QVBoxLayout()
        cw_block.setSpacing(4)
        self._cw_preset = QComboBox()
        _populate_action_combo(self._cw_preset, DIAL_ACTION_PRESETS)
        self._cw_preset.currentIndexChanged.connect(
            lambda: self._on_dial_preset_changed(self._cw_preset, self._cw_custom)
        )
        cw_block.addWidget(self._cw_preset)
        cw_code_row = QHBoxLayout()
        self._cw_custom = QLineEdit()
        self._cw_custom.setProperty("role", "code")
        self._cw_custom.textEdited.connect(self._on_mode_fields_changed)
        cw_code_row.addWidget(self._cw_custom, 1)
        self._cw_record = ShortcutRecordButton()
        self._cw_record.shortcut_recorded.connect(
            lambda sc: self._on_dial_shortcut_recorded(self._cw_custom, sc)
        )
        self._cw_record.recording_feedback.connect(self._show_status_message)
        cw_code_row.addWidget(self._cw_record)
        cw_block.addLayout(cw_code_row)
        form.addRow("Clockwise:", cw_block)

        # Counterclockwise: preset dropdown + compact code/record row
        ccw_block = QVBoxLayout()
        ccw_block.setSpacing(4)
        self._ccw_preset = QComboBox()
        _populate_action_combo(self._ccw_preset, DIAL_ACTION_PRESETS)
        self._ccw_preset.currentIndexChanged.connect(
            lambda: self._on_dial_preset_changed(self._ccw_preset, self._ccw_custom)
        )
        ccw_block.addWidget(self._ccw_preset)
        ccw_code_row = QHBoxLayout()
        self._ccw_custom = QLineEdit()
        self._ccw_custom.setProperty("role", "code")
        self._ccw_custom.textEdited.connect(self._on_mode_fields_changed)
        ccw_code_row.addWidget(self._ccw_custom, 1)
        self._ccw_record = ShortcutRecordButton()
        self._ccw_record.shortcut_recorded.connect(
            lambda sc: self._on_dial_shortcut_recorded(self._ccw_custom, sc)
        )
        self._ccw_record.recording_feedback.connect(self._show_status_message)
        ccw_code_row.addWidget(self._ccw_record)
        ccw_block.addLayout(ccw_code_row)
        form.addRow("Counterclockwise:", ccw_block)

        step_block = QVBoxLayout()
        step_block.setSpacing(3)
        self._step_spin = QSpinBox()
        self._step_spin.setRange(1, 20)
        self._step_spin.setMaximumWidth(90)
        self._step_spin.valueChanged.connect(self._on_mode_fields_changed)
        step_block.addWidget(self._step_spin)
        step_hint = QLabel("1 = trigger every click, 2 = trigger every 2 clicks")
        step_hint.setProperty("role", "caption")
        step_block.addWidget(step_hint)
        form.addRow("Step divisor:", step_block)

        layout.addLayout(form)
        wrap_layout.addWidget(panel)
        wrap_layout.addStretch(1)
        return wrapper

    def _active_dial_modes(self) -> list[EditableDialMode]:
        if self._current_control == "top_dial":
            return self._editable.top_dial_modes
        return self._editable.bottom_dial_modes

    def _refresh_overview(self) -> None:
        rows = summarize_controls(self._editable)
        tooltips: dict[str, str] = {}
        self._overview_list.blockSignals(True)
        self._overview_list.clear()
        selected_row = 0
        for index, (control_id, label, summary) in enumerate(rows):
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, control_id)

            row_widget = QWidget()
            row_widget.setStyleSheet("background: transparent;")
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(8, 3, 8, 3)
            row_layout.setSpacing(8)
            left_lbl = QLabel(label)
            right_lbl = QLabel(summary)
            right_lbl.setProperty("role", "codeMuted")
            right_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row_layout.addWidget(left_lbl)
            row_layout.addStretch(1)
            row_layout.addWidget(right_lbl)

            item.setSizeHint(row_widget.sizeHint())
            self._overview_list.addItem(item)
            self._overview_list.setItemWidget(item, row_widget)
            tooltips[control_id] = f"{label}: {summary}"
            if control_id == self._current_control:
                selected_row = index
        self._overview_list.setCurrentRow(selected_row)
        self._overview_list.blockSignals(False)
        self._tablet.set_control_tooltips(tooltips)

    def _on_overview_selected(self, row: int) -> None:
        if self._updating_widgets or row < 0:
            return
        item = self._overview_list.item(row)
        if item is None:
            return
        control_id = str(item.data(Qt.ItemDataRole.UserRole))
        if control_id != self._current_control:
            self._select_control(control_id)

    def _select_control(self, control_id: str) -> None:
        self._current_control = control_id
        self._tablet.set_selected_control(control_id)
        title, subtitle = CONTROL_META.get(control_id, (control_id, ""))
        self._control_title.setText(title)
        self._control_subtitle.setText(subtitle)

        partner = CONTROL_PARTNER_LINKS.get(control_id)
        if partner is not None:
            self._partner_btn.setText(partner[1])
            self._partner_btn.setVisible(True)
        else:
            self._partner_btn.setVisible(False)

        self._updating_widgets = True
        try:
            for row in range(self._overview_list.count()):
                item = self._overview_list.item(row)
                if item is not None and item.data(Qt.ItemDataRole.UserRole) == control_id:
                    self._overview_list.setCurrentRow(row)
                    break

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

    def _jump_to_partner(self) -> None:
        partner = CONTROL_PARTNER_LINKS.get(self._current_control)
        if partner is not None:
            self._select_control(partner[0])

    def _mode_item_text(self, index: int, mode: EditableDialMode) -> str:
        live_idx = self._live_dial_indices.get(self._current_control)
        active_suffix = "    ● Active" if live_idx == index else ""
        return f"{index + 1}. {mode.name} (step {mode.step}){active_suffix}"

    def _rebuild_mode_list(self, *, select_row: int) -> None:
        modes = self._active_dial_modes()
        live_idx = self._live_dial_indices.get(self._current_control)
        palette = get_palette(self._theme)

        self._mode_list.blockSignals(True)
        self._mode_list.clear()
        for index, mode in enumerate(modes):
            item = QListWidgetItem(self._mode_item_text(index, mode))
            if live_idx == index:
                item.setForeground(QBrush(QColor(palette.accent)))
            self._mode_list.addItem(item)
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
        self._refresh_overview()

    def _on_button_custom_edited(self, text: str) -> None:
        if self._updating_widgets:
            return
        self._editable.buttons[self._current_control] = text
        _sync_combo_to_action(self._btn_preset, text)
        self._refresh_overview()

    def _on_button_shortcut_recorded(self, shortcut: str) -> None:
        self._btn_custom.setText(shortcut)
        self._editable.buttons[self._current_control] = shortcut
        _sync_combo_to_action(self._btn_preset, shortcut)
        self._refresh_overview()

    def _on_dial_preset_changed(self, combo: QComboBox, edit: QLineEdit) -> None:
        if self._updating_widgets:
            return
        data = str(combo.currentData())
        if data == "__custom__":
            edit.setFocus()
            return
        edit.setText(data)
        self._on_mode_fields_changed()

    def _on_dial_shortcut_recorded(self, edit: QLineEdit, shortcut: str) -> None:
        edit.setText(shortcut)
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
            item.setText(self._mode_item_text(row, mode))
        self._refresh_overview()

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
        self._refresh_overview()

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
            self._refresh_overview()

    def _move_dial_mode(self, delta: int) -> None:
        modes = self._active_dial_modes()
        row = self._mode_list.currentRow()
        target = row + delta
        if 0 <= row < len(modes) and 0 <= target < len(modes):
            modes[row], modes[target] = modes[target], modes[row]
            self._rebuild_mode_list(select_row=target)
            self._refresh_overview()

    def _on_notifications_toggled(self, checked: bool) -> None:
        self._editable.notifications_enabled = checked

    def _show_status_message(self, message: str) -> None:
        self.statusBar().showMessage(message, 4000)

    def _reload_from_disk(self) -> None:
        try:
            self._editable, self._config_path = load_editable_config()
        except ConfigError as error:
            QMessageBox.critical(self, "Config Error", str(error))
            return
        self._notifications_check.setChecked(self._editable.notifications_enabled)
        self._refresh_overview()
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
        self._refresh_live_state()
        if self._tray is not None:
            self._tray.refresh_state()

    def _reload_daemon_only(self) -> None:
        _, detail = signal_daemon_reload()
        self.statusBar().showMessage(detail, 5000)
        self._refresh_live_state()
        if self._tray is not None:
            self._tray.refresh_state()

    # --- Tab 2: Display ---

    def _build_display_tab(self) -> QWidget:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        output_group, output_layout = _make_section("Monitor Output", spacing=8)

        self._compositor_label = QLabel("Detecting compositor...")
        self._compositor_label.setProperty("role", "muted")
        output_layout.addWidget(self._compositor_label)

        row = QHBoxLayout()
        self._monitor_combo = QComboBox()
        self._monitor_combo.currentTextChanged.connect(self._update_niri_snippet)
        row.addWidget(self._monitor_combo, 1)

        refresh_btn = QPushButton("Refresh Outputs")
        refresh_btn.clicked.connect(self._refresh_monitors)
        row.addWidget(refresh_btn)

        self._apply_hypr_btn = QPushButton("Apply Hyprland Mapping")
        self._apply_hypr_btn.setProperty("role", "primary")
        self._apply_hypr_btn.clicked.connect(self._apply_hyprland_mapping)
        row.addWidget(self._apply_hypr_btn)
        output_layout.addLayout(row)
        layout.addWidget(output_group)

        niri_group, niri_layout = _make_section(
            "niri config.kdl snippet (~/.config/niri/config.kdl)", spacing=8
        )
        niri_note = QLabel(
            "If your config.kdl already has an input { ... } block, merge only the "
            "tablet { ... } section inside it instead of adding a second input block."
        )
        niri_note.setWordWrap(True)
        niri_note.setProperty("role", "caption")
        niri_layout.addWidget(niri_note)

        self._niri_snippet = QPlainTextEdit()
        self._niri_snippet.setReadOnly(True)
        self._niri_snippet.setProperty("role", "code")
        self._niri_snippet.setMaximumHeight(124)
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
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        diag_group, diag_layout = _make_section("System Diagnostics (doctor)", spacing=8)

        top_row = QHBoxLayout()
        self._diag_summary = QLabel("Running diagnostics...")
        self._diag_summary.setWordWrap(True)
        self._diag_summary.setProperty("role", "muted")
        top_row.addWidget(self._diag_summary, 1)

        refresh_btn = QPushButton("Refresh doctor")
        refresh_btn.clicked.connect(self._refresh_diagnostics)
        top_row.addWidget(refresh_btn)
        diag_layout.addLayout(top_row)

        self._doctor_output = QPlainTextEdit()
        self._doctor_output.setReadOnly(True)
        self._doctor_output.setProperty("role", "code")
        diag_layout.addWidget(self._doctor_output, 1)
        layout.addWidget(diag_group, 1)

        pressure_group, p_layout = _make_section(
            "Live Pen Pressure (read-only, no evdev grab)", spacing=6
        )
        self._pressure_status = QLabel("Open this tab to monitor stylus pressure.")
        self._pressure_status.setProperty("role", "caption")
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
        bpf_label = "Loaded" if snap.hid_bpf_loaded else "Not loaded"
        keypad_label = (
            ", ".join(str(p) for p in snap.keypad_paths)
            if snap.keypad_paths
            else "Not found"
        )
        svc_label = (
            f"Active ({snap.service_state})" if snap.service_active else snap.service_state
        )
        self._diag_summary.setText(
            f"HID-BPF: {bpf_label}    Keypad: {keypad_label}    Service: {svc_label}"
        )
        self._doctor_output.setPlainText(snap.raw_output)

    def _set_status_dot(self, color_hex: str) -> None:
        self._status_dot.setStyleSheet(
            f"background-color: {color_hex}; border-radius: 4px;"
        )

    def _refresh_live_state(self) -> None:
        live = read_live_state_summary()
        prev_indices = dict(self._live_dial_indices)
        palette = get_palette(self._theme)

        if not live.running:
            self._live_dial_indices = {"top_dial": None, "bottom_dial": None}
            self._set_status_dot(palette.muted)
            self._status_label.setText("Daemon stopped")
            self._meta_pid.setText("Edit and save config anytime")
            self._meta_top.setText("")
            self._meta_bottom.setText("")
        else:
            self._live_dial_indices = {
                "top_dial": live.top_dial.mode_index if live.top_dial else None,
                "bottom_dial": live.bottom_dial.mode_index if live.bottom_dial else None,
            }
            if live.connected:
                self._set_status_dot(palette.status_ok)
                self._status_label.setText("Connected")
            else:
                self._set_status_dot(palette.muted)
                self._status_label.setText("Waiting for tablet")
            top = live.top_dial.format_label() if live.top_dial else "—"
            bottom = live.bottom_dial.format_label() if live.bottom_dial else "—"
            self._meta_pid.setText(f"PID {live.pid}")
            self._meta_top.setText(f"Top: {top}")
            self._meta_bottom.setText(f"Bottom: {bottom}")

        if (
            self._live_dial_indices != prev_indices
            and self._current_control in ("top_dial", "bottom_dial")
        ):
            self._rebuild_mode_list(select_row=max(0, self._mode_list.currentRow()))

    # --- Pressure monitor lifecycle (strictly active only while Tab 3 is visible) ---

    def _sync_pressure_monitor(self) -> None:
        on_diag_tab = self._pages.currentIndex() == 2
        if on_diag_tab and self.isVisible():
            if not self._pressure_thread.isRunning():
                self._pressure_thread.start()
        else:
            self._pressure_thread.stop()

    def _on_tab_changed(self, index: int) -> None:
        self._pages.setCurrentIndex(index)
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
    app.setDesktopFileName("kamvas-bridge")
    app.setWindowIcon(build_tray_icon())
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
