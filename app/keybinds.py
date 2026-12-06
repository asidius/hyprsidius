"""Keybinds: read Hyprland's current binds, compare key combos, and turn your changes into Lua."""

import re
import uuid
from pathlib import Path

from core import hypr_json, lua_q

MOD_BITS = [(64, "SUPER"), (4, "CTRL"), (8, "ALT"), (1, "SHIFT"), (2, "CAPS"), (16, "MOD2"), (32, "MOD3"),
            (128, "MOD5")]
ORDER = [m for _, m in MOD_BITS]
ALIASES = {"CONTROL": "CTRL", "WIN": "SUPER", "LOGO": "SUPER", "MOD4": "SUPER", "META": "SUPER",
           "MOD1": "ALT", "SUPER_L": "SUPER", "SUPER_R": "SUPER"}

NAMES = {
    "exec": "Run", "killactive": "Close window", "forcekillactive": "Kill window",
    "togglefloating": "Float or tile window", "setfloating": "Float window", "fullscreen": "Fullscreen",
    "pseudo": "Pseudotile", "pin": "Pin window", "workspace": "Go to workspace",
    "movetoworkspace": "Move window to workspace", "movetoworkspacesilent": "Send window to workspace",
    "movefocus": "Focus", "movewindow": "Move window", "togglespecialworkspace": "Toggle special workspace",
    "layoutmsg": "Layout", "exit": "Exit Hyprland", "resizeactive": "Resize window", "togglesplit": "Toggle split",
    "cyclenext": "Next window", "focusmonitor": "Focus monitor", "global": "Shortcut", "submap": "Submap",
}
DIRS = {"l": "left", "r": "right", "u": "up", "d": "down", "left": "left", "right": "right", "up": "up",
        "down": "down"}


def norm(combo):
    """'super+shift+q' -> 'SUPER + SHIFT + Q' (stable order, so combos can be compared)."""
    parts = [p.strip() for p in str(combo).replace(",", "+").split("+") if p.strip()]
    mods, key = set(), ""
    for p in parts:
        u = ALIASES.get(p.upper(), p.upper())
        if u in ORDER:
            mods.add(u)
        else:
            key = p.upper() if len(p) == 1 else p
    return " + ".join([m for m in ORDER if m in mods] + ([key] if key else []))


def same(a, b):
    return norm(a).lower() == norm(b).lower()


def from_hypr(b):
    mods = [name for bit, name in MOD_BITS if int(b.get("modmask", 0)) & bit]
    key = b.get("key") or (f"code:{b['keycode']}" if b.get("keycode") else "")
    return norm(" + ".join(mods + [key]))


# physical key positions (Hyprland "code:N" = xkb keycode), US-style names; used to show readable keys
_ROWS = {10: "1234567890-=", 24: "QWERTYUIOP[]", 38: "ASDFGHJKL;'", 52: "ZXCVBNM,./"}
KEYCODES = {c0 + i: ch for c0, row in _ROWS.items() for i, ch in enumerate(row)}
KEYCODES.update({9: "Escape", 22: "Backspace", 23: "Tab", 36: "Return", 65: "Space", 49: "`", 51: "\\",
                 67: "F1", 68: "F2", 69: "F3", 70: "F4", 71: "F5", 72: "F6", 73: "F7", 74: "F8", 75: "F9",
                 76: "F10", 95: "F11", 96: "F12", 110: "Home", 111: "Up", 112: "Page Up", 113: "Left",
                 114: "Right", 115: "End", 116: "Down", 117: "Page Down", 118: "Insert", 119: "Delete",
                 107: "Print", 87: "Num 1", 88: "Num 2", 89: "Num 3", 83: "Num 4", 84: "Num 5", 85: "Num 6",
                 79: "Num 7", 80: "Num 8", 81: "Num 9", 90: "Num 0"})
MOD_WORDS = {"SUPER": "Super", "CTRL": "Ctrl", "ALT": "Alt", "SHIFT": "Shift"}


def pretty(combo):
    """'SUPER + ALT + code:10' -> 'Super + Alt + 1'. Display only; the combo itself stays as Hyprland has it."""
    out = []
    for p in [x.strip() for x in str(combo).split(" + ") if x.strip()]:
        m = re.fullmatch(r"code:(\d+)", p, re.I)
        if m:
            p = KEYCODES.get(int(m[1]), p)
        else:
            p = MOD_WORDS.get(p.upper(), p)
        out.append(p)
    return " + ".join(out)


DSP_NAMES = {
    "window.close": "Close window", "window.kill": "Kill window", "window.float": "Float or tile window",
    "window.fullscreen": "Fullscreen", "window.pseudo": "Pseudotile", "window.pin": "Pin window",
    "window.move": "Move window", "window.drag": "Drag window", "window.resize": "Resize window",
    "window.cycle_next": "Next window", "window.toggle_group": "Toggle group", "focus": "Focus",
    "layout": "Layout", "exec_cmd": "Run", "exit": "Exit Hyprland", "workspace.toggle_special": "Special workspace",
    "workspace.move": "Move workspace", "float": "Float or tile window", "close": "Close window",
    "fullscreen": "Fullscreen", "pseudo": "Pseudotile", "pin": "Pin window", "kill": "Kill window",
    "move": "Move window", "drag": "Drag window", "resize": "Resize window", "exec": "Run",
}


def describe(dispatcher, arg):
    d = str(dispatcher or "")
    if d.startswith("function"):
        return "Custom action from your Lua config"
    # Lua binds: Hyprland only reports "hl.dispatcher(float)" and an internal reference number as the argument
    m = re.fullmatch(r"hl\.dispatcher\((.*)\)", d)
    if m or d.startswith("hl."):
        key = (m[1] if m else d.removeprefix("hl.dsp.")).strip()
        return DSP_NAMES.get(key, key.replace("_", " ").replace(".", " ") or "Hyprland action")
    name = NAMES.get(d, d.replace("hl.dsp.", "").replace("_", " ") or "Hyprland action")
    arg = str(arg or "").strip()
    return f"{name}: {arg}" if arg else name


def _lua_files():
    from core import HYPR_DIR, RULES_FILE
    roots = [HYPR_DIR, Path.home() / ".local/share/omarchy/default/hypr", Path("/usr/share/omarchy/default/hypr")]
    seen = set()
    for r in roots:
        try:
            for f in sorted(r.rglob("*.lua")):
                if f != RULES_FILE and f not in seen:
                    seen.add(f)
                    yield f
        except OSError:
            continue


_STR = r'"((?:[^"\\]|\\.)*)"'


def _friendly(rest):
    m = re.search(r"(?:exec_cmd|\bX)\s*\(\s*" + _STR, rest)
    if m:
        return "Run: " + m[1].replace("\\\\", "\\")
    m = re.search(r"hl\.dsp\.([a-z_.]+)\(([^)]*)\)", rest)
    if m:
        name = DSP_NAMES.get(m[1], m[1].replace("_", " ").replace(".", " "))
        a = re.findall(r'(?:direction|workspace|mode|action)\s*=\s*"?([\w:+-]+)"?', m[2])
        if not a and m[2].strip().strip('"'):
            a = [m[2].strip().strip('"')]
        a = [x for x in a if x != "toggle"]
        if m[1] in ("window.fullscreen", "fullscreen"):
            return {"1": "Maximize window"}.get(a[0] if a else "", "Fullscreen")
        return f"{name}: {', '.join(a)}" if a else name
    return ""


def source_actions():
    """What binds do, read from the Lua files (Hyprland itself only says 'hl.dispatcher(x)'). {combo: text}"""
    out = {}
    for f in _lua_files():
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        vars_ = dict(re.findall(r'\blocal\s+(\w+)\s*=\s*' + _STR, text))
        for line in text.splitlines():
            m = re.search(r"(?:hl\.bind|\bB)\s*\(\s*(.+?)\s*,\s*(?:function|hl\.|X\s*\(|NG\.|[\w.]+\s*\()", line)
            if not m:
                continue
            parts, ok = [], True
            for piece in re.split(r"\s*\.\.\s*", m[1]):
                piece = piece.strip()
                lit = re.fullmatch(_STR, piece)
                if lit:
                    parts.append(lit[1])
                elif piece in vars_:
                    parts.append(vars_[piece])
                else:
                    ok = False
                    break
            if not ok:
                continue
            what = _friendly(line[m.end(1):])
            if what:
                out.setdefault(norm("".join(parts)).lower(), what)
    return out


def _canon(combo):
    """Comparable form: 'code:107' and 'Print' both become 'print'."""
    out = []
    for p in norm(combo).split(" + "):
        m = re.fullmatch(r"code:(\d+)", p, re.I)
        out.append((KEYCODES.get(int(m[1]), p) if m else p).replace(" ", "").lower())
    return " + ".join(out)


def _table_command(desc, body):
    """Omarchy's  { webapp = "..." }  style actions, turned into the command Omarchy itself would run
    (same rules as command_from() in its helpers.lua). '' for kinds with no plain command."""
    import shlex
    q = shlex.quote
    kv = dict(re.findall(r'(\w+)\s*=\s*' + _STR, body))
    focus = bool(re.search(r"\bfocus\s*=\s*true", body))
    if "omarchy" in kv:
        return "omarchy-launch-" + kv["omarchy"]
    if "menu" in kv:
        return "omarchy-menu toggle " + q(kv["menu"])
    if "panel" in kv:
        return "omarchy-shell shell toggle " + q(kv["panel"])
    if "audio" in kv:
        return "omarchy-audio-output-volume " + q(kv["audio"])
    if "brightness" in kv:
        return "omarchy-brightness-display " + ("+5%" if kv["brightness"] == "raise" else "5%-")
    if "ipc" in kv:
        m = re.match(r"^(.+)\.([^.]+)$", kv["ipc"])
        return f"omarchy-shell {q(m[1])} {q(m[2])}" if m else ""
    if "panel_at" in kv:
        m = re.match(r"^([^:]+):(.+)$", kv["panel_at"])
        return f"omarchy-shell -q shell togglePanelAt {q(m[1] if m else 'right')} {q(m[2] if m else kv['panel_at'])}"
    if "webapp" in kv:
        return (f"omarchy-launch-or-focus-webapp {q(desc)} {q(kv['webapp'])}" if focus
                else f"omarchy-launch-webapp {q(kv['webapp'])}")
    if "tui" in kv:
        return ("omarchy-launch-or-focus-tui " if focus else "omarchy-launch-tui ") + q(kv["tui"])
    return ""


def source_command(combo, desc=None):
    """The command a bind runs, read from Omarchy-style lines  o.bind("KEYS", "Label", "command")  or
    o.bind("KEYS", "Label", { webapp = "..." })  or  hl.bind("KEYS", hl.dsp.exec_cmd("command")).
    Several files can bind the same keys (regional apps); the one whose label matches `desc` wins.
    '' when it can't be found."""
    want = _canon(combo)
    found = []  # (label, command)
    for f in _lua_files():
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            m = re.search(r'\bo\.bind\(\s*' + _STR + r'\s*,\s*' + _STR + r'\s*,\s*' + _STR, line)
            if m and _canon(m[1]) == want:
                found.append((m[2], m[3].replace('\\"', '"')))
                continue
            m = re.search(r'hl\.bind\(\s*' + _STR + r'\s*,\s*hl\.dsp\.exec_cmd\(\s*' + _STR, line)
            if m and _canon(m[1]) == want:
                found.append(("", m[2].replace('\\"', '"')))
                continue
            m = re.search(r'\bo\.bind\(\s*' + _STR + r'\s*,\s*' + _STR + r'\s*,\s*\{(.*?)\}', line)
            if m and _canon(m[1]) == want:
                cmd = _table_command(m[2], m[3])
                if cmd:
                    found.append((m[2], cmd))
    for label, cmd in found:
        if desc and label == desc:
            return cmd
    return found[0][1] if found else ""


# actions you can pick by hand: (label, dispatcher, argument hint or None when it takes none)
ACTIONS = [
    ("Go to workspace", "workspace", "Workspace number, for example 3"),
    ("Move window to workspace and go there", "movetoworkspace", "Workspace number, for example 3"),
    ("Send window to workspace, stay here", "movetoworkspacesilent", "Workspace number, for example 3"),
    ("Close window", "killactive", None),
    ("Float or tile window", "togglefloating", None),
    ("Fullscreen", "fullscreen", "0"),
    ("Maximize window", "fullscreen", "1"),
    ("Focus window in a direction", "movefocus", "left, right, up or down"),
    ("Move window in a direction", "movewindow", "left, right, up or down"),
    ("Pin window", "pin", None),
    ("Pseudotile", "pseudo", None),
    ("Toggle split", "togglesplit", None),
]


def guess_action(desc):
    """(dispatcher, arg) for a bind whose Lua action can't be read, guessed from its description. Or None."""
    t = str(desc or "").strip().lower()
    ws = lambda w: "name:gaming" if w.strip("., ") in ("the", "gaming") else w.strip("., ")
    m = re.search(r"(?:move|send) (?:the )?(?:active )?window to (?:the )?(?:workspace )?(\S+?)(?: workspace)?(?: and|$|\s)", t)
    if m and ws(m[1]) != "workspace":
        return ("movetoworkspacesilent" if re.search(r"silent|stay|send ", t) else "movetoworkspace", ws(m[1]))
    m = re.search(r"(?:go to|switch to|focus|show) (?:the )?(?:workspace )?(\S+?)(?: workspace)?$", t)
    if m and re.search(r"workspace", t) and ws(m[1]) != "workspace":
        return ("workspace", ws(m[1]))
    for pat, d, a in ((r"^(close|kill) (the )?(active )?window", "killactive", ""),
                      (r"(toggle )?float", "togglefloating", ""), (r"^maximi[sz]e", "fullscreen", "1"),
                      (r"^fullscreen", "fullscreen", "0"), (r"^pin", "pin", ""), (r"^pseudo", "pseudo", ""),
                      (r"toggle split|^layout: togglesplit", "togglesplit", "")):
        if re.search(pat, t):
            return (d, a)
    m = re.search(r"^focus (left|right|up|down)", t)
    if m:
        return ("movefocus", m[1])
    m = re.search(r"^move window (left|right|up|down)", t)
    if m:
        return ("movewindow", m[1])
    return None


def current_binds():
    """Hyprland's binds right now (yours included, once applied)."""
    out = []
    try:
        src = source_actions()
    except Exception:
        src = {}
    for b in hypr_json("binds") or []:
        if not isinstance(b, dict):
            continue
        combo = from_hypr(b)
        if not combo:
            continue
        out.append({"combo": combo, "dispatcher": b.get("dispatcher", ""), "arg": b.get("arg", ""),
                    "desc": b.get("description") or src.get(combo.lower()) or describe(b.get("dispatcher"), b.get("arg")),
                    "submap": b.get("submap", "") or "", "mouse": bool(b.get("mouse"))})
    return out


def lua_action(dispatcher, arg):
    """A Lua dispatcher for a bind's action, or None if Hyprsidius can't rebuild it."""
    d = str(dispatcher or "").strip()
    a = str(arg or "").strip()
    if d.startswith("hl.dsp."):
        return d if d.endswith(")") else None
    if d == "exec" and a:
        return f"hl.dsp.exec_cmd({lua_q(a)})"
    simple = {"killactive": "hl.dsp.window.close()", "forcekillactive": "hl.dsp.window.kill()",
              "togglefloating": 'hl.dsp.window.float({ action = "toggle" })',
              "pseudo": "hl.dsp.window.pseudo()", "pin": "hl.dsp.window.pin()",
              "togglesplit": 'hl.dsp.layout("togglesplit")'}
    if d in simple:
        return simple[d]
    if d == "fullscreen":
        return f"hl.dsp.window.fullscreen({{ mode = {int(a)} }})" if a.isdigit() else "hl.dsp.window.fullscreen()"
    if d == "workspace" and a:
        return f"hl.dsp.focus({{ workspace = {lua_q(a)} }})"
    if d == "movetoworkspacesilent" and a:
        return f"hl.dsp.window.move({{ workspace = {lua_q(a)}, follow = false }})"
    if d == "movetoworkspace" and a:
        # move quietly, then go there: a plain follow-move pulls a workspace shown on the other monitor over, swapping them
        return (f"function() hl.dispatch(hl.dsp.window.move({{ workspace = {lua_q(a)}, follow = false }})); "
                f"hl.dispatch(hl.dsp.focus({{ workspace = {lua_q(a)} }})) end")
    if d == "movefocus" and a.lower() in DIRS:
        return f"hl.dsp.focus({{ direction = {lua_q(DIRS[a.lower()])} }})"
    if d == "movewindow" and a.lower() in DIRS:
        return f"hl.dsp.window.move({{ direction = {lua_q(DIRS[a.lower()])} }})"
    if d == "togglespecialworkspace":
        return f"hl.dsp.workspace.toggle_special({lua_q(a or 'special')})"
    if d == "layoutmsg" and a:
        return f"hl.dsp.layout({lua_q(a)})"
    return None


def new_entry(**kw):
    e = {"id": uuid.uuid4().hex[:8], "keys": "", "replaces": "", "kind": "command", "command": "",
         "dispatcher": "", "arg": "", "label": ""}
    e.update(kw)
    return e


def entry_action(e):
    if e["kind"] == "command" and e["command"].strip():
        return f"hl.dsp.exec_cmd({lua_q(e['command'].strip())})"
    if e["kind"] == "original":
        return lua_action(e["dispatcher"], e["arg"])
    return None


def conflicts(combo, binds, entries, ignore_combo="", ignore_id=""):
    """Binds and your changes already using this combo (main keymap only)."""
    found = []
    moved_away = {norm(e["replaces"]).lower() for e in entries if e["replaces"] and e["id"] != ignore_id}
    for b in binds:
        if b["submap"] or not same(b["combo"], combo):
            continue
        if ignore_combo and same(b["combo"], ignore_combo):
            continue
        if norm(b["combo"]).lower() in moved_away and not any(
                same(e["keys"], combo) for e in entries if e["id"] != ignore_id and e["kind"] != "off"):
            continue  # that original was moved or turned off by one of your changes
        found.append({"combo": b["combo"], "desc": b["desc"], "bind": b})
    for e in entries:
        if e["id"] != ignore_id and e["kind"] != "off" and e["keys"] and same(e["keys"], combo):
            if not any(same(f["combo"], combo) and f["desc"] == (e["label"] or e["command"]) for f in found):
                found.append({"combo": e["keys"], "desc": e["label"] or e["command"] or "your keybind", "entry": e})
    return found


def build(entries):
    """Lua for your keybind changes. All keys involved are freed first, then yours are bound,
    so yours always win over defaults and one change can't undo another."""
    frees, binds = [], []
    for e in entries:
        keys = norm(e["keys"]) if e["keys"] else ""
        if e["replaces"] and (e["kind"] == "off" or not same(e["replaces"], keys)):
            frees.append(norm(e["replaces"]))
        if e["kind"] == "off" or not keys:
            continue
        act = entry_action(e)
        if not act:
            continue
        frees.append(keys)
        opts = ", { mouse = true }" if "mouse:" in keys.lower() else ""
        binds.append(f"hs_try({lua_q('keybind ' + keys)}, hl.bind, {lua_q(keys)}, {act}{opts})")
    seen, out = set(), []
    for k in frees:
        if k.lower() not in seen:
            seen.add(k.lower())
            out.append(f"hs_try({lua_q('free ' + k)}, hl.unbind, {lua_q(k)})")
    return out + binds
