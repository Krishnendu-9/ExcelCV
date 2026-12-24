"""Colour helpers: parsing, WCAG contrast, and keeping text readable on a background."""

from __future__ import annotations

from typing import Optional

RGB = tuple[float, float, float]

# WCAG 2 minimum contrast for large text (18 pt, or 14 pt bold): names and headings.
LARGE_TEXT_CONTRAST = 3.0


def hex_to_rgb(value: Optional[str]) -> Optional[RGB]:
    """'#rrggbb' or 'rrggbb' as channels from 0 to 1, or None if it is not that."""
    text = (value or "").strip().lstrip("#")
    if len(text) != 6:
        return None
    try:
        return (int(text[0:2], 16) / 255, int(text[2:4], 16) / 255, int(text[4:6], 16) / 255)
    except ValueError:
        return None


def rgb_to_hex(rgb: RGB) -> str:
    return "#" + "".join(f"{round(min(1.0, max(0.0, c)) * 255):02x}" for c in rgb)


def css_hex(value: Optional[str], fallback: Optional[str] = None) -> Optional[str]:
    """*value* rewritten as '#rrggbb', or *fallback* if it is not a hex colour.

    The builder writes the accent colour into a <style> block that headless Chromium
    renders for the PDF, and the colour can come from an uploaded backup, so only a
    colour rebuilt from its three channels may reach the page.
    """
    rgb = hex_to_rgb(value)
    return rgb_to_hex(rgb) if rgb is not None else fallback


def _luminance(rgb: RGB) -> float:
    def channel(c: float) -> float:
        c = min(1.0, max(0.0, c))
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: RGB, b: RGB) -> float:
    """WCAG contrast ratio between two colours, from 1 (identical) to 21."""
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable_on(colour: str, background: str, min_ratio: float = LARGE_TEXT_CONTRAST) -> str:
    """*colour*, lightened or darkened just enough to reach *min_ratio* on *background*.

    Colours that already reach it, and values that are not '#rrggbb', come back unchanged.
    """
    fg, bg = hex_to_rgb(colour), hex_to_rgb(background)
    if fg is None or bg is None or contrast_ratio(fg, bg) >= min_ratio:
        return colour
    target = (1.0, 1.0, 1.0) if _luminance(bg) < 0.5 else (0.0, 0.0, 0.0)
    for step in range(1, 21):
        t = step / 20
        mixed: RGB = (
            fg[0] + (target[0] - fg[0]) * t,
            fg[1] + (target[1] - fg[1]) * t,
            fg[2] + (target[2] - fg[2]) * t,
        )
        if contrast_ratio(mixed, bg) >= min_ratio:
            return rgb_to_hex(mixed)
    return rgb_to_hex(target)
