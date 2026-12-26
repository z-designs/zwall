"""macOS Sonoma/Sequoia-inspired adaptive Light & Dark theme tokens and QSS."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication


@dataclass(frozen=True)
class ThemePalette:
    is_dark: bool
    window_bg: str
    sidebar_bg: str
    sidebar_border: str
    surface_bg: str
    surface_alt: str
    surface_border: str
    card_bg: str
    card_hover_border: str
    ink_primary: str
    ink_secondary: str
    ink_muted: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_tint: str
    button_bg: str
    button_hover: str
    button_border: str
    input_bg: str
    input_border: str
    divider: str
    badge_bg: str
    toast_bg: str
    toast_ink: str
    success: str
    danger: str


LIGHT_PALETTE = ThemePalette(
    is_dark=False,
    window_bg="#F5F5F7",
    sidebar_bg="#ECECEE",
    sidebar_border="#DCDCE0",
    surface_bg="#FFFFFF",
    surface_alt="#F8F8FA",
    surface_border="#E2E2E6",
    card_bg="#E8E8EC",
    card_hover_border="#B8B8C0",
    ink_primary="#1D1D1F",
    ink_secondary="#6E6E73",
    ink_muted="#8E8E93",
    accent="#007AFF",
    accent_hover="#0066D6",
    accent_pressed="#0055B3",
    accent_tint="rgba(0, 122, 255, 0.14)",
    button_bg="#FFFFFF",
    button_hover="#F2F2F5",
    button_border="#D2D2D7",
    input_bg="#FFFFFF",
    input_border="#D2D2D7",
    divider="#E5E5EA",
    badge_bg="rgba(29, 29, 31, 0.72)",
    toast_bg="#1D1D1F",
    toast_ink="#F5F5F7",
    success="#28A745",
    danger="#FF3B30",
)

DARK_PALETTE = ThemePalette(
    is_dark=True,
    window_bg="#1E1E20",
    sidebar_bg="#252528",
    sidebar_border="#343438",
    surface_bg="#2A2A2E",
    surface_alt="#232326",
    surface_border="#3A3A3F",
    card_bg="#333338",
    card_hover_border="#585860",
    ink_primary="#F5F5F7",
    ink_secondary="#A1A1A6",
    ink_muted="#7A7A80",
    accent="#0A84FF",
    accent_hover="#2B95FF",
    accent_pressed="#006BE0",
    accent_tint="rgba(10, 132, 255, 0.22)",
    button_bg="#35353A",
    button_hover="#414147",
    button_border="#48484F",
    input_bg="#1F1F22",
    input_border="#3E3E44",
    divider="#35353A",
    badge_bg="rgba(18, 18, 20, 0.78)",
    toast_bg="#F5F5F7",
    toast_ink="#1D1D1F",
    success="#30D158",
    danger="#FF453A",
)


def detect_system_dark() -> bool:
    app = QGuiApplication.instance()
    if app is not None:
        hints = app.styleHints()
        if hasattr(hints, "colorScheme"):
            scheme = hints.colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return True
            if scheme == Qt.ColorScheme.Light:
                return False
        pal = app.palette()
        return pal.window().color().lightness() < 128
    return False


def resolve_palette(theme_mode: str) -> ThemePalette:
    if theme_mode == "dark":
        return DARK_PALETTE
    if theme_mode == "light":
        return LIGHT_PALETTE
    return DARK_PALETTE if detect_system_dark() else LIGHT_PALETTE


def build_stylesheet(p: ThemePalette) -> str:
    return f"""
    QMainWindow, QWidget#RootWindow {{
        background-color: {p.window_bg};
        color: {p.ink_primary};
        font-family: "Inter", "Cantarell", "Noto Sans", "SF Pro Text", sans-serif;
        font-size: 13px;
    }}

    QWidget {{
        color: {p.ink_primary};
    }}

    /* Sidebar */
    QFrame#Sidebar {{
        background-color: {p.sidebar_bg};
        border-right: 1px solid {p.sidebar_border};
    }}

    QLabel#BrandTitle {{
        font-size: 16px;
        font-weight: 600;
        color: {p.ink_primary};
    }}

    QLabel#BrandSubtitle {{
        font-size: 11px;
        color: {p.ink_secondary};
    }}

    QLabel#SidebarSection {{
        font-size: 12px;
        font-weight: 600;
        color: {p.ink_secondary};
        padding: 8px 10px 4px 10px;
    }}

    QLineEdit#SearchInput {{
        background-color: {p.input_bg};
        border: 1px solid {p.input_border};
        border-radius: 8px;
        padding: 6px 10px;
        color: {p.ink_primary};
        selection-background-color: {p.accent};
    }}
    QLineEdit#SearchInput:focus {{
        border: 1.5px solid {p.accent};
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        border: none;
        border-radius: 8px;
        padding: 7px 10px;
        text-align: left;
        font-size: 13px;
        font-weight: 500;
        color: {p.ink_primary};
    }}
    QPushButton#NavButton:hover {{
        background-color: {p.accent_tint};
    }}
    QPushButton#NavButton[active="true"] {{
        background-color: {p.accent};
        color: #FFFFFF;
        font-weight: 600;
    }}

    QPushButton#SmallIconButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 2px 7px;
        font-size: 14px;
        font-weight: 600;
        color: {p.ink_secondary};
    }}
    QPushButton#SmallIconButton:hover {{
        background-color: {p.button_hover};
        color: {p.ink_primary};
    }}

    /* Stage Card */
    QFrame#StageCard {{
        background-color: {p.surface_bg};
        border: 1px solid {p.surface_border};
        border-radius: 14px;
    }}

    QLabel#StageTitle {{
        font-size: 16px;
        font-weight: 600;
        color: {p.ink_primary};
    }}

    QLabel#StageMeta {{
        font-size: 12px;
        color: {p.ink_secondary};
    }}

    QLabel#PreviewCaption {{
        font-size: 12px;
        font-weight: 600;
        color: {p.ink_primary};
    }}

    QLabel#PreviewSubcaption {{
        font-size: 11px;
        color: {p.ink_secondary};
    }}

    QLabel#GalleryHeading {{
        font-size: 15px;
        font-weight: 600;
        color: {p.ink_primary};
    }}

    QLabel#GalleryCount {{
        font-size: 12px;
        color: {p.ink_secondary};
    }}

    QFrame#Hairline {{
        background-color: {p.divider};
        max-height: 1px;
        min-height: 1px;
    }}

    /* Buttons */
    QPushButton#PrimaryButton {{
        background-color: {p.accent};
        color: #FFFFFF;
        border: none;
        border-radius: 8px;
        padding: 7px 16px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {p.accent_hover};
    }}
    QPushButton#PrimaryButton:pressed {{
        background-color: {p.accent_pressed};
    }}
    QPushButton#PrimaryButton:disabled {{
        background-color: {p.button_border};
        color: {p.ink_muted};
    }}

    QPushButton#SecondaryButton {{
        background-color: {p.button_bg};
        color: {p.ink_primary};
        border: 1px solid {p.button_border};
        border-radius: 8px;
        padding: 7px 14px;
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton#SecondaryButton:hover {{
        background-color: {p.button_hover};
    }}
    QPushButton#SecondaryButton:disabled {{
        color: {p.ink_muted};
    }}

    QPushButton#QuietLinkButton {{
        background-color: transparent;
        border: none;
        padding: 2px 6px;
        font-size: 12px;
        font-weight: 500;
        color: {p.accent};
    }}
    QPushButton#QuietLinkButton:hover {{
        text-decoration: underline;
    }}

    /* Segmented toggle pills */
    QFrame#SegmentedContainer {{
        background-color: {p.surface_alt};
        border: 1px solid {p.surface_border};
        border-radius: 8px;
        padding: 2px;
    }}
    QPushButton#SegmentButton {{
        background-color: transparent;
        border: none;
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 500;
        color: {p.ink_secondary};
    }}
    QPushButton#SegmentButton[active="true"] {{
        background-color: {p.surface_bg};
        color: {p.ink_primary};
        font-weight: 600;
        border: 1px solid {p.surface_border};
    }}

    /* ComboBox */
    QComboBox {{
        background-color: {p.button_bg};
        border: 1px solid {p.button_border};
        border-radius: 8px;
        padding: 5px 28px 5px 10px;
        color: {p.ink_primary};
        min-height: 20px;
    }}
    QComboBox:hover {{
        background-color: {p.button_hover};
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 24px;
        border: none;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p.surface_bg};
        border: 1px solid {p.surface_border};
        border-radius: 8px;
        selection-background-color: {p.accent};
        selection-color: #FFFFFF;
        padding: 4px;
    }}

    /* CheckBox */
    QCheckBox {{
        spacing: 8px;
        color: {p.ink_primary};
        font-size: 12.5px;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {p.button_border};
        background-color: {p.input_bg};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p.accent};
        border: 1px solid {p.accent};
    }}

    /* ScrollArea & ScrollBars */
    QScrollArea {{
        background-color: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 4px 2px 4px 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p.button_border};
        min-height: 32px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p.ink_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    /* Toast */
    QLabel#ToastBanner {{
        background-color: {p.toast_bg};
        color: {p.toast_ink};
        border-radius: 10px;
        padding: 9px 18px;
        font-size: 13px;
        font-weight: 500;
    }}
    """
