"""Color palettes, fonts, and layout constants for the Tkinter interface."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    surface: str
    surface_alt: str
    sidebar: str
    header: str
    header_text: str
    header_muted: str
    header_button_bg: str
    header_button_hover: str
    text: str
    muted: str
    border: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_text: str
    button_bg: str
    button_hover: str
    input_bg: str
    input_border: str
    status_bg: str
    neutral_bg: str
    neutral_text: str
    success: str
    success_bg: str
    danger: str
    danger_bg: str
    warning: str
    scrollbar: str
    scrollbar_hover: str
    selection_bg: str
    selection_fg: str
    log_bg: str
    log_text: str


LIGHT_PALETTE = Palette(
    name="light",
    bg="#EEF2F7",
    surface="#FFFFFF",
    surface_alt="#F8FAFC",
    sidebar="#FFFFFF",
    header="#0F172A",
    header_text="#F8FAFC",
    header_muted="#94A3B8",
    header_button_bg="#1E293B",
    header_button_hover="#334155",
    text="#0F172A",
    muted="#64748B",
    border="#DCE3EC",
    accent="#2563EB",
    accent_hover="#1D4ED8",
    accent_pressed="#1E40AF",
    accent_text="#FFFFFF",
    button_bg="#F1F5F9",
    button_hover="#E2E8F0",
    input_bg="#FFFFFF",
    input_border="#CBD5E1",
    status_bg="#E1E8F0",
    neutral_bg="#E2E8F0",
    neutral_text="#475569",
    success="#15803D",
    success_bg="#DCFCE7",
    danger="#B91C1C",
    danger_bg="#FEE2E2",
    warning="#B45309",
    scrollbar="#CBD5E1",
    scrollbar_hover="#94A3B8",
    selection_bg="#DBEAFE",
    selection_fg="#0F172A",
    log_bg="#F8FAFC",
    log_text="#0F172A",
)

DARK_PALETTE = Palette(
    name="dark",
    bg="#0B1220",
    surface="#111A2E",
    surface_alt="#162238",
    sidebar="#111A2E",
    header="#0B1220",
    header_text="#F8FAFC",
    header_muted="#94A3B8",
    header_button_bg="#1A2740",
    header_button_hover="#26385A",
    text="#E2E8F0",
    muted="#94A3B8",
    border="#24324B",
    accent="#3B82F6",
    accent_hover="#2563EB",
    accent_pressed="#1D4ED8",
    accent_text="#FFFFFF",
    button_bg="#1E293B",
    button_hover="#334155",
    input_bg="#0F172A",
    input_border="#334155",
    status_bg="#0F172A",
    neutral_bg="#1E293B",
    neutral_text="#CBD5E1",
    success="#4ADE80",
    success_bg="#123524",
    danger="#F87171",
    danger_bg="#3B1A1A",
    warning="#FBBF24",
    scrollbar="#334155",
    scrollbar_hover="#475569",
    selection_bg="#1E3A8A",
    selection_fg="#F8FAFC",
    log_bg="#0B1220",
    log_text="#E2E8F0",
)

PALETTES = {"light": LIGHT_PALETTE, "dark": DARK_PALETTE}


def get_palette(name: str) -> Palette:
    return PALETTES.get(name, LIGHT_PALETTE)


WINDOW_WIDTH = 1140
WINDOW_HEIGHT = 720
MIN_WIDTH = 1020
MIN_HEIGHT = 640
SIDEBAR_WIDTH = 310

FONT_FAMILY = "Segoe UI"
FONT_MONO_FAMILY = "Consolas"

FONT_TITLE = (FONT_FAMILY, 16, "bold")
FONT_SUBTITLE = (FONT_FAMILY, 9)
FONT_SECTION = (FONT_FAMILY, 12, "bold")
FONT_CARD_TITLE = (FONT_FAMILY, 11, "bold")
FONT_BODY = (FONT_FAMILY, 10)
FONT_BODY_BOLD = (FONT_FAMILY, 10, "bold")
FONT_SMALL = (FONT_FAMILY, 9)
FONT_SMALL_BOLD = (FONT_FAMILY, 9, "bold")
FONT_TINY_BOLD = (FONT_FAMILY, 8, "bold")
FONT_MONO = (FONT_MONO_FAMILY, 9)
