"""Colours for the Qt front end: from the current Omarchy theme when there is one, else Hyprsidius's own dark set."""

import re
from pathlib import Path

DEFAULT = {"bg": "#0d0e12", "panel": "#121318", "raised": "#181a21", "hover": "#20232c", "line": "#14ffffff",
           "text": "#e9e9ef", "dim": "#8a8c98", "faint": "#5c5e69", "accent": "#7aa2f7", "accentText": "#0d0e12",
           "danger": "#f7768e", "good": "#9ece6a", "warn": "#e0af68"}


def _hex(v):
    m = re.search(r"#?([0-9a-fA-F]{6})", v or "")
    return "#" + m[1].lower() if m else None


def _lum(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def colours():
    """Hyprsidius's own palette, so the app looks the same on every theme. Only the accent comes from the
    current Omarchy theme, and only when it's a real colour that stands out on the dark background."""
    import colorsys
    t = dict(DEFAULT)
    f = Path.home() / ".config/omarchy/current/theme/colors.toml"
    try:
        kv = dict(re.findall(r'(?m)^\s*([A-Za-z0-9_]+)\s*=\s*"([^"]+)"', f.read_text()))
    except OSError:
        return t
    acc = _hex(kv.get("accent"))
    if acc:
        r, g, b = (int(acc[i:i + 2], 16) / 255 for i in (1, 3, 5))
        _h, sat, val = colorsys.rgb_to_hsv(r, g, b)
        if sat > 0.25 and val > 0.45:
            t["accent"] = acc
            t["accentText"] = "#0d0e12" if _lum(acc) > 0.45 else "#ffffff"
    return t
