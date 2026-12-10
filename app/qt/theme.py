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
    t = dict(DEFAULT)
    f = Path.home() / ".config/omarchy/current/theme/colors.toml"
    try:
        kv = dict(re.findall(r'(?m)^\s*([A-Za-z0-9_]+)\s*=\s*"([^"]+)"', f.read_text()))
    except OSError:
        return t
    bg, fg, acc = _hex(kv.get("background")), _hex(kv.get("foreground")), _hex(kv.get("accent"))
    if bg and fg and _lum(bg) < 0.35:  # dark themes only: a light theme keeps Hyprsidius's dark set
        t.update(bg=bg, panel=_mix(bg, fg, 0.03), raised=_mix(bg, fg, 0.06), hover=_mix(bg, fg, 0.10),
                 text=fg, dim=_mix(fg, bg, 0.42), faint=_mix(fg, bg, 0.62))
    if acc and bg and abs(_lum(acc) - _lum(bg)) > 0.2:  # an accent that stands out; else keep ours
        t["accent"] = acc
        t["accentText"] = "#0d0e12" if _lum(acc) > 0.45 else "#ffffff"
    for k, name in (("danger", "color1"), ("good", "color2"), ("warn", "color3")):
        if _hex(kv.get(name)):
            t[k] = _hex(kv[name])
    return t
