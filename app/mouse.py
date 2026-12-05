"""Mouse and focus settings: read Hyprland's current values, write yours."""

from wsbehave import _opt

# key, Lua section, option, kind, default, label, subtitle, choices
OPTIONS = [
    ("follow_mouse", "input", "follow_mouse", "choice", 1, "Focus",
     "How windows get keyboard focus",
     ["Click to focus", "Follow the mouse", "Hover moves mouse focus, click moves keyboard focus",
      "Mouse and keyboard focus stay separate"]),
    ("mouse_refocus", "input", "mouse_refocus", "bool", True, "Refocus while moving inside a window",
     "With Follow the mouse: focus also changes without crossing a window edge", None),
    ("float_switch_override_focus", "input", "float_switch_override_focus", "choice", 1,
     "Between floating and tiled windows", "Whether moving the mouse across them changes focus",
     ["Don't change focus", "Change focus", "Change focus, also between floating windows"]),
    ("focus_on_close", "input", "focus_on_close", "choice", 0, "When a window closes, focus",
     None, ["The next window in the layout", "The window under the mouse"]),
    ("focus_on_activate", "misc", "focus_on_activate", "bool", False, "Focus apps that ask for attention",
     "For example a link opening in your browser", None),
    ("no_warps", "cursor", "no_warps", "bool", False, "Keep the mouse where it is when focus moves",
     "Off: the cursor jumps to the newly focused window", None),
    ("warp_on_change_workspace", "cursor", "warp_on_change_workspace", "choice", 0,
     "Move the mouse when switching workspace", None, ["No", "Yes, to the last focused window", "Always"]),
    ("hide_on_key_press", "cursor", "hide_on_key_press", "bool", False, "Hide the cursor while typing", None, None),
    ("inactive_timeout", "cursor", "inactive_timeout", "int", 0, "Hide the cursor when idle",
     "Seconds; 0 never hides it", (0, 120)),
    ("sensitivity", "input", "sensitivity", "float", 0.0, "Mouse speed", "-1 slowest to 1 fastest; 0 unchanged",
     (-1.0, 1.0)),
    ("accel_profile", "input", "accel_profile", "choice", 0, "Acceleration", None,
     ["Default", "Flat (no acceleration)", "Adaptive"]),
]
ACCEL = ["", "flat", "adaptive"]


def current():
    """Hyprland's current values (falls back to its defaults)."""
    out = {}
    for key, sec, opt, kind, dflt, *_ in OPTIONS:
        v = _opt(f"{sec}:{opt}")
        try:
            if kind == "bool":
                v = bool(int(v)) if v is not None else dflt
            elif kind in ("choice", "int") and key != "accel_profile":
                v = int(v) if v is not None else dflt
            elif kind == "float":
                v = float(v) if v is not None else dflt
            elif key == "accel_profile":
                v = ACCEL.index(str(v)) if str(v) in ACCEL else 0
        except (TypeError, ValueError):
            v = dflt
        out[key] = v
    return out


def build(m):
    if not m.get("managed"):
        return []
    out = []
    for key, sec, opt, kind, *_ in OPTIONS:
        if key not in m:
            continue
        v = m[key]
        if key == "accel_profile":
            if not v:
                continue
            val = f'"{ACCEL[int(v)]}"'
        elif kind == "bool":
            val = "true" if v else "false"
        elif kind == "float":
            val = f"{float(v):g}"
        else:
            val = str(int(v))
        out.append(f"pcall(hl.config, {{ {sec} = {{ {opt} = {val} }} }})")
    return out
