"""hyprsidius core: config, Hyprland IPC, rule matching, placement, Lua generation."""

import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

APP_ID = "dev.ptdev.Hyprsidius"
VERSION = "5.20.1"
CONFIG_VERSION = 3  # bump with a migration in _migrate() whenever the settings format changes
XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
CONFIG_DIR = XDG_CONFIG / "hyprsidius"
CONFIG_FILE = CONFIG_DIR / "sizes.json"
STATE_FILE = CONFIG_DIR / "state.json"
HYPR_DIR = XDG_CONFIG / "hypr"
HYPR_CONF = HYPR_DIR / "hyprland.conf"
LUA_CONF = HYPR_DIR / "hyprland.lua"
RULES_FILE = HYPR_DIR / "hyprsidius-rules.lua"
REQUIRE_LINE = 'require("hyprsidius-rules")'
PID_FILE = RUNTIME / "hyprsidius.pid"
TRAY_PID_FILE = RUNTIME / "hyprsidius-tray.pid"
APP_DIR = Path(__file__).resolve().parent
MAIN = APP_DIR / "main.py"
BIN = Path.home() / ".local" / "bin" / "hyprsidius"
AUTOSTART_RE = re.compile(r"(hyprsidius|hypr-floatsize)\S*\s+--daemon")
MARKERS = {"# hyprsidius", "-- hyprsidius", "# hypr-floatsize", "-- hypr-floatsize"}
INCLUDE_LINES = {REQUIRE_LINE, 'require("hypr-floatsize-rules")', "-- hyprsidius rules",
                 "-- hypr-floatsize rules"}

# Older name (Float Sizes / hypr-floatsize)
OLD_CONFIG_DIR = XDG_CONFIG / "hypr-floatsize"
OLD_RULES_FILE = HYPR_DIR / "hypr-floatsize-rules.lua"
OLD_PID_FILE = RUNTIME / "hypr-floatsize.pid"
OLD_TRAY_PID_FILE = RUNTIME / "hypr-floatsize-tray.pid"

MODES = ["", "float", "tile", "fullscreen", "maximize"]
MODE_LABELS = ["Leave as it opens", "Floating", "Tiled", "Fullscreen", "Maximized"]
POSITIONS = ["center", "saved", "none"]
POSITION_LABELS = ["Center on screen", "Saved position", "Don't move"]
ANCHORS = ["top-left", "top-right", "bottom-left", "bottom-right"]
ANCHOR_LABELS = ["Top left", "Top right", "Bottom left", "Bottom right"]
UNITS = ["px", "%"]
UNIT_LABELS = ["Pixels", "% of screen"]


def command(*args):
    """Command line that runs this app (used for autostart, binds and tray)."""
    base = [str(BIN)] if BIN.exists() else [sys.executable, str(MAIN)]
    return " ".join(shlex.quote(a) for a in [*base, *args])


# ---------------------------------------------------------------- config
RULE_DEFAULTS = {
    "enabled": True, "class": "", "profile": "", "title": "", "workspace": "", "mode": "",
    "on_open": False, "size": True, "size_unit": "px", "width": 1200, "height": 800,
    "position": "center", "anchor": "top-left", "pos_unit": "px", "x": 0, "y": 0,
    "monitor": None, "pin": False, "opacity": 1.0, "no_anim": False,
    "border": False, "border_size": 2, "border_color": "rgba(33ccffee)",
}


def normalize(r, cls=None):
    r = dict(r or {})
    if r.get("position") not in POSITIONS:
        r["position"] = "center" if r.get("center", True) else "none"
    r.pop("center", None)
    for k, v in RULE_DEFAULTS.items():
        r.setdefault(k, v)
    if cls is not None:
        r["class"] = cls
    if r["anchor"] not in ANCHORS:
        r["anchor"] = "top-left"
    for k in ("size_unit", "pos_unit"):
        if r[k] not in UNITS:
            r[k] = "px"
    r.setdefault("id", uuid.uuid4().hex[:8])
    return r


APPEARANCE_DEFAULTS = {
    "enabled": False, "border_size": 2, "active": ["rgba(33ccffee)", "rgba(00ff99ee)"],
    "gradient": True, "angle": 45, "inactive": "rgba(595959aa)", "rounding": 10,
    "gaps_in": 5, "gaps_out": 20,
    "palette": "off", "palette_image": "",   # palette "wallpaper": borders take their colours from the wallpaper
}
MONITOR_DEFAULTS = {
    "managed": False, "disabled": False, "mode": "preferred", "full_range": False,
    "refresh": 60, "position": "auto", "scale": 1.0, "transform": 0, "vrr": 0, "bitdepth": 8,
}
BIND_DEFAULTS = {"save_active": "SUPER + ALT + S", "apply_active": "SUPER + ALT + R",
                 "scene_save": ""}


def _migrate_old_name():
    if not CONFIG_DIR.exists() and OLD_CONFIG_DIR.exists():
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        for f in ("sizes.json", "state.json"):
            if (OLD_CONFIG_DIR / f).exists():
                shutil.copy2(OLD_CONFIG_DIR / f, CONFIG_DIR / f)


BACKUP_DIR = CONFIG_DIR / "backups"
KEEP_BACKUPS = 20


def backup_config(tag, once=False):
    """Copy the settings file into backups/. Never fails the caller."""
    try:
        if not CONFIG_FILE.exists():
            return None
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        if once and any(BACKUP_DIR.glob(f"sizes-{tag}-*.json")):
            return None
        dst = BACKUP_DIR / f"sizes-{tag}-{time.strftime('%Y%m%d-%H%M%S')}.json"
        shutil.copy2(CONFIG_FILE, dst)
        old = sorted(BACKUP_DIR.glob("sizes-*.json"), key=lambda p: p.stat().st_mtime)
        for p in old[:-KEEP_BACKUPS]:
            p.unlink(missing_ok=True)
        return dst
    except OSError:
        return None


def _disk_version(raw):
    if "version" in raw:
        return int(raw["version"])
    return 1 if raw else CONFIG_VERSION


def _migrate(cfg, ver):
    """Upgrade settings step by step. Each step only adds or converts; nothing the user set is dropped,
    and keys this version doesn't know are kept as they are."""
    if ver < 2:  # v1: {"apps": {class: rule}} -> v2: {"rules": [rule, ...]}
        rules = list(cfg.get("rules", []))
        for cls, r in (cfg.get("apps") or {}).items():
            if isinstance(r, dict):
                rules.append(normalize(r, cls))
        cfg["rules"] = rules
        cfg.pop("apps", None)
    if ver < 3:  # v3: Apps page
        cfg.setdefault("programs", {})
    return cfg


def load_config():
    _migrate_old_name()
    try:
        cfg = json.loads(CONFIG_FILE.read_text())
        if not isinstance(cfg, dict):
            raise ValueError
    except FileNotFoundError:
        cfg = {}
    except (OSError, ValueError):
        backup_config("unreadable", once=True)  # keep a damaged file instead of losing it on next save
        cfg = {}
    ver = _disk_version(cfg)
    if ver < CONFIG_VERSION:
        backup_config(f"v{ver}", once=True)
        cfg = _migrate(cfg, ver)
    cfg["rules"] = [r for r in (normalize(r) for r in cfg.get("rules", [])) if r["class"]]
    cfg["default"] = normalize(cfg.get("default", {"enabled": False}))
    cfg["appearance"] = {**APPEARANCE_DEFAULTS, **cfg.get("appearance", {})}
    cfg["monitors"] = {k: {**MONITOR_DEFAULTS, **v} for k, v in cfg.get("monitors", {}).items()}
    cfg.setdefault("profiles", {})
    cfg.setdefault("profile_override", "")
    cfg.setdefault("scenes", {})
    cfg["binds"] = {**BIND_DEFAULTS, **cfg.get("binds", {})}
    cfg.setdefault("tray", False)
    cfg.setdefault("float_self", True)
    cfg.setdefault("tray_commands", [{"name": "EAC setup (boot)", "command": "sudo eac-setup boot",
                                      "terminal": True}])
    cfg.setdefault("programs", {})
    cfg.setdefault("keybinds", [])
    cfg.setdefault("ws_behaviour", {})
    cfg.setdefault("app_homes", [])
    cfg.setdefault("mouse", {"managed": False})
    cfg["workspaces"] = {"managed": False, "map": {}, "block": True, **cfg.get("workspaces", {})}
    cfg["version"] = max(ver, CONFIG_VERSION)  # never mark settings as older than they are
    return cfg


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def save_config(cfg):
    try:
        disk = json.loads(CONFIG_FILE.read_text())
        if int(disk.get("version", 0)) > CONFIG_VERSION:
            backup_config(f"newer-v{disk['version']}", once=True)  # written by a newer Hyprsidius
    except (OSError, ValueError, AttributeError):
        pass
    _write_json(CONFIG_FILE, cfg)


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def set_state(**kw):
    st = load_state()
    st.update(kw)
    _write_json(STATE_FILE, st)


# ---------------------------------------------------------------- Hyprland IPC
def _live_sig():
    """The running Hyprland's instance id. An app started from an old session carries a stale one in its
    environment (the 'no monitors found' bug), so look for a socket that answers and adopt it."""
    base = RUNTIME / "hypr"
    try:
        dirs = sorted((d for d in base.iterdir() if (d / ".socket.sock").exists()),
                      key=lambda d: d.stat().st_mtime, reverse=True)
    except OSError:
        return None
    for d in dirs:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as t:
                t.settimeout(1)
                t.connect(str(d / ".socket.sock"))
            os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = d.name
            return d.name
        except OSError:
            continue
    return None


def _ipc(cmd, _retry=True):
    """Talk to Hyprland's control socket directly (no hyprctl process spawn)."""
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig and _retry:
        sig = _live_sig()
    if sig:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(3)
                s.connect(str(RUNTIME / "hypr" / sig / ".socket.sock"))
                s.sendall(cmd.encode())
                chunks = []
                while True:
                    d = s.recv(65536)
                    if not d:
                        break
                    chunks.append(d)
            return b"".join(chunks).decode(errors="replace")
        except OSError:
            if _retry:  # stale instance id: find the live one and try once more
                new = _live_sig()
                if new and new != sig:
                    return _ipc(cmd, False)
    try:
        if cmd.startswith("[[BATCH]]"):
            args = ["hyprctl", "--batch", cmd[9:]]
        elif cmd.startswith("j/"):
            args = ["hyprctl", "-j", *cmd[2:].split(" ")]
        else:
            args = ["hyprctl", *cmd.split(" ", 1)]
        return subprocess.run(args, capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return ""


def hypr_json(what):
    try:
        return json.loads(_ipc(f"j/{what}"))
    except ValueError:
        return []


def reload_hyprland():
    _ipc("reload")


_MODE = {"lua": None}


def lua_mode():
    if _MODE["lua"] is None:
        _MODE["lua"] = LUA_CONF.exists()
    return _MODE["lua"]


def _send(cmds):
    arg = ("[[BATCH]]" + ";".join(f"dispatch {c}" for c in cmds)) if len(cmds) > 1 else f"dispatch {cmds[0]}"
    return _ipc(arg).lower()


def dispatch_many(pairs):
    """pairs: [(classic, lua), ...] sent as one batch so changes land in the same frame."""
    if not pairs:
        return
    out = _send([p[1] if lua_mode() else p[0] for p in pairs])
    if "invalid dispatcher" in out or "hl.dispatch" in out or "expected a dispatcher" in out:
        _MODE["lua"] = not _MODE["lua"]
        _send([p[1] if lua_mode() else p[0] for p in pairs])


def lua_q(v):
    t = str(v).replace("\\", "\\\\").replace('"', '\\"')
    t = "".join(" " if (ord(ch) < 32 or ord(ch) == 127) else ch for ch in t)  # no raw newlines/CR/controls
    return '"' + t + '"'


def notify(title, body=""):
    if shutil.which("notify-send"):
        subprocess.Popen(["notify-send", "-a", "Hyprsidius", "-i", "hyprsidius", "-t", "2500", title, body],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- clients and monitors
def get_clients():
    return [c for c in hypr_json("clients")
            if c.get("mapped", True) and c.get("class") and not c.get("hidden")]


def find_client(addr):
    return next((c for c in hypr_json("clients") if c.get("address") == addr), None)


def mon_geom(m):
    """Logical x, y, width, height of a monitor."""
    w, h = m.get("width", 1920), m.get("height", 1080)
    if m.get("transform", 0) % 2:
        w, h = h, w
    s = m.get("scale") or 1
    return m.get("x", 0), m.get("y", 0), w / s, h / s


def monitor_for(client, r, mons):
    return (next((m for m in mons if r.get("monitor") and m.get("name") == r["monitor"]), None)
            or next((m for m in mons if m.get("id") == client.get("monitor")), None)
            or (mons[0] if mons else None))


def _pct(v):
    return round(v, 1)


def capture(c, r=None):
    """Read a window's size and position into rule fields, honouring the rule's units and anchor."""
    r = normalize(r or {})
    mons = hypr_json("monitors")
    mon = next((m for m in mons if m.get("id") == c.get("monitor")), None)
    ox, oy, mw, mh = mon_geom(mon) if mon else (0, 0, 1920, 1080)
    w, h = c["size"]
    x, y = c["at"][0] - ox, c["at"][1] - oy
    offx = mw - x - w if r["anchor"].endswith("right") else x
    offy = mh - y - h if r["anchor"].startswith("bottom") else y
    out = {"monitor": mon["name"] if mon else None}
    if r["size_unit"] == "%":
        out.update(width=_pct(w / mw * 100), height=_pct(h / mh * 100))
    else:
        out.update(width=int(w), height=int(h))
    if r["pos_unit"] == "%":
        out.update(x=_pct(offx / mw * 100), y=_pct(offy / mh * 100))
    else:
        out.update(x=int(round(offx)), y=int(round(offy)))
    return out


def target(c, r, mons):
    """Target size (w, h) and monitor-local position (x, y) for a client under a rule."""
    mon = monitor_for(c, r, mons)
    ox, oy, mw, mh = mon_geom(mon) if mon else (0, 0, 1920, 1080)
    if r["size"]:
        if r["size_unit"] == "%":
            tw, th = mw * float(r["width"]) / 100, mh * float(r["height"]) / 100
        else:
            tw, th = float(r["width"]), float(r["height"])
    else:
        tw, th = c["size"]
    offx = mw * float(r["x"]) / 100 if r["pos_unit"] == "%" else float(r["x"])
    offy = mh * float(r["y"]) / 100 if r["pos_unit"] == "%" else float(r["y"])
    lx = mw - tw - offx if r["anchor"].endswith("right") else offx
    ly = mh - th - offy if r["anchor"].startswith("bottom") else offy
    return int(round(tw)), int(round(th)), int(round(lx)), int(round(ly)), int(ox), int(oy)


def _move_relative():
    return load_state().get("move_relative")


def _move_pair(addr, px, py):
    t = f"address:{addr}"
    return (f"movewindowpixel exact {px} {py},{t}",
            f'hl.dsp.window.move({{ x = {px}, y = {py}, relative = false, window = "{t}" }})')


def already_applied(c, r, mons=None):
    mons = mons if mons is not None else hypr_json("monitors")
    tw, th, lx, ly, ox, oy = target(c, r, mons)
    if r["size"] and (abs(c["size"][0] - tw) > 2 or abs(c["size"][1] - th) > 2):
        return False
    if r["position"] == "saved" and (abs(c["at"][0] - ox - lx) > 2 or abs(c["at"][1] - oy - ly) > 2):
        return False
    if r["pin"] and not c.get("pinned"):
        return False
    return True


def apply_rule(addr, rule, make_float=False, focus=False, client=None):
    r = normalize(rule)
    c = client or find_client(addr)
    if not c:
        return
    t = f"address:{addr}"
    lw = f'window = "{t}"'
    mons = hypr_json("monitors")
    tw, th, lx, ly, ox, oy = target(c, r, mons)
    pairs = []
    mode = r.get("mode") or ""
    if mode == "tile":
        if c.get("floating"):
            dispatch_many([(f"settiled {t}", f'hl.dsp.window.float({{ action = "toggle", {lw} }})')])
        return
    if mode in ("fullscreen", "maximize"):
        if not c.get("fullscreen"):
            m = 0 if mode == "fullscreen" else 1
            dispatch_many([(f"fullscreen {m},{t}", f"hl.dsp.window.fullscreen({{ mode = {m}, {lw} }})")])
        return
    if mode == "float":
        make_float = True
    if make_float and not c.get("floating"):
        pairs.append((f"setfloating {t}", f'hl.dsp.window.float({{ action = "toggle", {lw} }})'))
    if r["size"]:
        pairs.append((f"resizewindowpixel exact {tw} {th},{t}",
                      f"hl.dsp.window.resize({{ x = {tw}, y = {th}, relative = false, {lw} }})"))
    if r["pin"] and not c.get("pinned"):
        pairs.append((f"pin {t}", f"hl.dsp.window.pin({{ {lw} }})"))
    if focus:
        pairs.append((f"focuswindow {t}", f"hl.dsp.focus({{ {lw} }})"))
    calibrate = None
    if r["position"] == "center":
        center = ("centerwindow 1", f"hl.dsp.window.center({{ {lw} }})")
        if lua_mode() or focus:
            pairs.append(center)
        else:
            act = hypr_json("activewindow")
            if isinstance(act, dict) and act.get("address") == addr:
                pairs.append(center)
    elif r["position"] == "saved":
        rel = _move_relative()
        pairs.append(_move_pair(addr, *((lx, ly) if rel else (ox + lx, oy + ly))))
        if rel is None and (ox, oy) != (0, 0):
            calibrate = (ox, oy, lx, ly)
    dispatch_many(pairs)

    if calibrate:  # learn once whether "exact" moves are global or monitor-relative
        ox, oy, x, y = calibrate
        time.sleep(0.4)
        c2 = find_client(addr)
        if c2:
            ax, ay = c2["at"]
            if abs(ax - x - 2 * ox) < 4 and abs(ay - y - 2 * oy) < 4:
                set_state(move_relative=True)
                dispatch_many([_move_pair(addr, x, y)])
            elif abs(ax - x - ox) < 4 and abs(ay - y - oy) < 4:
                set_state(move_relative=False)


# ---------------------------------------------------------------- profiles
def current_monitor_names():
    return sorted(m["name"] for m in hypr_json("monitors") if m.get("name"))


def active_profile(cfg, names=None):
    if cfg.get("profile_override") in cfg["profiles"]:
        return cfg["profile_override"]
    names = sorted(names if names is not None else current_monitor_names())
    for name, p in cfg["profiles"].items():
        if sorted(p.get("monitors", [])) == names:
            return name
    return ""


def rule_in_profile(r, profile):
    return not r["profile"] or r["profile"] == profile


def opens_with_rule(r):
    """Whether the rule applies as the window opens. A window mode (Floating, Tiled, ...) is about how
    the window opens, so it always does; otherwise it's the "Apply when it opens" switch."""
    return bool(r.get("on_open")) or (r.get("mode") or "") in MODES[1:]


def rule_matches(r, c, profile, opened=False):
    if r["class"] != c.get("class", "") or not r["enabled"] or not rule_in_profile(r, profile):
        return False
    if opened and not opens_with_rule(r):
        return False
    if r["title"] and r["title"].lower() not in (c.get("title") or "").lower():
        return False
    ws = str(r["workspace"]).strip()
    w = c.get("workspace") or {}
    return not ws or ws in (str(w.get("id")), w.get("name"))


def match_rule(cfg, c, opened=False, profile=None):
    """First enabled rule that fits this window, else the default rule (never on open)."""
    profile = active_profile(cfg) if profile is None else profile
    for r in cfg["rules"]:
        if rule_matches(r, c, profile, opened):
            return r
    if opened or any(r["class"] == c.get("class") for r in cfg["rules"]):
        return None
    d = cfg["default"]
    return d if d["enabled"] else None


# ---------------------------------------------------------------- modelines
def cvt_rb(width, height, refresh=60.0):
    """CVT reduced-blanking (v1) modeline. Non-TV timings make AMD/Intel send full-range RGB
    over HDMI, which fixes washed-out colours on monitors that report TV modes."""
    h_pixels = width - width % 8
    v_lines = height
    aspect = width / height
    vsync = (4 if abs(aspect - 4 / 3) < .01 else 5 if abs(aspect - 16 / 9) < .01 else
             6 if abs(aspect - 16 / 10) < .01 else 7 if abs(aspect - 5 / 4) < .01
             or abs(aspect - 15 / 9) < .01 else 10)
    h_period_est = ((1_000_000 / refresh) - 460) / v_lines
    vbi_lines = int(460 / h_period_est) + 1
    vbi_lines = max(vbi_lines, 3 + vsync + 6)
    total_v = vbi_lines + v_lines
    total_h = h_pixels + 160
    clock = 0.25 * int((refresh * total_v * total_h / 1_000_000) / 0.25)
    return (f"modeline {clock:.2f} {h_pixels} {h_pixels + 48} {h_pixels + 80} {total_h} "
            f"{v_lines} {v_lines + 3} {v_lines + 3 + vsync} {total_v} +hsync -vsync")


# ---------------------------------------------------------------- Lua generation
def _num(v):
    f = float(v)
    return str(int(f)) if f == int(f) else f"{f:g}"


def _size_expr(r):
    if r["size_unit"] == "%":
        return (f'{{ "monitor_w*{_num(float(r["width"]) / 100)}", '
                f'"monitor_h*{_num(float(r["height"]) / 100)}" }}')
    return f"{{ {int(float(r['width']))}, {int(float(r['height']))} }}"


def _move_expr(r):
    def axis(off, unit, mon, win, far):
        o = f"{mon}*{_num(float(off) / 100)}" if unit == "%" else _num(off)
        if not far:
            return f'"{o}"' if unit == "%" else o
        return f'"{mon}-{win}-{o}"'
    x = axis(r["x"], r["pos_unit"], "monitor_w", "window_w", r["anchor"].endswith("right"))
    y = axis(r["y"], r["pos_unit"], "monitor_h", "window_h", r["anchor"].startswith("bottom"))
    return f"{{ {x}, {y} }}"


def _match(r, floating=None):
    m = [f"class = {lua_q('^(' + re.escape(r['class']) + ')$')}"]
    if r["title"]:
        m.append(f"title = {lua_q('(?i).*' + re.escape(r['title']) + '.*')}")
    if str(r["workspace"]).strip():
        m.append(f"workspace = {lua_q(str(r['workspace']).strip())}")
    if floating is not None:
        m.append(f"float = {'true' if floating else 'false'}")
    return "{ " + ", ".join(m) + " }"


def _rgba(v):
    return lua_q(v)


# ---------------------------------------------------------------- wallpaper palette
def current_wallpaper(cfg=None):
    """The image to take colours from: your chosen one, else Omarchy's or Noctalia's current wallpaper."""
    cfg = cfg or load_config()
    pick = os.path.expanduser(cfg.get("appearance", {}).get("palette_image") or "")
    if pick and os.path.isfile(pick):
        return pick
    prim = cfg.get("primary_monitor") or ""
    path = ""
    if True:  # Omarchy (or Omarchy's shell on another setup) keeps the active wallpaper as a link; it can be a video
        for link in (Path.home() / ".local/state/omarchy/current/background",
                     XDG_CONFIG / "omarchy/current/background"):
            real = os.path.realpath(link)
            if os.path.isfile(real) and real.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".avif")):
                return real
    files = sorted(NOCTALIA_DIR.glob("*.toml")) if NOCTALIA_DIR.exists() else []
    files.sort(key=lambda f: (f.name != "config.toml", f.name))
    for f in files + [NOCTALIA_STATE]:  # later files win, and your Settings-window changes come last
        wp = _toml(f).get("wallpaper")
        if not isinstance(wp, dict):
            continue
        for key in ("default", prim, "monitors"):
            v = wp.get(key)
            if key == "monitors" and isinstance(v, dict):
                v = v.get(prim)
            if isinstance(v, dict) and v.get("path"):
                path = os.path.expanduser(str(v["path"]))
        if isinstance(wp.get("path"), str):
            path = os.path.expanduser(wp["path"])
    return path if path and os.path.isfile(path) else None


def wallpaper_signature(cfg=None):
    p = current_wallpaper(cfg)
    try:
        return (p, os.stat(p).st_mtime) if p else None
    except OSError:
        return None


_PAL_CACHE = {}


def palette_from_image(path):
    """(accent, second accent, inactive) as 'rgba(rrggbbaa)' strings, or None if the image can't be read."""
    import colorsys
    try:
        key = (path, os.stat(path).st_mtime)
    except OSError:
        return None
    if key in _PAL_CACHE:
        return _PAL_CACHE[key]
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 96, 96, True)
    except Exception:
        return None
    px, n, rs = pb.get_pixels(), pb.get_n_channels(), pb.get_rowstride()
    bins = [[0.0, 0.0, 0.0, 0.0] for _ in range(12)]   # pixel count, r, g, b per hue slice
    tot = [0.0, 0.0, 0.0, 0]
    lit = [0.0, 0.0, 0.0, 0]
    for y in range(pb.get_height()):
        for x in range(pb.get_width()):
            i = y * rs + x * n
            r, g, b = px[i] / 255, px[i + 1] / 255, px[i + 2] / 255
            tot[0] += r; tot[1] += g; tot[2] += b; tot[3] += 1
            h, sat, v = colorsys.rgb_to_hsv(r, g, b)
            if v > 0.6:
                lit[0] += r; lit[1] += g; lit[2] += b; lit[3] += 1
            if sat < 0.25 or v < 0.2:
                continue
            bn = bins[int(h * 12) % 12]   # count pixels: a few vivid specks must not outvote a large muted area
            bn[0] += 1; bn[1] += r; bn[2] += g; bn[3] += b

    def hexs(r, g, b, a):
        return "rgba(%02x%02x%02x%02x)" % (round(r * 255), round(g * 255), round(b * 255), a)

    def visible(rgb):
        """The colour itself, only lifted enough to show as a border (hue and saturation kept)."""
        h, sat, v = colorsys.rgb_to_hsv(*rgb)
        return colorsys.hsv_to_rgb(h, sat, max(v, 0.72))

    def shade(rgb, dh=0.04, dv=0.8):
        h, sat, v = colorsys.rgb_to_hsv(*rgb)
        return colorsys.hsv_to_rgb((h + dh) % 1.0, sat, v * dv)

    n_px = max(tot[3], 1)
    avg = (tot[0] / n_px, tot[1] / n_px, tot[2] / n_px)
    coloured = sum(bn[0] for bn in bins)
    ranked = sorted(range(12), key=lambda k: -bins[k][0])
    if coloured / n_px >= 0.04:
        def mean(k):
            c, r, g, b = bins[k]
            return (r / c, g / c, b / c)
        first = ranked[0]
        # second: the next most common colour, if it's a real part of the picture; else a shade of the first
        second = next((k for k in ranked[1:] if bins[k][0] >= bins[first][0] * 0.25
                       and min(abs(k - first), 12 - abs(k - first)) >= 1), None)
        a = visible(mean(first))
        b = visible(mean(second)) if second is not None else shade(a)
    elif lit[3] / n_px >= 0.02:  # almost colourless (dark with cream or white lines): its light tone
        a = (lit[0] / lit[3], lit[1] / lit[3], lit[2] / lit[3])
        b = shade(a, 0.0, 0.78)
    else:  # dark and grey: soft white to grey
        a, b = colorsys.hsv_to_rgb(0, 0, 0.85), colorsys.hsv_to_rgb(0, 0, 0.6)
    ih, isat, iv = colorsys.rgb_to_hsv(*avg)
    ina = colorsys.hsv_to_rgb(ih, isat * 0.5, min(max(iv, 0.25), 0.4))
    res = (hexs(*a, 0xee), hexs(*b, 0xee), hexs(*ina, 0xaa))
    _PAL_CACHE.clear()
    _PAL_CACHE[key] = res
    return res


def build_lua(cfg, profile=None):
    profile = active_profile(cfg) if profile is None else profile
    out = ["-- Generated by hyprsidius. Changes here are overwritten; use the Hyprsidius app.",
           f"-- Active profile: {profile or 'none'}", "",
           "-- Runs a call; if Hyprland rejects it, says so in a notification instead of failing silently",
           "local function hs_try(what, f, ...)",
           "  local ok, err = pcall(f, ...)",
           "  if not ok then",
           "    local msg = (tostring(what) .. ': ' .. tostring(err)):gsub('[\"`$\\\\]', \"'\")",
           "    pcall(hl.exec_cmd, 'notify-send -a Hyprsidius \"Hyprsidius: Hyprland rejected a setting\" \"' .. msg .. '\"')",
           "  end",
           "end", ""]

    # monitors
    mons = [(n, m) for n, m in cfg["monitors"].items() if m["managed"]]
    if mons:
        out.append("-- Monitors")
    for name, m in mons:
        if m["disabled"]:
            out.append(f"pcall(hl.monitor, {{ output = {lua_q(name)}, disabled = true }})")
            continue
        mode = m["mode"]
        if m["full_range"]:
            res = re.match(r"(\d+)x(\d+)", mode or "")
            if res:
                mode = cvt_rb(int(res[1]), int(res[2]), float(m["refresh"]))
        fields = [f"output = {lua_q(name)}", f"mode = {lua_q(mode)}",
                  f"position = {lua_q(m['position'] or 'auto')}", f"scale = {_num(m['scale'])}"]
        if int(m["transform"]):
            fields.append(f"transform = {int(m['transform'])}")
        if int(m["bitdepth"]) == 10:
            fields.append("bitdepth = 10")
        out.append(f"pcall(hl.monitor, {{ {', '.join(fields)} }})")
        if int(m["vrr"]):
            out.append(f"pcall(hl.monitor, {{ output = {lua_q(name)}, vrr = {int(m['vrr'])} }})")
    if mons:
        out.append("")

    # app scaling (GTK / XWayland); Omarchy defaults to 2
    a = cfg.get("app_scale") or {}
    if a.get("managed"):
        v = str(int(a.get("value", 1)))
        out += ["-- App scaling", f'pcall(hl.env, "GDK_SCALE", "{v}")', f'pcall(hl.env, "STEAM_FORCE_DESKTOPUI_SCALING", "{v}.0")',
                'pcall(hl.config, { xwayland = { force_zero_scaling = true } })', ""]

    # Omarchy's cursor on other Hyprland setups (set from Tweaks)
    if cfg.get("cursor_adwaita"):
        out += ["-- Cursor", 'pcall(hl.env, "XCURSOR_THEME", "Adwaita")', 'pcall(hl.env, "XCURSOR_SIZE", "24")',
                'pcall(hl.env, "HYPRCURSOR_SIZE", "24")', ""]

    # primary monitor
    prim = cfg.get("primary_monitor")
    if prim:
        out.append("-- Primary monitor")
        out.append(f"pcall(hl.config, {{ cursor = {{ default_monitor = {lua_q(prim)} }} }})")
        if cfg.get("primary_ws1", True) and not cfg["workspaces"]["managed"]:
            out.append(f"pcall(hl.workspace_rule, {{ workspace = \"1\", monitor = {lua_q(prim)}, default = true }})")
        out.append(f'pcall(hl.on, "hyprland.start", function() hl.exec_cmd({lua_q(command("--x11-primary"))}) end)')
        out.append("")

    # workspaces: which monitor each one lives on (loaded after themes, so this wins)
    ws = cfg["workspaces"]
    if ws["managed"] and ws["map"]:
        out.append("-- Workspaces")
        firsts = {}
        for w in sorted(ws["map"], key=ws_sort_key):
            firsts.setdefault(ws["map"][w], w)
        if prim and prim in firsts and "1" in ws["map"] and ws["map"]["1"] == prim:
            firsts[prim] = "1"
        for w in sorted(ws["map"], key=ws_sort_key):
            mon = ws["map"][w]
            default = "true" if firsts.get(mon) == w else "false"
            # numbered workspaces always exist; named ones (gaming) only appear while something is on them
            keep = "true" if str(w).isdigit() else "false"
            out.append(f"pcall(hl.workspace_rule, {{ workspace = {lua_q(ws_selector(w))}, monitor = {lua_q(mon)}, "
                       f"persistent = {keep}, default = {default} }})")
        # Hyprland makes one workspace per monitor before rules apply; move them where they belong
        out.append(f'pcall(hl.on, "hyprland.start", function() hl.exec_cmd({lua_q(command("--place-workspaces", "--login"))}) end)')
        out.append("")
    # replug USB once after login (USB audio dongles that come up quiet); the helper skips a second run
    if cfg.get("usb_replug_login") and Path("/usr/local/lib/hyprsidius/usb-replug.sh").exists():
        secs = int(cfg.get("usb_replug_seconds", 3))
        out += ["-- Replug USB after login", 'pcall(hl.on, "hyprland.start", function() hl.exec_cmd('
                + lua_q(command("--usb-replug-login", "6")) + ") end)", ""]


    # keyboard shortcut for "Replug USB"
    key = (cfg.get("usb_replug_key") or "").strip()
    if key:
        out += ["-- Replug USB shortcut",
                f"hs_try({lua_q('Replug USB shortcut ' + key)}, hl.bind, {lua_q(key)}, "
                f"hl.dsp.exec_cmd({lua_q(command('--usb-replug'))}), {{ description = \"Replug USB devices\" }})", ""]

    # HDR switching for fullscreen HDR video
    if cfg.get("hdr", {}).get("managed"):
        out += ["-- HDR", f"pcall(hl.config, {{ render = {{ cm_auto_hdr = {int(cfg['hdr'].get('auto', 1))} }} }})", ""]

    # mouse and focus
    from mouse import build as build_mouse
    mo = build_mouse(cfg["mouse"])
    if mo:
        out += ["-- Mouse and focus"] + mo + [""]

    # appearance
    a = cfg["appearance"]
    bl = cfg.get("blur", {})
    if bl.get("managed"):
        out.append("-- Blur")
        out.append("pcall(hl.config, { decoration = { blur = { "
                   f"enabled = {'true' if bl.get('enabled', True) else 'false'}, size = {int(bl.get('size', 6))}, "
                   f"passes = {int(bl.get('passes', 3))} }} }} }})")
        out.append(f"pcall(hl.config, {{ decoration = {{ blur = {{ brightness = {_num(bl.get('brightness', 0.75))}, "
                   f"vibrancy = {_num(bl.get('vibrancy', 0))} }} }} }})")
        out.append("")
    if a["enabled"]:
        out.append("-- Borders and gaps")
        act = a["active"][:2] if a["gradient"] else a["active"][:1]
        inactive_col = a["inactive"]
        pal = palette_from_image(current_wallpaper(cfg)) if a.get("palette") == "wallpaper" and current_wallpaper(cfg) else None
        if pal:  # colours taken from the wallpaper instead of the ones picked by hand
            act = list(pal[:2]) if a["gradient"] else [pal[0]]
            inactive_col = pal[2]
        grad = f"{{ colors = {{ {', '.join(_rgba(c) for c in act)} }}, angle = {int(a['angle'])} }}"
        for opt in (f"general = {{ border_size = {int(a['border_size'])} }}",
                    f'general = {{ ["col.active_border"] = {grad} }}',
                    f'general = {{ ["col.inactive_border"] = {_rgba(inactive_col)} }}',
                    f"general = {{ col = {{ active_border = {grad} }} }}",
                    f'general = {{ col = {{ inactive_border = {_rgba(inactive_col)} }} }}',
                    f"general = {{ gaps_in = {int(a['gaps_in'])}, gaps_out = {int(a['gaps_out'])} }}",
                    f"decoration = {{ rounding = {int(a['rounding'])} }}"):
            out.append(f"pcall(hl.config, {{ {opt} }})")
        out.append("")

    # Hyprsidius's own window: floating, centred and above tiled windows, like Noctalia's settings window
    if cfg.get("float_self", True):
        out += ["-- Hyprsidius window floats",
                f"pcall(hl.window_rule, {{ name = \"hyprsidius-self\", match = {{ class = {lua_q('^' + re.escape(APP_ID) + '$')} }}, "
                'float = true, size = { "monitor_w*0.62", "monitor_h*0.78" }, center = true })', ""]

    # default size for floating windows on a workspace: before the app rules so those still win
    from wsbehave import build_float_sizes
    fs = build_float_sizes(cfg["ws_behaviour"])
    if fs:
        out += ["-- Default size for floating windows on a workspace"] + fs + [""]

    # window rules: reversed so the first rule in the app wins
    out.append("-- Window rules")
    for r in reversed(cfg["rules"]):
        if not r["enabled"] or not rule_in_profile(r, profile):
            continue
        name = lua_q(f"hyprsidius-{r['id']}")
        mode = r.get("mode") or ""
        if mode in MODES[1:]:  # how the window opens: floating, tiled, fullscreen or maximized
            out.append(f"pcall(hl.window_rule, {{ name = {lua_q('hyprsidius-' + r['id'] + '-mode')}, "
                       f"match = {_match(r)}, {mode} = true }})")
        if opens_with_rule(r) and mode in ("", "float") and (r["size"] or r["position"] != "none" or r["pin"]):
            ws = str(r["workspace"]).strip()
            floaty = bool(ws) or mode == "float"
            eff = ["float = true"] if floaty else []
            if r["size"]:
                eff.append(f"size = {_size_expr(r)}")
            if r["position"] == "center":
                eff.append("center = true")
            elif r["position"] == "saved":
                eff.append(f"move = {_move_expr(r)}")
            if r["pin"]:
                eff.append("pin = true")
            out.append(f"pcall(hl.window_rule, {{ name = {name}, match = "
                       f"{_match(r, None if floaty else True)}, {', '.join(eff)} }})")
        # dynamic extras, one rule each so an unsupported option can't break the others
        extras = []
        if float(r["opacity"]) < 1:
            extras.append(("op", f"opacity = {lua_q(_num(r['opacity']))}"))
        if r["no_anim"]:
            extras.append(("na", "no_anim = true"))
        if r["border"]:
            extras.append(("bs", f"border_size = {int(r['border_size'])}"))
            extras.append(("bc", f"border_color = {_rgba(r['border_color'])}"))
        rid = r["id"]
        for key, eff in extras:
            out.append(f"pcall(hl.window_rule, {{ name = {lua_q('hyprsidius-' + rid + '-' + key)}, "
                       f"match = {_match(r)}, {eff} }})")
    out.append("")

    # keyboard shortcuts
    binds = [(cfg["binds"]["save_active"], command("--save-active")),
             (cfg["binds"]["apply_active"], command("--apply-active")),
             (cfg["binds"]["scene_save"], command("--scene-save-current"))]
    for sname, s in cfg["scenes"].items():
        binds.append((s.get("bind", ""), command("--scene-restore", sname)))
    binds = [(k, c) for k, c in binds if k.strip()]
    if binds:
        out.append("-- Shortcuts")
        for key, cmd in binds:
            out.append(f"hs_try({lua_q('free ' + key.strip())}, hl.unbind, {lua_q(key.strip())})")
            out.append(f"hs_try({lua_q('shortcut ' + key.strip())}, hl.bind, {lua_q(key.strip())}, "
                       f"hl.dsp.exec_cmd({lua_q(cmd)}))")

    # workspace behaviour: float everything, layout, gaps
    from wsbehave import build as build_ws, build_homes
    # games outside Steam (Fortnite and other Epic/Heroic/Lutris games run through Proton) to the gaming
    # workspace, like Steam games. Before app homes so your own assignments still win.
    if "gaming" in (cfg["workspaces"].get("map") or {}) or (HYPR_DIR / "noirglass").exists():
        g = lua_q(r"(?i)^(fortnite.*|steam_app_.*|gamescope.*|.*-win64-shipping\.exe)$")
        out += ["", "-- The gaming workspace is never the start workspace and only shows while a game is on it",
                'pcall(hl.workspace_rule, { workspace = "name:gaming", persistent = false, default = false })',
                "", "-- Steam games (steam_app_*, their launchers) and Proton games go to the gaming workspace",
                f'pcall(hl.window_rule, {{ name = "hyprsidius-games", match = {{ class = {g} }}, '
                f'workspace = "name:gaming", content = "game" }})',
                f'pcall(hl.window_rule, {{ name = "hyprsidius-games-title", match = {{ title = "^Fortnite$" }}, '
                f'workspace = "name:gaming", content = "game" }})']
    from wsbehave import build_home_states
    try:
        states = build_home_states(cfg, cfg["rules"])
    except Exception:
        states = []
    wsb = build_ws(cfg["ws_behaviour"]) + build_homes(cfg["app_homes"]) + states
    if wsb:
        out += ["", "-- Workspace behaviour"] + wsb

    # Omarchy's shell on CachyOS Hyprland (before your own keybinds, so yours still win)
    from omarchyshell import lua_lines as omarchy_shell_lines
    osl = omarchy_shell_lines(cfg)
    if osl:
        out += [""] + osl
    # your keybind changes: loaded last and each key freed first, so they beat every default
    from keybinds import build as build_keybinds
    kb = build_keybinds(cfg["keybinds"])
    if kb:
        out += ["", "-- Keybinds"] + kb

    # apps that should start with Hyprland
    starts = [a["autostart"] for a in APPS if a.get("autostart")
              and cfg["programs"].get(a["id"], {}).get("autostart", True) and app_installed(a)]
    if starts:
        out += ["", "-- Apps"]
        for cmd in starts:
            out.append(f'pcall(hl.on, "hyprland.start", function() hl.exec_cmd({lua_q(cmd)}) end)')
    return "\n".join(out) + "\n"


def has_rules_include(old=False):
    want = 'require("hypr-floatsize-rules")' if old else REQUIRE_LINE
    try:
        return any(l.strip() == want for l in LUA_CONF.read_text().splitlines())
    except OSError:
        return False


def write_rules(cfg, profile=None):
    """Write the generated Lua. Returns True if the file's content changed."""
    RULES_FILE.parent.mkdir(parents=True, exist_ok=True)
    new = build_lua(cfg, profile)
    try:
        if RULES_FILE.read_text() == new:
            return False
    except OSError:
        pass
    RULES_FILE.write_text(new)
    return True


def set_rules_include(on):
    old = LUA_CONF.read_text()
    lines = _tidy([l for l in old.splitlines() if l.strip() not in INCLUDE_LINES])
    changed = False
    if on:
        changed = write_rules(load_config())
        lines += ["", "-- hyprsidius rules", REQUIRE_LINE]
    text = "\n".join(lines) + "\n"
    if text != old:
        LUA_CONF.write_text(text)
        changed = True
    if changed:  # every reload re-applies window rules to open windows and can shuffle them
        reload_hyprland()


def include_is_last():
    """True if nothing that loads a theme comes after our require line."""
    try:
        lines = [l.strip() for l in LUA_CONF.read_text().splitlines()]
    except OSError:
        return True
    if REQUIRE_LINE not in lines:
        return True
    i = len(lines) - 1 - lines[::-1].index(REQUIRE_LINE)
    return not any(("dofile(" in l or "require(" in l) and not l.startswith("--") for l in lines[i + 1:])


def _jsonc_block(text, start):
    """Index just past the {...} that opens at text[start] (skips strings and comments), or -1."""
    depth, i, n = 0, start, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif text.startswith("//", i):
            i = text.find("\n", i)
            if i < 0:
                return -1
        elif text.startswith("/*", i):
            i = text.find("*/", i)
            if i < 0:
                return -1
            i += 1
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def sync_gdk_scale(cfg=None, path=None):
    """Omarchy reads GDK_SCALE from ~/.config/hypr/monitors.lua. Write our value there (one line, nothing else
    touched) so it is the value everything starts with, not just what our own rules file says."""
    cfg = cfg or load_config()
    a = cfg.get("app_scale") or {}
    f = Path(path) if path else XDG_CONFIG / "hypr" / "monitors.lua"
    if not a.get("managed") or not f.exists():
        return False
    line = f'hl.env("GDK_SCALE", "{int(a.get("value", 1))}")  -- set by Hyprsidius'
    try:
        lines = f.read_text().splitlines()
        pat = re.compile(r'^\s*(--\s*)?hl\.env\(\s*["\']GDK_SCALE["\'][^)]*\)')
        hits = [i for i, l in enumerate(lines) if pat.match(l)]
        live = [i for i in hits if not lines[i].lstrip().startswith("--")]
        if live:
            if lines[live[0]] == line:
                return False
            lines[live[0]] = line
        elif hits:
            lines[hits[0]] = line
        else:
            lines += ["", line]
        f.write_text("\n".join(lines) + "\n")
        return True
    except OSError:
        return False


def sync_steam_scale(cfg=None):
    """Steam starts with whatever scale your login session had (Omarchy: GDK_SCALE=2). A launcher entry of our own
    sets the scale for Steam itself, so it is right however Steam is started from the menu."""
    cfg = cfg or load_config()
    a = cfg.get("app_scale") or {}
    mine = Path.home() / ".local/share/applications/steam.desktop"
    marker = "# hyprsidius-app-scale"
    try:
        if not a.get("managed"):
            if mine.exists() and marker in mine.read_text():
                mine.unlink()
            return
        src = next((p for p in (Path("/usr/share/applications/steam.desktop"),
                                Path("/usr/local/share/applications/steam.desktop")) if p.exists()), None)
        if not src:
            return
        v = int(a.get("value", 1))
        env = f"env GDK_SCALE={v} STEAM_FORCE_DESKTOPUI_SCALING={v}.0"
        out = []
        for line in src.read_text().splitlines():
            if line.startswith("Exec="):
                line = "Exec=" + env + " " + line[5:]
            out.append(line)
        mine.parent.mkdir(parents=True, exist_ok=True)
        mine.write_text("\n".join(out) + f"\n{marker}\n")
    except OSError:
        pass


def sync_waybar_workspaces(cfg=None, reload=True):
    """Waybar (Omarchy's bar) lists persistent workspaces on every monitor unless told which monitor each one
    belongs to. Write your workspace placement into its hyprland/workspaces module. True if it changed."""
    cfg = cfg or load_config()
    ws = cfg.get("workspaces", {})
    if not ws.get("managed") or not ws.get("map"):
        return False
    path = next((p for p in (XDG_CONFIG / "waybar" / "config.jsonc", XDG_CONFIG / "waybar" / "config") if p.exists()), None)
    if not path:
        return False
    try:
        text = path.read_text()
    except OSError:
        return False
    m = re.search(r'"hyprland/workspaces"\s*:\s*\{', text)
    if not m:
        return False
    end = _jsonc_block(text, m.end() - 1)
    if end < 0:
        return False
    block = text[m.start():end]
    nums = sorted((w for w in ws["map"] if str(w).isdigit()), key=int)
    items = ", ".join(f'"{w}": ["{ws["map"][w]}"]' for w in nums)
    new_pw = f'"persistent-workspaces": {{ {items} }}'
    pm = re.search(r'"persistent-workspaces"\s*:\s*\{', block)
    if pm:
        pe = _jsonc_block(block, pm.end() - 1)
        if pe < 0:
            return False
        nb = block[:pm.start()] + new_pw + block[pe:]
    else:
        nb = block[:m.end() - m.start()] + f"\n    {new_pw}," + block[m.end() - m.start():]
    nb = re.sub(r'("all-outputs"\s*:\s*)true', r"\1false", nb)
    if nb == block:
        return False
    backup = path.with_name(path.name + ".pre-hyprsidius")
    try:
        if not backup.exists():
            shutil.copy2(path, backup)
        path.write_text(text[:m.start()] + nb + text[end:])
    except OSError:
        return False
    if reload:
        subprocess.run(["pkill", "-SIGUSR2", "-x", "waybar"], capture_output=True)
    return True


def guard_include():
    """Keep our rules file loaded last. Setups that rewrite hyprland.lua (Omarchy updates and refreshes) can drop
    the require line or add files after it; put it back. Returns True if it fixed something."""
    try:
        if not LUA_CONF.exists() or not RULES_FILE.exists() or load_config().get("integration_off"):
            return False
        sync_waybar_workspaces()  # an Omarchy update can reset the bar's workspace list
        if has_rules_include() and include_is_last():
            return False
        set_rules_include(True)
        return True
    except Exception:
        return False


def compositor_rounding():
    """Window corner radius Hyprland uses now (Omarchy's look: 0 by default), or None."""
    try:
        out = subprocess.run(["hyprctl", "getoption", "decoration:rounding", "-j"], capture_output=True,
                             text=True, timeout=3).stdout
        return max(0, int(json.loads(out).get("int", 0)))
    except Exception:
        return None


def sync_rules(cfg, ensure_include=False):
    """Regenerate the Lua file and reload. Returns True if the include line was just added."""
    if not LUA_CONF.exists():
        return False
    added = False
    if not has_rules_include():
        if not ensure_include:
            return False
        set_rules_include(True)
        added = True
    elif not include_is_last():
        set_rules_include(True)  # a theme was added after us: move our line back to the end
    if write_rules(cfg) or added:
        reload_hyprland()
    sync_waybar_workspaces(cfg)
    sync_steam_scale(cfg)
    sync_gdk_scale(cfg)
    return added


def _tidy(lines):
    """Drop trailing blanks and runs of blank lines left behind by removed lines."""
    out = []
    for l in lines:
        if not l.strip() and len(out) >= 2 and not out[-1].strip() and not out[-2].strip():
            continue
        out.append(l)
    while out and not out[-1].strip():
        out.pop()
    return out


# ---------------------------------------------------------------- autostart and processes
def conf_file():
    return LUA_CONF if LUA_CONF.exists() else HYPR_CONF


def _is_autostart(line):
    l = line.strip()
    return not l.startswith(("#", "--")) and bool(AUTOSTART_RE.search(l))


def has_autostart():
    try:
        return any(_is_autostart(l) for l in conf_file().read_text().splitlines())
    except OSError:
        return False


def set_autostart(on):
    f = conf_file()
    lines = _tidy([l for l in f.read_text().splitlines()
                   if not _is_autostart(l) and l.strip() not in MARKERS])
    if on:
        cmd = command("--daemon")
        if f.suffix == ".lua":
            lines += ["", "-- hyprsidius",
                      f"hl.on(\"hyprland.start\", function() hl.exec_cmd({lua_q(cmd)}) end)"]
        else:
            lines += ["", "# hyprsidius", f"exec-once = {cmd}"]
    f.write_text("\n".join(lines) + "\n")


def pid_alive(pid_file=PID_FILE, marker=b"--daemon"):
    try:
        pid = int(pid_file.read_text())
        os.kill(pid, 0)
        if marker in Path(f"/proc/{pid}/cmdline").read_bytes():
            return pid
    except (OSError, ValueError):
        pass
    return None


def spawn(*args):
    base = [str(BIN)] if BIN.exists() else [sys.executable, str(MAIN)]
    subprocess.Popen([*base, *args], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def start_daemon():
    spawn("--daemon")


def stop_daemon():
    pid = pid_alive()
    if pid:
        os.kill(pid, signal.SIGTERM)


def tray_alive():
    return pid_alive(TRAY_PID_FILE, b"--tray")


def start_tray():
    if not tray_alive():
        spawn("--tray")


def stop_tray():
    pid = tray_alive()
    if pid:
        os.kill(pid, signal.SIGTERM)


TRAY_PACKAGES = ["libayatana-appindicator", "gtk3", "python-gobject"]


def tray_install_job():
    """Install what the tray needs (official repos first), then turn the tray on."""
    body = ("(\n" + install_script(TRAY_PACKAGES) + "\n) && echo && echo ':: Done' || echo '!! Something failed, see above'; "
            f"{command('--tray-on')}; echo; read -r -p 'Press Enter to close. ' _")
    return run_in_terminal(body)


def tray_available():
    """True if the bar shows tray icons. Hyprsidius draws its tray itself, so nothing needs installing."""
    try:
        from tray import watcher_present
        return watcher_present()
    except Exception:
        return False


# ---------------------------------------------------------------- themes
THEMES_DIR = APP_DIR / "themes"
THEMES = [{
    "id": "noirglass", "name": "Noir Glass", "dir": THEMES_DIR / "noirglass-hyprland",
    "summary": "Black frosted glass: translucent kitty, Luciole, GTK and Kvantum apps, Noctalia bar, "
               "dock, lock and login screens, thin white borders and 12 px corners.",
    "preview": "base/wallpaper/noirglass-ridge.png",
    "marker": "-- >>> Noir Glass (install.sh) >>>", "module": HYPR_DIR / "noirglass" / "init.lua",
    "border": {"border_size": 1, "active": ["rgba(ffffff40)", "rgba(ffffff40)"], "gradient": False,
               "angle": 45, "inactive": "rgba(ffffff14)", "rounding": 12, "gaps_in": 4, "gaps_out": 8},
}]


def is_omarchy():
    """Omarchy sets up its own Hyprland, bar and themes; Noir Glass is built for the CachyOS + Noctalia setup."""
    from osdetect import _is_omarchy
    return _is_omarchy()


def theme_blocked(t):
    """Why this theme can't be installed here, or ''."""
    if t["id"] == "noirglass" and is_omarchy():
        return "Omarchy detected. Noir Glass replaces the bar, terminal and GTK theme, which clashes with Omarchy's own themes."
    return ""


def theme_installed(t):
    try:
        return t["module"].exists() and t["marker"] in LUA_CONF.read_text()
    except OSError:
        return False


def installed_theme():
    return next((t for t in THEMES if theme_installed(t)), None)


TERMINALS = [("kitty", ["kitty", "--title", "Hyprsidius", "-e"]), ("foot", ["foot", "-T", "Hyprsidius"]),
             ("alacritty", ["alacritty", "-e"]), ("wezterm", ["wezterm", "start", "--"]),
             ("konsole", ["konsole", "-e"]), ("ghostty", ["ghostty", "-e"]),
             ("xdg-terminal-exec", ["xdg-terminal-exec"])]


def run_in_terminal(script):
    """Run a bash script in a terminal window so sudo prompts and progress are visible."""
    for name, pre in TERMINALS:
        if shutil.which(name):
            subprocess.Popen([*pre, "bash", "-c", script], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return name
    return None


_LAST_RUN = {}


def run_tray_command(c):
    """Run one of the user's tray menu commands; in a terminal when it needs one (sudo, output to read)."""
    cmd = (c.get("command") or "").strip()
    if not cmd:
        return None
    now = time.monotonic()  # never start the same command twice within a few seconds
    if now - _LAST_RUN.get(cmd, -99) < 4:
        return None
    _LAST_RUN[cmd] = now
    if c.get("terminal", True):
        return run_in_terminal(f"{cmd}; echo; read -r -p 'Done. Press Enter to close. ' _")
    subprocess.Popen(["bash", "-c", cmd], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "bash"


def theme_job(t, action, opts=()):
    """Install, update monitors for, or remove a theme, then put Hyprsidius back in charge of overrides."""
    if action in ("install", "config") and theme_blocked(t):
        return None
    script = {"install": "install.sh", "config": "install.sh", "uninstall": "uninstall.sh"}[action]
    args = list(opts) + (["--config"] if action == "config" else [])
    body = (f"cd {shlex.quote(str(t['dir']))} && bash {script} {' '.join(shlex.quote(a) for a in args)}; "
            f"{command('--post-theme')}; echo; read -r -p 'Done. Press Enter to close. ' _")
    return run_in_terminal(body)


# ---------------------------------------------------------------- apps
APPS = [{
    "id": "cachy-update", "name": "Cachy Update", "pkg": "cachy-update",
    "icon": "system-software-update",
    "summary": "CachyOS's update notifier: a tray icon that shows when repo and AUR updates are ready "
               "and installs them with a click, with pre and post update checks.",
    "extra_pkgs": ["xdg-terminal-exec"],  # its tray opens updates in a terminal through this
    "post": ["cachy-update --check --enable", "cachy-update --tray --enable", "TERMINAL_LIST"],
    "run": "cachy-update --tray",
    "autostart": "sleep 3 && cachy-update --tray",
    "autostart_label": "Start its tray icon with Hyprland",
}]


SIMPLE_APPS = [
    {"id": "helium", "name": "Helium", "pkg": "helium-browser-bin", "summary": "Private, fast Chromium-based browser",
     "alts": ["helium-browser-beta-bin", "helium-bin", "helium-browser"], "bins": ["helium", "helium-browser"],
     "flatpaks": ["net.imput.helium"], "icons": ["helium", "helium-browser", "web-browser"]},
    {"id": "discord", "name": "Discord", "pkg": "discord", "summary": "Voice, video and text chat",
     "alts": ["discord-canary", "discord-ptb"], "bins": ["discord"], "flatpaks": ["com.discordapp.Discord"],
     "icons": ["discord", "com.discordapp.Discord"]},
    {"id": "spotify-launcher", "name": "Spotify", "pkg": "spotify-launcher",
     "summary": "Official Spotify client, kept up to date by spotify-launcher",
     "alts": ["spotify"], "bins": ["spotify-launcher", "spotify"], "flatpaks": ["com.spotify.Client"],
     "icons": ["spotify-launcher", "spotify", "com.spotify.Client"]},
    {"id": "starship", "name": "Starship", "pkg": "starship", "summary": "Fast, customisable shell prompt",
     "alts": [], "bins": ["starship"], "icons": ["utilities-terminal"]},
    {"id": "kitty", "name": "kitty", "pkg": "kitty", "summary": "GPU-accelerated terminal",
     "alts": ["kitty-git"], "bins": ["kitty"], "icons": ["kitty", "utilities-terminal"]},
    {"id": "gthumb", "name": "gThumb", "pkg": "gthumb",
     "summary": "Image viewer and editor: crop to any ratio (1:1, 4:3, 16:9, custom), rotate, resize, colours. "
                "Noir Glass styles it automatically",
     "alts": [], "bins": ["gthumb"], "flatpaks": ["org.gnome.gThumb"],
     "icons": ["org.gnome.gthumb", "org.gnome.gThumb", "gthumb"]},
]
for _a in SIMPLE_APPS:
    _a["simple"] = True
APPS += SIMPLE_APPS


MANGOHUD_DIR = XDG_CONFIG / "MangoHud"
MANGOHUD_CONF = MANGOHUD_DIR / "MangoHud.conf"
_MANGOHUD_HEAD = """fps_limit_method=late
fps_limit=180
fps
frametime
cpu_stats
cpu_temp
gpu_stats
gpu_temp
"""
_MANGOHUD_TAIL = """
position=top-center
legacy_layout=true
round_corners=6
background_alpha=0.4
font_size=14
"""


def discrete_gpu_address(root="/sys/class/drm"):
    """PCI address (like 0000:03:00.0) of the discrete GPU, or None. NVIDIA wins; otherwise the card with the
    most video memory, and a lone card only counts when it has 3 GiB or more (integrated ones don't)."""
    cards = []
    try:
        for d in sorted(Path(root).glob("card[0-9]*")):
            dev = d / "device"
            try:
                if not (dev / "class").read_text().startswith("0x03"):
                    continue
                vendor = (dev / "vendor").read_text().strip()
            except OSError:
                continue
            try:
                vram = int((dev / "mem_info_vram_total").read_text())
            except (OSError, ValueError):
                vram = 0
            cards.append((vendor == "0x10de", vram, dev.resolve().name))
    except OSError:
        return None
    if not cards:
        return None
    cards.sort(reverse=True)
    nvidia, vram, addr = cards[0]
    if len(cards) == 1 and not nvidia and vram < 3 * 1024 ** 3:
        return None
    return addr


def mangohud_conf_text():
    """The overlay layout, plus pci_dev pointing at this machine's discrete GPU when there is one."""
    addr = discrete_gpu_address()
    return _MANGOHUD_HEAD + (f"pci_dev={addr}\n" if addr else "") + _MANGOHUD_TAIL


def write_mangohud_conf():
    """Create ~/.config/MangoHud/ and MangoHud.conf. An existing file is copied aside first.
    Returns (ok, message)."""
    try:
        MANGOHUD_DIR.mkdir(parents=True, exist_ok=True)
        note = ""
        if MANGOHUD_CONF.exists():
            text = mangohud_conf_text()
            if MANGOHUD_CONF.read_text() == text:
                return True, "MangoHud config is already in place"
            bak = MANGOHUD_CONF.with_name(f"MangoHud.conf.hyprsidius-{time.strftime('%Y%m%d-%H%M%S')}.bak")
            shutil.copy2(MANGOHUD_CONF, bak)
            note = f" (old one saved as {bak.name})"
        MANGOHUD_CONF.write_text(text)
        return True, "MangoHud config created" + note
    except OSError as e:
        return False, f"Couldn't write the MangoHud config: {e}"


def gpu_vendor():
    """'nvidia', 'amd', 'intel' or None, from lspci."""
    try:
        out = subprocess.run(["lspci"], capture_output=True, text=True, timeout=5).stdout.lower()
    except Exception:
        return None
    gpus = [l for l in out.splitlines() if "vga" in l or "3d controller" in l or "display controller" in l]
    for key, words in (("nvidia", ("nvidia",)), ("amd", ("amd", "ati ", "radeon")), ("intel", ("intel",))):
        if any(w in l for l in gpus for w in words):
            return key
    return None


def multilib_enabled():
    try:
        return any(l.strip() == "[multilib]" for l in Path("/etc/pacman.conf").read_text().splitlines())
    except OSError:
        return False


def _gaming_apps():
    apps = [
        {"id": "g-steam", "name": "Steam", "pkg": "steam", "summary": "Game store and launcher (needs multilib)",
         "bins": ["steam"], "flatpaks": ["com.valvesoftware.Steam"], "icons": ["steam"]},
        {"id": "g-vulkan32", "name": "32-bit Vulkan loader", "pkg": "lib32-vulkan-icd-loader",
         "extra_pkgs": ["vulkan-icd-loader"], "summary": "Vulkan for 32-bit games. Steam and Proton need it",
         "icons": ["applications-games"]},
        {"id": "g-gamemode", "name": "GameMode", "pkg": "gamemode", "extra_pkgs": ["lib32-gamemode"],
         "summary": "Switches the CPU to performance mode while a game runs. "
                    "Launch option: gamemoderun %command%", "bins": ["gamemoderun"], "icons": ["applications-games"]},
        {"id": "g-mangohud", "name": "MangoHud", "pkg": "mangohud", "extra_pkgs": ["lib32-mangohud"],
         "summary": "FPS and temperature overlay. Launch option: mangohud %command%", "bins": ["mangohud"],
         "icons": ["applications-games"]},
        {"id": "g-goverlay", "name": "GOverlay", "pkg": "goverlay", "summary": "Settings app for MangoHud",
         "bins": ["goverlay"], "icons": ["goverlay", "applications-games"]},
        {"id": "g-gamescope", "name": "Gamescope", "pkg": "gamescope",
         "summary": "Game compositor: fixes resolution, scaling and frame limits per game",
         "bins": ["gamescope"], "icons": ["applications-games"]},
        {"id": "g-lutris", "name": "Lutris", "pkg": "lutris", "summary": "Games from other stores, emulators and Wine",
         "bins": ["lutris"], "flatpaks": ["net.lutris.Lutris"], "icons": ["lutris", "applications-games"]},
        {"id": "g-heroic", "name": "Heroic", "pkg": "heroic-games-launcher-bin",
         "alts": ["heroic-games-launcher"], "summary": "Epic, GOG and Amazon games launcher",
         "bins": ["heroic"], "flatpaks": ["com.heroicgameslauncher.hgl"], "icons": ["heroic", "applications-games"]},
        {"id": "g-protonup", "name": "ProtonUp-Qt", "pkg": "protonup-qt-bin", "alts": ["protonup-qt"],
         "summary": "Install and update GE-Proton and other Proton builds", "bins": ["protonup-qt"],
         "flatpaks": ["net.davidotek.pupgui2"], "icons": ["net.davidotek.pupgui2", "applications-games"]},
    ]
    gpu = gpu_vendor()
    drv = {"nvidia": ("nvidia-utils", ["lib32-nvidia-utils"], "NVIDIA Vulkan and OpenGL libraries"),
           "amd": ("vulkan-radeon", ["lib32-vulkan-radeon", "lib32-mesa"], "AMD Vulkan driver (RADV)"),
           "intel": ("vulkan-intel", ["lib32-vulkan-intel", "lib32-mesa"], "Intel Vulkan driver")}.get(gpu)
    if drv:
        apps.insert(1, {"id": "g-gpu", "name": f"{gpu.upper() if gpu != 'nvidia' else 'NVIDIA'} graphics libraries "
                                              "(64 and 32-bit)", "pkg": drv[0], "extra_pkgs": drv[1],
                        "summary": drv[2] + ". Needed for games to use your GPU", "icons": ["video-display"]})
    for a in apps:
        a["simple"] = True
        a["gaming"] = True
    return apps


GAMING_APPS = _gaming_apps()

_PKG_CACHE = {"t": 0, "pkgs": {}, "flatpaks": set()}


def _installed_index(max_age=3):
    """All installed pacman packages and Flatpak apps, read once and reused briefly."""
    if time.monotonic() - _PKG_CACHE["t"] > max_age:
        pkgs, flats = {}, set()
        try:
            out = subprocess.run(["pacman", "-Q"], capture_output=True, text=True, timeout=10).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    pkgs[parts[0]] = parts[1]
        except Exception:
            pass
        if shutil.which("flatpak"):
            try:
                out = subprocess.run(["flatpak", "list", "--app", "--columns=application"],
                                     capture_output=True, text=True, timeout=10).stdout
                flats = set(out.split())
            except Exception:
                pass
        _PKG_CACHE.update(t=time.monotonic(), pkgs=pkgs, flatpaks=flats)
    return _PKG_CACHE["pkgs"], _PKG_CACHE["flatpaks"]


def app_status(a):
    """How an app is installed: {'via': 'pacman'|'flatpak'|'other', 'name', 'version'} or None.
    Checks the package, known alternative packages, Flatpak and the command itself."""
    pkgs, flats = _installed_index()
    for p in [a["pkg"], *a.get("alts", [])]:
        if p in pkgs:
            return {"via": "pacman", "name": p, "version": pkgs[p]}
    for f in a.get("flatpaks", []):
        if f in flats:
            return {"via": "flatpak", "name": f, "version": None}
    for b in a.get("bins", []):
        path = shutil.which(b)
        if path:
            return {"via": "other", "name": path, "version": None}
    return None


def app_installed(a):
    return app_status(a) is not None


def app_version(a):
    st = app_status(a)
    return st and st["version"]


def app_source(a):
    """'repo' if pacman can install it, 'aur' otherwise."""
    try:
        r = subprocess.run(["pacman", "-Si", a["pkg"]], capture_output=True, timeout=10)
        return "repo" if r.returncode == 0 else "aur"
    except Exception:
        return "aur"


def install_script(pkgs):
    """Bash that installs packages in one go: everything the official repos have in a single pacman
    run, then anything left from the AUR in a single helper run. sudo asks for the password once."""
    q = " ".join(shlex.quote(p) for p in pkgs)
    return f"""sudo -v || exit 1
REPO=(); AUR=()
for p in {q}; do
  if pacman -Q "$p" >/dev/null 2>&1; then echo ":: $p is already installed"
  elif pacman -Si "$p" >/dev/null 2>&1; then REPO+=("$p")
  else AUR+=("$p"); fi
done
if [ ${{#REPO[@]}} -gt 0 ]; then
  echo ":: From the official repos (pacman): ${{REPO[*]}}"
  sudo pacman -S --needed --noconfirm "${{REPO[@]}}" || exit 1
fi
if [ ${{#AUR[@]}} -gt 0 ]; then
  H="$(command -v paru || command -v yay)"
  if [ -z "$H" ]; then
    echo ":: Installing the paru AUR helper from the repos first"
    sudo pacman -S --needed --noconfirm paru && H=paru
  fi
  [ -n "$H" ] || {{ echo "!! Not in the repos and no AUR helper available: ${{AUR[*]}}"; exit 1; }}
  echo ":: From the AUR ($H): ${{AUR[*]}}"
  "$H" -S --needed --noconfirm "${{AUR[@]}}" || exit 1
fi"""


def app_job(a, action):
    return apps_job([a], action)


def apps_job(apps, action):
    """Install or remove several apps in one terminal window, with one password prompt."""
    _PKG_CACHE["t"] = 0  # re-check after the window closes
    if action == "install":
        pkgs = []
        for a in apps:
            pkgs += [a["pkg"], *a.get("extra_pkgs", [])]
        steps = [install_script(pkgs)]
        for a in apps:
            steps += [(command("--ensure-terminal-list") if c == "TERMINAL_LIST" else c) + " || true"
                      for c in a.get("post", [])]
            if a.get("run"):
                steps.append(f"(setsid -f {a['run']} >/dev/null 2>&1 || true)")
    else:
        names = []
        for a in apps:
            st = app_status(a)
            names.append(st["name"] if st and st["via"] == "pacman" else a["pkg"])
        steps = [f"sudo pacman -Rns --noconfirm {' '.join(shlex.quote(n) for n in names)}"]
    body = ("(\n" + "\n".join(steps) + "\n) && echo && echo ':: Done' || echo '!! Something failed, see above'; "
            f"{command('--post-app')}; echo; read -r -p 'Press Enter to close. ' _")
    return run_in_terminal(body)


def set_x11_primary(name=None):
    """Mark the primary monitor for X11 apps and games (XWayland reads it through xrandr)."""
    if name is None:
        name = load_config().get("primary_monitor")
    if not name or not shutil.which("xrandr"):
        return False
    try:
        return subprocess.run(["xrandr", "--output", name, "--primary"], capture_output=True,
                              timeout=5).returncode == 0
    except Exception:
        return False


# ---------------------------------------------------------------- workspaces
DEFAULT_WORKSPACES = ["1", "2", "3", "4", "5", "gaming"]


def ws_sort_key(w):
    return (not str(w).isdigit(), int(w) if str(w).isdigit() else 0, str(w))


def ws_selector(w):
    return str(w) if str(w).isdigit() else f"name:{w}"


def noirglass_workspaces(primary, names):
    """The Noir Glass layout: main monitor gets 1 and gaming, the next monitor gets 2 to 5."""
    others = [n for n in names if n != primary]
    second = others[0] if others else primary
    return {"1": primary, "gaming": primary, **{str(i): second for i in range(2, 6)}}


def place_workspaces(cfg=None, login=False):
    """Move existing workspaces onto their monitors now (rules only cover new workspaces)."""
    cfg = cfg or load_config()
    ws = cfg["workspaces"]
    if not ws["managed"] or not ws["map"]:
        return
    connected = set(current_monitor_names())
    act = hypr_json("activeworkspace") or {}
    pairs = []
    existing = {str(w.get("name")) for w in (hypr_json("workspaces") or [])}
    for w, mon in sorted(ws["map"].items(), key=lambda kv: ws_sort_key(kv[0])):
        if not str(w).isdigit() and ws_selector(w).removeprefix("name:") not in existing:
            continue  # named workspaces (gaming) are only moved if they exist; never created here
        if mon in connected:
            sel = ws_selector(w)
            pairs.append((f"moveworkspacetomonitor {sel} {mon}",
                          f"hl.dsp.workspace.move({{ workspace = {lua_q(sel)}, monitor = {lua_q(mon)} }})"))
    back = "1" if login else (act.get("name") or str(act.get("id", "1")))
    sel = ws_selector(back)
    pairs.append((f"workspace {sel}", f"hl.dsp.focus({{ workspace = {lua_q(sel)} }})"))
    dispatch_many(pairs)


def tidy_workspaces(cfg=None, back=None):
    """Windows that landed on a workspace you didn't assign (Hyprland makes one per monitor at startup, e.g. 11)
    go to that monitor's own workspace, and the monitor shows it again. Returns how many windows moved."""
    cfg = cfg or load_config()
    ws = cfg["workspaces"]
    if not ws["managed"] or not ws["map"]:
        return 0
    known = {str(w) for w in ws["map"]}
    homes = {}
    for w in sorted(ws["map"], key=ws_sort_key):
        homes.setdefault(ws["map"][w], str(w))
    pairs, moved = [], 0
    stray_ids = {}
    for w in hypr_json("workspaces") or []:
        name, mon = str(w.get("name")), w.get("monitor")
        if name in known or name.startswith("special") or w.get("id", 0) <= 0 or mon not in homes:
            continue
        stray_ids[w["id"]] = mon
    if not stray_ids:  # the usual case: nothing to move, so skip the window list (this runs every second)
        return 0
    for c in hypr_json("clients") or []:
        mon = stray_ids.get((c.get("workspace") or {}).get("id"))
        if mon and c.get("mapped", True):
            t = f"address:{c['address']}"
            sel = ws_selector(homes[mon])
            pairs.append((f"movetoworkspacesilent {sel},{t}",
                          f'hl.dsp.window.move({{ workspace = {lua_q(sel)}, window = "{t}", follow = false }})'))
            moved += 1
    for m in hypr_json("monitors") or []:
        if (m.get("activeWorkspace") or {}).get("id") in stray_ids and m.get("name") in homes:
            # go back to where you were if that workspace belongs to this monitor, else this monitor's own
            sel = ws_selector(back if back and ws["map"].get(back) == m["name"] else homes[m["name"]])
            pairs.append((f"focusworkspaceoncurrentmonitor {sel}", f"hl.dsp.focus({{ workspace = {lua_q(sel)} }})"))
    if pairs:
        dispatch_many(pairs)
    return moved


# ---------------------------------------------------------------- updates from GitHub
REPO = "asidius/hyprsidius"
UPDATE_CMD = f"curl -fsSL https://raw.githubusercontent.com/{REPO}/main/get.sh | bash"


def _vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _gh(url, accept, timeout):
    import urllib.request
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "hyprsidius",
                                               "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode().strip()


def latest_commit(timeout=6):
    """Newest commit on main, straight from GitHub's API (not the 5-minute file cache)."""
    try:
        return _gh(f"https://api.github.com/repos/{REPO}/commits/main", "application/vnd.github.sha", timeout) or None
    except Exception:
        return None


def latest_version(timeout=6):
    """Newest version on GitHub, or None if it can't be reached. Uses the API first, because
    raw.githubusercontent.com serves files from a cache for up to 5 minutes after a release."""
    try:
        return _gh(f"https://api.github.com/repos/{REPO}/contents/VERSION?ref=main",
                   "application/vnd.github.raw", timeout) or None
    except Exception:
        pass
    try:  # API limit reached or blocked: the cached file, asked for with a unique address
        return _gh(f"https://raw.githubusercontent.com/{REPO}/main/VERSION?t={int(time.time())}",
                   "text/plain", timeout) or None
    except Exception:
        return None


def update_available():
    v = latest_version()
    return v if v and _vtuple(v) > _vtuple(VERSION) else None


def update_in_place(timeout=60):
    """Download the latest version and install it without a terminal. Returns (ok, message).
    ok is None when packages are missing and a terminal is needed for the sudo password."""
    import tarfile
    import tempfile
    import urllib.request
    try:
        with tempfile.TemporaryDirectory(prefix="hyprsidius-update-") as tmp:
            sha = latest_commit()  # the exact newest commit, so a fresh release is never missed
            ref = sha or "refs/heads/main"
            url = f"https://github.com/{REPO}/archive/{ref}.tar.gz"
            with urllib.request.urlopen(url, timeout=timeout) as r, tarfile.open(fileobj=r, mode="r|gz") as tf:
                tf.extractall(tmp, filter="data")
            src = next(Path(tmp).glob("hyprsidius-*"))
            res = subprocess.run(["bash", "./install.sh"], cwd=src, stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True, timeout=180,
                                 env={**os.environ, "HYPRSIDIUS_IN_APP": "1"})
            log = (res.stdout or "") + (res.stderr or "")
            (CONFIG_DIR / "last-update.log").write_text(log)
            if res.returncode == 3 and "NEEDS_PACKAGES" in log:
                return None, "New packages are needed"
            if res.returncode != 0:
                return False, (log.strip().splitlines() or ["install failed"])[-1]
            return True, "Updated"
    except Exception as e:  # network, disk, timeout
        return False, str(e)


def relaunch():
    """Start a fresh copy of the app once this one has closed."""
    subprocess.Popen(["bash", "-c", f"sleep 1; exec {shlex.quote(str(Path.home() / '.local/bin/hyprsidius'))}"],
                     start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def run_update():
    """Download and install the latest version in a terminal window (settings are kept)."""
    return run_in_terminal(f"{UPDATE_CMD}; echo; read -r -p 'Done. Reopen Hyprsidius to use the new version. "
                           f"Press Enter to close. ' _")


# ---------------------------------------------------------------- idle (lock and screen off, via Noctalia)
NOCTALIA_DIR = XDG_CONFIG / "noctalia"
IDLE_FILE = NOCTALIA_DIR / "zzz-hyprsidius.toml"   # merged after config.toml and the theme's zz-noirglass.toml
NOCTALIA_STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "noctalia" / "settings.toml"


def _toml(path):
    try:
        import tomllib
        with open(path, "rb") as f:
            return tomllib.load(f)
    except Exception:
        return {}


def idle_defaults(cfg):
    """Current lock/screen-off times: Hyprsidius's own, else what Noctalia's files say, else sensible ones."""
    if cfg.get("idle", {}).get("managed"):
        return cfg["idle"]
    merged = {}
    for f in sorted(NOCTALIA_DIR.glob("*.toml")):
        if f != IDLE_FILE:
            idle = _toml(f).get("idle", {})
            merged.update({k: {**merged.get(k, {}), **v} for k, v in idle.get("behavior", {}).items()})
            if "pre_action_fade_seconds" in idle:
                merged["_fade"] = idle["pre_action_fade_seconds"]

    def get(name, action, minutes, on):
        b = merged.get(name) or next((v for v in merged.values() if isinstance(v, dict) and v.get("action") == action), {})
        t = b.get("timeout") or minutes * 60
        return {"enabled": bool(b.get("enabled", on)) and bool(b), "minutes": max(1, round(t / 60))}
    return {"managed": False, "fade": float(merged.get("_fade", 2.0)),
            "lock": get("lock", "lock", 10, True), "screen_off": get("screen-off", "screen_off", 15, True),
            "suspend": get("suspend", "lock_and_suspend", 60, False)}


def write_idle(cfg):
    i = cfg.get("idle", {})
    if not i.get("managed"):
        return False
    def block(name, action, b):
        return (f"[idle.behavior.{name}]\ntimeout = {int(b['minutes']) * 60}\naction = \"{action}\"\n"
                f"enabled = {'true' if b['enabled'] else 'false'}\n")
    text = ("# Written by Hyprsidius (Power page). Changes made here are replaced the next time you save there.\n"
            "[idle]\n"
            f"pre_action_fade_seconds = {float(i.get('fade', 2.0)):.1f}\n"
            'behavior_order = ["lock", "screen-off", "suspend"]\n\n'
            + block("lock", "lock", i["lock"]) + "\n" + block("screen-off", "screen_off", i["screen_off"]) + "\n"
            + block("suspend", "lock_and_suspend", i["suspend"]))
    try:
        NOCTALIA_DIR.mkdir(parents=True, exist_ok=True)
        IDLE_FILE.write_text(text)
        return True
    except OSError:
        return False


def noctalia_state_overrides():
    return bool(_toml(NOCTALIA_STATE).get("idle"))


def clear_noctalia_state_idle():
    """Remove [idle...] tables from Noctalia's Settings-window file (a copy is kept first)."""
    try:
        text = NOCTALIA_STATE.read_text()
        shutil.copy2(NOCTALIA_STATE, NOCTALIA_STATE.with_name("settings.toml.pre-hyprsidius"))
        out, skip = [], False
        for line in text.splitlines():
            st = line.strip()
            if st.startswith("["):
                skip = st == "[idle]" or st.startswith("[idle.")
            if not skip:
                out.append(line)
        NOCTALIA_STATE.write_text("\n".join(out).rstrip("\n") + "\n")
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- tray icon styles
TRAY_STYLES = [
    ("outline-light", "App icon, line style, light (for dark bars)"),
    ("outline-dark", "App icon, line style, dark (for light bars)"),
    ("mono-light", "App icon, line style, all white"),
    ("mono-dark", "App icon, line style, all black"),
    ("colour", "App icon, full colour"),
    ("h-light", "Bold H, light"),
    ("h-dark", "Bold H, dark"),
]
_OLD_TRAY = {"light": "outline-light", "dark": "outline-dark"}  # older settings


def tray_style(value):
    value = _OLD_TRAY.get(value, value)
    return value if value in dict(TRAY_STYLES) else "outline-light"


def tray_icon(value):
    st = tray_style(value)
    return "hyprsidius" if st == "colour" else f"hyprsidius-tray-{st}"


# ---------------------------------------------------------------- Noctalia config fixes
def fix_noctalia_legacy():
    """Rewrite settings Noctalia has renamed, in its config files (a copy of each changed file is kept).
    [widget.workspaces] display = "none"|"id"|"name"  ->  show_labels + label_source."""
    changed = []
    for f in sorted(NOCTALIA_DIR.glob("*.toml")):
        try:
            lines = f.read_text().splitlines()
        except OSError:
            continue
        out, section, hit = [], "", False
        for line in lines:
            st = line.strip()
            if st.startswith("[") and st.endswith("]"):
                section = st.strip("[]").strip()
            m = re.match(r'^(\s*)display\s*=\s*"(none|id|name)"\s*(#.*)?$', line)
            if section == "widget.workspaces" and m:
                ind, val = m[1], m[2]
                if val == "none":
                    out.append(f"{ind}show_labels = false")
                else:
                    out += [f'{ind}label_source = "{val}"', f"{ind}show_labels = true"]
                hit = True
                continue
            out.append(line)
        if hit:
            try:
                shutil.copy2(f, f.with_name(f.name + ".pre-hyprsidius"))
                f.write_text("\n".join(out) + "\n")
                changed.append(f.name)
            except OSError:
                pass
    return changed


def config_errors():
    """Hyprland's own list of config problems, if any."""
    r = hypr_json("configerrors")
    if isinstance(r, list):
        return [str(x).strip() for x in r if str(x).strip()]
    if isinstance(r, str) and r.strip():
        return [r.strip()]
    return []


def desktop_command(app):
    """The command an installed app's launcher runs, without the %u/%f placeholders."""
    cmd = app.get_commandline() or ""
    return re.sub(r"\s+%[fFuUdDnNickvm]", "", cmd).strip()


# ---------------------------------------------------------------- terminal for apps that open one (cachy-update)
TERMINAL_PREFERENCE = ["kitty.desktop", "foot.desktop", "Alacritty.desktop", "org.wezfurlong.wezterm.desktop",
                       "com.mitchellh.ghostty.desktop", "org.kde.konsole.desktop"]


def terminal_list_ok():
    f = XDG_CONFIG / "xdg-terminals.list"
    try:
        return any(l.strip() and not l.strip().startswith("#") for l in f.read_text().splitlines())
    except OSError:
        return False


def ensure_terminal_list():
    """Make sure ~/.config/xdg-terminals.list names a terminal, so apps that open one (cachy-update) can."""
    if terminal_list_ok():
        return True
    from gi.repository import Gio
    installed = {a.get_id() for a in Gio.AppInfo.get_all()}
    pick = next((t for t in TERMINAL_PREFERENCE if t in installed), None)
    if not pick:
        pick = next((a.get_id() for a in Gio.AppInfo.get_all() if isinstance(a, Gio.DesktopAppInfo)
                     and "TerminalEmulator" in (a.get_categories() or "")), None)
    if not pick:
        return False
    f = XDG_CONFIG / "xdg-terminals.list"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(pick + "\n")
    return True


def cachy_update_tray_ok():
    """cachy-update's tray click needs xdg-terminal-exec and a terminal set for it."""
    return bool(shutil.which("xdg-terminal-exec")) and terminal_list_ok()


def cachy_update_fix_job():
    body = ("(\n" + install_script(["xdg-terminal-exec"]) + "\n) && " + command("--ensure-terminal-list")
            + " && echo && echo ':: Done. Click the cachy-update tray icon again.' || echo '!! Something failed, see above'; "
            "echo; read -r -p 'Press Enter to close. ' _")
    return run_in_terminal(body)


# ---------------------------------------------------------------- export and import
MIMEAPPS = XDG_CONFIG / "mimeapps.list"


def _ini(path):
    import configparser
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read(path)
    except Exception:
        pass
    return cp


def export_bundle(path):
    """Everything Hyprsidius manages, in one file you can import on another setup."""
    import datetime
    cp = _ini(MIMEAPPS)
    defaults = dict(cp["Default Applications"]) if cp.has_section("Default Applications") else {}
    try:
        terminals = [l.strip() for l in (XDG_CONFIG / "xdg-terminals.list").read_text().splitlines() if l.strip()]
    except OSError:
        terminals = []
    data = {"hyprsidius_export": 1, "app_version": VERSION,
            "exported": datetime.datetime.now().isoformat(timespec="seconds"),
            "settings": load_config(), "default_apps": defaults, "terminals": terminals}
    Path(path).write_text(json.dumps(data, indent=2))
    return data


def import_bundle(path):
    """Load an exported file. Your current settings are backed up first. Returns a short summary."""
    data = json.loads(Path(path).read_text())
    if not isinstance(data, dict) or "settings" not in data or not data.get("hyprsidius_export"):
        raise ValueError("That isn't a Hyprsidius export file")
    backup_config("before-import")
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    here = load_config()
    incoming = dict(data["settings"])
    # these belong to this PC, not the file: which pages to show, and switches that need a helper or
    # background job set up on this machine (turn them on again here if you want them)
    for k in ("os_override", "usb_replug_login"):
        incoming[k] = here.get(k, "" if k == "os_override" else False)
    _write_json(CONFIG_FILE, incoming)
    cfg = load_config()  # converts settings from older versions
    save_config(cfg)
    summary = {"rules": len(cfg["rules"]), "scenes": len(cfg["scenes"]), "keybinds": len(cfg["keybinds"]),
               "defaults": 0, "skipped_apps": []}
    if data.get("default_apps"):
        from gi.repository import Gio
        cp = _ini(MIMEAPPS)
        if not cp.has_section("Default Applications"):
            cp.add_section("Default Applications")
        for mime, ids in data["default_apps"].items():
            first = ids.split(";")[0].strip()
            try:
                ok = Gio.DesktopAppInfo.new(first) is not None
            except TypeError:
                ok = False
            if ok:
                cp["Default Applications"][mime] = ids
                summary["defaults"] += 1
            elif first not in summary["skipped_apps"]:
                summary["skipped_apps"].append(first)
        if MIMEAPPS.exists():
            shutil.copy2(MIMEAPPS, MIMEAPPS.with_name("mimeapps.list.pre-hyprsidius-import"))
        with open(MIMEAPPS, "w") as f:
            cp.write(f, space_around_delimiters=False)
    if data.get("terminals"):
        (XDG_CONFIG / "xdg-terminals.list").write_text("\n".join(data["terminals"]) + "\n")
    if cfg.get("idle", {}).get("managed"):
        write_idle(cfg)
    try:  # put this PC in line with what was imported
        import osdetect
        if osdetect.current(cfg) in osdetect.KDE:
            import kde
            import usbreplug
            b = cfg.get("kde_borders") or {}
            if b:
                kde.apply_borders({**kde.BORDER_DEFAULTS, **b})
                kde.set_follow_wallpaper(bool(b.get("follow_wallpaper")))
            usbreplug.set_kde_shortcut(cfg.get("usb_replug_key") or None)
        elif RULES_FILE.exists():
            sync_rules(cfg)
    except Exception:
        pass
    return summary
