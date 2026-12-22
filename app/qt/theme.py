"""Colours for the Qt front end: from the current Omarchy theme when there is one, else Hyprsidius's own dark set."""

import re
from pathlib import Path

DEFAULT = {"bg": "#010b0c", "panel": "#030c0d", "raised": "#071315", "hover": "#12272a", "line": "#168fe0e4",
           "text": "#e6f5f5", "dim": "#7f999c", "faint": "#4f6c6f", "accent": "#7ce8ea", "accentText": "#010b0c",
           "danger": "#ff7d88", "good": "#8ed9a0", "warn": "#efc27a"}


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
            t["accentText"] = "#010b0c" if _lum(acc) > 0.45 else "#ffffff"
    return t
