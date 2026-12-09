"""WCAG AA contrast for every text colour in both palettes."""

import pytest

from src.ui.theme import theme_palette

_TEXT = ("ink", "muted", "accent", "ok", "bad", "warn", "info")


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("dark", [False, True])
def test_text_colours_meet_aa(dark):
    pal = theme_palette(dark)
    for name in _TEXT:
        for ground in ("bg", "surface", "raised"):
            assert _ratio(pal[name], pal[ground]) >= 4.5, (dark, name, ground)
    # Primary buttons: accent_ink on accent, in both rest and hover states.
    for fill in ("accent", "accent_hover"):
        assert _ratio(pal["accent_ink"], pal[fill]) >= 4.5, (dark, fill)
    # Solid red confirm buttons: bad_ink on bad.
    assert _ratio(pal["bad_ink"], pal["bad"]) >= 4.5, dark
