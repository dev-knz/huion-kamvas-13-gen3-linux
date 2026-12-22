"""Explicit 100% opaque Light (default) and Dark QSS palettes for the GUI."""

from __future__ import annotations

from dataclasses import dataclass

from .preferences import ThemeName


@dataclass(frozen=True, slots=True)
class ThemePalette:
    name: ThemeName
    bg: str
    surface: str
    surface_alt: str
    border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    selection_bg: str
    selection_text: str
    hover_bg: str
    active_fg: str
    active_bg: str
    input_bg: str
    button_bg: str
    button_hover: str
    tablet_chassis: str
    tablet_chassis_border: str
    tablet_screen: str
    tablet_screen_border: str
    tablet_screen_text: str
    tablet_btn: str
    tablet_btn_border: str
    tablet_btn_text: str
    tablet_ring: str
    tablet_ring_border: str
    tablet_ring_ticks: str
    tablet_center: str
    tablet_center_border: str
    tablet_label: str


LIGHT_PALETTE = ThemePalette(
    name="light",
    bg="#F4F5F7",
    surface="#FFFFFF",
    surface_alt="#EBEEF2",
    border="#D0D7DE",
    text="#1F2328",
    muted="#57606A",
    accent="#2563EB",
    accent_hover="#1D4ED8",
    selection_bg="#DBEAFE",
    selection_text="#1E3A8A",
    hover_bg="#EEF2F6",
    active_fg="#15803D",
    active_bg="#DCFCE7",
    input_bg="#FFFFFF",
    button_bg="#FFFFFF",
    button_hover="#EEF1F4",
    tablet_chassis="#E5E9F0",
    tablet_chassis_border="#B8C2CE",
    tablet_screen="#FFFFFF",
    tablet_screen_border="#CBD5E1",
    tablet_screen_text="#57606A",
    tablet_btn="#F8FAFC",
    tablet_btn_border="#94A3B8",
    tablet_btn_text="#1F2328",
    tablet_ring="#D8E0EA",
    tablet_ring_border="#64748B",
    tablet_ring_ticks="#94A3B8",
    tablet_center="#FFFFFF",
    tablet_center_border="#64748B",
    tablet_label="#475569",
)

DARK_PALETTE = ThemePalette(
    name="dark",
    bg="#111418",
    surface="#1A1F26",
    surface_alt="#212832",
    border="#2D3540",
    text="#E6EDF3",
    muted="#8B949E",
    accent="#3B82F6",
    accent_hover="#2563EB",
    selection_bg="#1E3A5F",
    selection_text="#E6EDF3",
    hover_bg="#232B35",
    active_fg="#4ADE80",
    active_bg="#14532D",
    input_bg="#111418",
    button_bg="#212832",
    button_hover="#2A3340",
    tablet_chassis="#1D222A",
    tablet_chassis_border="#3A4351",
    tablet_screen="#12161C",
    tablet_screen_border="#2E3744",
    tablet_screen_text="#8B949E",
    tablet_btn="#27303C",
    tablet_btn_border="#4C5868",
    tablet_btn_text="#E6EDF3",
    tablet_ring="#222A35",
    tablet_ring_border="#6B788A",
    tablet_ring_ticks="#4E5B6E",
    tablet_center="#344050",
    tablet_center_border="#7D8B9E",
    tablet_label="#9AA5B5",
)


def get_palette(theme: ThemeName) -> ThemePalette:
    return DARK_PALETTE if theme == "dark" else LIGHT_PALETTE


def build_stylesheet(theme: ThemeName) -> str:
    """Return a 100% opaque QSS stylesheet for the given theme."""

    p = get_palette(theme)
    return f"""
QMainWindow, QDialog {{
    background-color: {p.bg};
    color: {p.text};
    font-family: "Inter", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}
QWidget {{
    background-color: {p.bg};
    color: {p.text};
    font-family: "Inter", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}
QLabel {{
    background-color: transparent;
    color: {p.text};
}}
QLabel[role="title"] {{
    font-size: 15px;
    font-weight: 700;
    color: {p.text};
}}
QLabel[role="muted"] {{
    font-size: 11px;
    color: {p.muted};
}}
QLabel[role="badgeActive"] {{
    background-color: {p.active_bg};
    color: {p.active_fg};
    border: 1px solid {p.active_fg};
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel[role="badgeMuted"] {{
    background-color: {p.surface_alt};
    color: {p.muted};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QTabWidget::pane {{
    background-color: {p.bg};
    border: 1px solid {p.border};
    border-radius: 6px;
    top: -1px;
}}
QTabBar::tab {{
    background-color: {p.surface_alt};
    color: {p.muted};
    border: 1px solid {p.border};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 7px 14px;
    margin-right: 4px;
    font-weight: 500;
}}
QTabBar::tab:selected {{
    background-color: {p.surface};
    color: {p.text};
    font-weight: 600;
    border-bottom: 2px solid {p.accent};
}}
QTabBar::tab:hover:!selected {{
    background-color: {p.hover_bg};
    color: {p.text};
}}
QGroupBox {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: 8px;
    margin-top: 14px;
    padding: 14px 12px 12px 12px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    background-color: {p.surface};
    color: {p.text};
    font-weight: 600;
}}
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QListWidget {{
    background-color: {p.input_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 5px;
    padding: 5px 8px;
    selection-background-color: {p.selection_bg};
    selection-color: {p.selection_text};
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QListWidget:focus {{
    border: 1px solid {p.accent};
}}
QLineEdit[role="code"], QPlainTextEdit[role="code"] {{
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
    font-size: 12px;
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    selection-background-color: {p.selection_bg};
    selection-color: {p.selection_text};
    outline: 0;
}}
QListWidget {{
    outline: 0;
    padding: 3px;
}}
QListWidget::item {{
    padding: 5px 8px;
    border-radius: 4px;
    color: {p.text};
    background-color: transparent;
}}
QListWidget::item:hover {{
    background-color: {p.hover_bg};
    color: {p.text};
}}
QListWidget::item:selected {{
    background-color: {p.selection_bg};
    color: {p.selection_text};
    font-weight: 600;
}}
QPushButton {{
    background-color: {p.button_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 5px;
    padding: 5px 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {p.button_hover};
    border-color: {p.accent};
}}
QPushButton:pressed {{
    background-color: {p.selection_bg};
}}
QPushButton:disabled {{
    color: {p.muted};
    background-color: {p.surface_alt};
}}
QPushButton[role="primary"] {{
    background-color: {p.accent};
    color: #FFFFFF;
    border: 1px solid {p.accent};
    font-weight: 600;
}}
QPushButton[role="primary"]:hover {{
    background-color: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QPushButton[role="link"] {{
    background-color: {p.selection_bg};
    color: {p.selection_text};
    border: 1px solid {p.accent};
    border-radius: 5px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton[role="link"]:hover {{
    background-color: {p.accent};
    color: #FFFFFF;
}}
QPushButton[role="recording"] {{
    background-color: {p.accent};
    color: #FFFFFF;
    border: 1px solid {p.accent};
    font-weight: 600;
}}
QPushButton[role="themeToggle"] {{
    background-color: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 5px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QCheckBox {{
    background-color: transparent;
    color: {p.text};
    spacing: 6px;
}}
QProgressBar {{
    background-color: {p.surface_alt};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 5px;
    text-align: center;
    height: 22px;
}}
QProgressBar::chunk {{
    background-color: {p.accent};
    border-radius: 4px;
}}
QSplitter::handle {{
    background-color: {p.border};
    width: 2px;
}}
QStatusBar {{
    background-color: {p.surface};
    color: {p.muted};
    border-top: 1px solid {p.border};
}}
QToolTip {{
    background-color: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    padding: 4px 8px;
    border-radius: 4px;
}}
"""
