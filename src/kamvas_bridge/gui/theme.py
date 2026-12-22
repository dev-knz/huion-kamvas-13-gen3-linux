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
QFrame#topHeader {{
    background-color: {p.surface};
    border: none;
    border-bottom: 1px solid {p.border};
}}
QTabBar#navTabs {{
    background-color: transparent;
    border: none;
    qproperty-drawBase: 0;
}}
QTabBar#navTabs::tab {{
    background-color: transparent;
    color: {p.muted};
    border: none;
    border-bottom: 2px solid transparent;
    margin: 0px;
    padding: 10px 16px;
    font-weight: 500;
}}
QTabBar#navTabs::tab:hover:!selected {{
    background-color: {p.hover_bg};
    color: {p.text};
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}}
QTabBar#navTabs::tab:selected {{
    background-color: transparent;
    color: {p.accent};
    border-bottom: 2px solid {p.accent};
    font-weight: 700;
}}
QFrame#themeSegment {{
    background-color: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 2px;
}}
QPushButton[role="segInactive"] {{
    background-color: transparent;
    color: {p.muted};
    border: none;
    border-radius: 6px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton[role="segInactive"]:hover {{
    color: {p.text};
    background-color: {p.hover_bg};
}}
QPushButton[role="segActive"] {{
    background-color: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 700;
}}
QFrame#card {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: 8px;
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
QLabel[role="cardTitle"] {{
    font-size: 13px;
    font-weight: 700;
    color: {p.text};
    padding-bottom: 2px;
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
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel[role="badgeMuted"] {{
    background-color: {p.surface_alt};
    color: {p.muted};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QLineEdit, QPlainTextEdit, QListWidget {{
    background-color: {p.input_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: {p.selection_bg};
    selection-color: {p.selection_text};
}}
QComboBox {{
    background-color: {p.input_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 6px 28px 6px 10px;
}}
QSpinBox {{
    background-color: {p.input_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 5px 24px 5px 10px;
    min-height: 20px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QListWidget:focus {{
    border: 1px solid {p.accent};
}}
QLineEdit[role="code"], QPlainTextEdit[role="code"] {{
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
    font-size: 12px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {p.muted};
}}
QComboBox QAbstractItemView {{
    background-color: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 2px;
    selection-background-color: {p.selection_bg};
    selection-color: {p.selection_text};
    outline: 0;
}}
QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 20px;
    border: none;
    background: transparent;
}}
QSpinBox::up-button {{
    subcontrol-position: top right;
    border-top-right-radius: 5px;
}}
QSpinBox::down-button {{
    subcontrol-position: bottom right;
    border-bottom-right-radius: 5px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {p.hover_bg};
}}
QSpinBox::up-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 4px solid {p.muted};
}}
QSpinBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 4px solid {p.muted};
}}
QListWidget {{
    outline: 0;
    padding: 3px;
}}
QListWidget::item {{
    padding: 5px 8px;
    border-radius: 5px;
    color: {p.text};
    background-color: transparent;
}}
QListWidget#overviewList::item {{
    padding: 3px 8px;
    font-size: 12px;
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
    border-radius: 6px;
    padding: 6px 12px;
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
    border-radius: 6px;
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
QCheckBox {{
    background-color: transparent;
    color: {p.text};
    spacing: 6px;
}}
QProgressBar {{
    background-color: {p.surface_alt};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 6px;
    text-align: center;
    height: 22px;
}}
QProgressBar::chunk {{
    background-color: {p.accent};
    border-radius: 5px;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px 1px 2px 1px;
}}
QScrollBar::handle:vertical {{
    background-color: {p.border};
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {p.muted};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
    border: none;
    background: none;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 6px;
    margin: 1px 2px 1px 2px;
}}
QScrollBar::handle:horizontal {{
    background-color: {p.border};
    border-radius: 3px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background-color: {p.muted};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    border: none;
    background: none;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}
QSplitter::handle {{
    background-color: transparent;
    width: 8px;
}}
QStatusBar {{
    background-color: {p.surface};
    color: {p.muted};
    border-top: 1px solid {p.border};
    padding: 4px 12px 6px 12px;
    min-height: 26px;
}}
QStatusBar::item {{
    border: none;
}}
QToolTip {{
    background-color: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    padding: 5px 8px;
    border-radius: 6px;
}}
"""
