"""Explicit 100% opaque matte-studio Light (default) and Dark QSS palettes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .preferences import ThemeName

_ASSETS_DIR = Path(__file__).parent / "assets"


@dataclass(frozen=True, slots=True)
class ThemePalette:
    name: ThemeName
    bg: str
    surface: str
    control: str
    divider: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    accent_text: str
    selection_bg: str
    selection_text: str
    hover_bg: str
    status_ok: str
    button_bg: str
    button_hover: str
    tablet_chassis_top: str
    tablet_chassis_bottom: str
    tablet_chassis_border: str
    tablet_bezel: str
    tablet_glass_top: str
    tablet_glass_bottom: str
    tablet_btn: str
    tablet_btn_border: str
    tablet_btn_text: str
    tablet_ring: str
    tablet_ring_border: str
    tablet_center: str
    tablet_center_border: str
    tablet_label: str


LIGHT_PALETTE = ThemePalette(
    name="light",
    bg="#EFEEEA",
    surface="#F7F6F2",
    control="#FFFFFF",
    divider="#D8D6CE",
    text="#1C1C1A",
    muted="#62625D",
    accent="#0F766E",
    accent_hover="#115E59",
    accent_text="#FFFFFF",
    selection_bg="#E0F0EE",
    selection_text="#115E59",
    hover_bg="#E8E6DF",
    status_ok="#166534",
    button_bg="#FFFFFF",
    button_hover="#F0EFEA",
    tablet_chassis_top="#36393F",
    tablet_chassis_bottom="#25282D",
    tablet_chassis_border="#1B1D21",
    tablet_bezel="#17191D",
    tablet_glass_top="#1E2127",
    tablet_glass_bottom="#14161A",
    tablet_btn="#3A3E46",
    tablet_btn_border="#525762",
    tablet_btn_text="#ECECE8",
    tablet_ring="#2F333B",
    tablet_ring_border="#59606D",
    tablet_center="#414650",
    tablet_center_border="#676F7D",
    tablet_label="#62625D",
)

DARK_PALETTE = ThemePalette(
    name="dark",
    bg="#141517",
    surface="#1B1D20",
    control="#22252A",
    divider="#30343B",
    text="#E8E8E6",
    muted="#9397A0",
    accent="#2DD4BF",
    accent_hover="#5EEAD4",
    accent_text="#0E1716",
    selection_bg="#163230",
    selection_text="#CCFBF1",
    hover_bg="#262A30",
    status_ok="#4ADE80",
    button_bg="#22252A",
    button_hover="#2B2F36",
    tablet_chassis_top="#292C32",
    tablet_chassis_bottom="#1C1E23",
    tablet_chassis_border="#3B4049",
    tablet_bezel="#121417",
    tablet_glass_top="#191C21",
    tablet_glass_bottom="#111316",
    tablet_btn="#32363E",
    tablet_btn_border="#4B515C",
    tablet_btn_text="#E8E8E6",
    tablet_ring="#282C33",
    tablet_ring_border="#525966",
    tablet_center="#383D46",
    tablet_center_border="#636B7A",
    tablet_label="#9397A0",
)


def get_palette(theme: ThemeName) -> ThemePalette:
    return DARK_PALETTE if theme == "dark" else LIGHT_PALETTE


def _asset_url(filename: str) -> str:
    return (_ASSETS_DIR / filename).resolve().as_posix()


def build_stylesheet(theme: ThemeName) -> str:
    """Return a 100% opaque QSS stylesheet for the given matte-studio theme."""

    p = get_palette(theme)
    chev_down = _asset_url(f"chevron-down-{theme}.svg")
    chev_up = _asset_url(f"chevron-up-{theme}.svg")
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
    border-bottom: 1px solid {p.divider};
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
    background-color: {p.bg};
    border: 1px solid {p.divider};
    border-radius: 7px;
    padding: 2px;
}}
QPushButton[role="segInactive"] {{
    background-color: transparent;
    color: {p.muted};
    border: none;
    border-radius: 5px;
    padding: 4px 11px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton[role="segInactive"]:hover {{
    color: {p.text};
    background-color: {p.hover_bg};
}}
QPushButton[role="segActive"] {{
    background-color: {p.control};
    color: {p.text};
    border: 1px solid {p.divider};
    border-radius: 5px;
    padding: 4px 11px;
    font-size: 12px;
    font-weight: 600;
}}
QFrame#section {{
    background-color: {p.surface};
    border: none;
    border-radius: 8px;
}}
QFrame#divider {{
    background-color: {p.divider};
    border: none;
    max-height: 1px;
    min-height: 1px;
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
QLabel[role="sectionTitle"] {{
    font-size: 13px;
    font-weight: 600;
    color: {p.text};
    padding-bottom: 2px;
}}
QLabel[role="muted"] {{
    font-size: 12px;
    color: {p.muted};
}}
QLabel[role="caption"] {{
    font-size: 11px;
    color: {p.muted};
}}
QLabel[role="statusText"] {{
    font-size: 12px;
    font-weight: 600;
    color: {p.text};
}}
QLabel[role="codeMuted"] {{
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
    font-size: 11px;
    color: {p.muted};
}}
QLineEdit, QPlainTextEdit {{
    background-color: {p.control};
    color: {p.text};
    border: 1px solid {p.divider};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: {p.selection_bg};
    selection-color: {p.selection_text};
}}
QListWidget {{
    background-color: {p.surface};
    color: {p.text};
    border: none;
    border-radius: 6px;
    outline: 0;
    padding: 2px;
}}
QListWidget#modeList {{
    background-color: {p.control};
    border: 1px solid {p.divider};
    padding: 3px;
}}
QComboBox {{
    background-color: {p.control};
    color: {p.text};
    border: 1px solid {p.divider};
    border-radius: 6px;
    padding: 6px 28px 6px 10px;
}}
QSpinBox {{
    background-color: {p.control};
    color: {p.text};
    border: 1px solid {p.divider};
    border-radius: 6px;
    padding: 5px 24px 5px 10px;
    min-height: 20px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QListWidget#modeList:focus {{
    border: 1px solid {p.accent};
}}
QLineEdit[role="code"], QPlainTextEdit[role="code"] {{
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
    font-size: 12px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 26px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url("{chev_down}");
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background-color: {p.control};
    color: {p.text};
    border: 1px solid {p.divider};
    border-radius: 6px;
    padding: 3px;
    selection-background-color: {p.selection_bg};
    selection-color: {p.selection_text};
    outline: 0;
}}
QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 22px;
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
    image: url("{chev_up}");
    width: 10px;
    height: 10px;
}}
QSpinBox::down-arrow {{
    image: url("{chev_down}");
    width: 10px;
    height: 10px;
}}
QListWidget::item {{
    padding: 5px 8px;
    border-radius: 5px;
    color: {p.text};
    background-color: transparent;
}}
QListWidget#overviewList::item {{
    padding: 0px;
    border-radius: 5px;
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
    border: 1px solid {p.divider};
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
    background-color: {p.surface};
}}
QPushButton[role="primary"] {{
    background-color: {p.accent};
    color: {p.accent_text};
    border: 1px solid {p.accent};
    font-weight: 600;
}}
QPushButton[role="primary"]:hover {{
    background-color: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QPushButton[role="link"] {{
    background-color: transparent;
    color: {p.accent};
    border: 1px solid {p.divider};
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton[role="link"]:hover {{
    background-color: {p.selection_bg};
    border-color: {p.accent};
}}
QPushButton[role="recording"] {{
    background-color: {p.accent};
    color: {p.accent_text};
    border: 1px solid {p.accent};
    font-weight: 600;
}}
QCheckBox {{
    background-color: transparent;
    color: {p.text};
    spacing: 6px;
}}
QProgressBar {{
    background-color: {p.bg};
    color: {p.text};
    border: 1px solid {p.divider};
    border-radius: 6px;
    text-align: center;
    height: 20px;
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
    background-color: {p.divider};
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
    background-color: {p.divider};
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
    width: 10px;
}}
QStatusBar {{
    background-color: {p.surface};
    color: {p.muted};
    border-top: 1px solid {p.divider};
    padding: 4px 14px 6px 14px;
    min-height: 26px;
}}
QStatusBar::item {{
    border: none;
}}
QToolTip {{
    background-color: {p.control};
    color: {p.text};
    border: 1px solid {p.divider};
    padding: 5px 8px;
    border-radius: 6px;
}}
"""
