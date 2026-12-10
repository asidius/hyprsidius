"""Rust vs Python pages: same sections and same action results, in a fake Hyprland, on every setup."""
import json, os, shutil, subprocess, sys, copy, difflib
sys.path.insert(0, "/tmp/audit/rs")
import fakehypr
ROOT = "/tmp/audit/pg"
RUST = os.environ.get("RUSTBIN", "/home/claude/hyprsidius/rust/target/debug/hyprsidius")
PYD = ["/usr/bin/python3.12", "/home/claude/hyprsidius/rust/tests/pydump.py"]
mons = [{"id": 0, "name": "DP-1", "make": "Dell", "model": "SE2416H", "description": "Dell SE2416H", "x": 0, "y": 0, "width": 1920, "height": 1080,
         "refreshRate": 60.0, "scale": 1.0, "transform": 0, "vrr": False, "disabled": False, "availableModes": ["1920x1080@60.00Hz", "1280x720@60.00Hz"],
         "reserved": [0, 0, 0, 0], "activeWorkspace": {"id": 1, "name": "1"}, "focused": True},
        {"id": 1, "name": "HDMI-A-1", "make": "LG", "model": "27GL", "description": "", "x": 1920, "y": 0, "width": 2560, "height": 1440,
         "refreshRate": 143.97, "scale": 1.25, "transform": 0, "vrr": True, "disabled": False, "availableModes": ["2560x1440@143.97Hz"],
         "reserved": [0, 0, 0, 0], "activeWorkspace": {"id": 2, "name": "2"}, "focused": False}]
clients = [{"address": "0xa1", "class": "kitty", "title": "fish ~", "pid": 999991, "floating": True, "fullscreen": False, "size": [800, 600], "at": [100, 100],
            "workspace": {"id": 1, "name": "1"}, "monitor": 0, "pinned": False},
           {"address": "0xa2", "class": "steam", "title": "Steam - Settings", "pid": 999992, "floating": False, "fullscreen": False, "size": [1200, 900], "at": [2000, 50],
            "workspace": {"id": 2, "name": "2"}, "monitor": 1, "pinned": False},
           {"address": "0xa3", "class": "steam", "title": "Friends List", "pid": 999992, "floating": True, "fullscreen": False, "size": [300, 700], "at": [2100, 60],
            "workspace": {"id": 2, "name": "2"}, "monitor": 1, "pinned": False}]
binds = [{"modmask": 64, "key": "RETURN", "dispatcher": "exec", "arg": "kitty", "description": "", "submap": "", "mouse": False},
         {"modmask": 64, "key": "Q", "dispatcher": "killactive", "arg": "", "description": "Close window", "submap": "", "mouse": False},
         {"modmask": 65, "key": "S", "dispatcher": "exec", "arg": "grim -g", "description": "Screenshot", "submap": "", "mouse": False},
         {"modmask": 64, "key": "F", "dispatcher": "fullscreen", "arg": "0", "description": "", "submap": "", "mouse": False}]
cfg = {"version": 3, "rules": [{"id": "r1", "class": "kitty", "enabled": True, "size": True, "width": 900, "height": 600, "position": "center", "mode": "float", "on_open": True},
                               {"id": "r2", "class": "org.gnome.Nautilus", "enabled": False, "size": True, "size_unit": "%", "width": 50, "height": 60.5, "position": "saved", "x": 10, "y": 5, "anchor": "bottom-right", "pos_unit": "%", "profile": "Docked"}],
       "profiles": {"Docked": {"monitors": ["DP-1", "HDMI-A-1"]}, "Laptop": {"monitors": ["eDP-1"]}},
       "scenes": {"Work": {"workspace": "1", "bind": "SUPER + ALT + 1", "windows": [{"class": "kitty", "width": 800, "height": 600, "x": 1, "y": 2, "monitor": "DP-1", "cmd": "kitty"}]}},
       "keybinds": [{"id": "k1", "keys": "SUPER + T", "replaces": "", "kind": "command", "command": "kitty", "dispatcher": "", "arg": "", "label": ""},
                    {"id": "k2", "keys": "", "replaces": "SUPER + Q", "kind": "off", "command": "", "dispatcher": "", "arg": "", "label": "Close window"}],
       "tray_commands": [{"name": "Update", "command": "sudo pacman -Syu", "terminal": True}],
       "app_homes": [{"class": "(?i)^(discord)$", "title": "", "workspace": "3", "silent": True}],
       "ws_behaviour": {"3": {"managed": True, "float": True, "float_size": True, "float_w": 50, "float_h": 60}},
       "workspaces": {"managed": True, "block": True, "map": {"1": "DP-1", "2": "HDMI-A-1", "gaming": "DP-1"}},
       "primary_monitor": "DP-1", "appearance": {"enabled": True, "border_size": 3, "active": ["rgba(ff0000ff)", "rgba(00ff00aa)"], "gradient": True, "angle": 90}}

def setup(os_key):
    shutil.rmtree(ROOT, ignore_errors=True)
    H = ROOT + "/home"; RT = ROOT + "/run"
    for d in (H + "/.config/hypr", H + "/.config/hyprsidius", H + "/.local/bin", RT, H + "/.local/share/applications"): os.makedirs(d, exist_ok=True)
    open(H + "/.config/hypr/hyprland.lua", "w").write('-- test\nrequire("hyprsidius-rules")\n')
    c = copy.deepcopy(cfg); c["os_override"] = os_key
    json.dump(c, open(H + "/.config/hyprsidius/sizes.json", "w"))
    for n, cls in (("kitty", "kitty"), ("steam", "steam"), ("org.gnome.Nautilus", "org.gnome.Nautilus")):
        open(f"{H}/.local/share/applications/{n}.desktop", "w").write(f"[Desktop Entry]\nType=Application\nName={n.split('.')[-1].title()}\nExec={n} %U\nIcon={n}\nStartupWMClass={cls}\n")
    fakehypr.serve(RT, {"monitors all": mons, "monitors": mons, "clients": clients, "workspaces": [{"id": 1, "name": "1"}, {"id": 2, "name": "2"}, {"id": 3, "name": "3"}],
                        "binds": binds, "configerrors": [], "workspacerules": [], "activeworkspace": {"id": 1, "name": "1"}, "activewindow": clients[0]})
    return dict(os.environ, HOME=H, XDG_CONFIG_HOME=H + "/.config", XDG_RUNTIME_DIR=RT, XDG_STATE_HOME=H + "/.local/state", XDG_DATA_HOME=H + "/.local/share",
                XDG_DATA_DIRS=H + "/nodirs", XDG_CACHE_HOME=H + "/.cache", HYPRLAND_INSTANCE_SIGNATURE="fake", HYPRSIDIUS_APP_DIR="/home/claude/hyprsidius/app",
                PATH="/tmp/audit/bin:/usr/bin:/bin", HS_WAIT="400", HS_NO_DELAY="1")

IGNORE_KEYS = {"preview"}
def clean(x, k=None):
    if isinstance(x, dict):
        out = {}
        for kk, v in x.items():
            if kk in IGNORE_KEYS: continue
            if kk == "value" and x.get("type") == "image": continue
            if kk == "folder": continue
            out[kk] = clean(v, kk)
        return out
    if isinstance(x, list): return [clean(v) for v in x]
    if isinstance(x, float) and x == int(x): return int(x)
    if isinstance(x, str):
        import re
        return re.sub(r"^(mine|edit|undo):[0-9a-f]{8}$", r"\1:ID", x)
    return x

def run(cmd, env):
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
    if r.returncode != 0 and not r.stdout: print("ERR", cmd[:3], r.stderr[-800:])
    out = [clean(json.loads(l)) for l in r.stdout.splitlines() if l.strip().startswith(("[", "{"))]
    for o in out:
        if isinstance(o, dict) and "toasts" in o: o["toasts"].sort()
    return out

SCRIPTS = {
    "windows": [[], ["app:kitty=\"\"", "r0.size_unit=1", "r0.width=40", "r0.mode=0", "rup:0=\"\"", "ed_addrule=\"\"", "rdel:1=\"\"", "winrule:0=\"\"", "ed_save=\"\""],
                ["def_en=true", "def_w=1500", "def_save=\"\""], ["app:steam=\"\"", "use:0=\"\"", "r0.border_color=\"#112233\"", "ed_cancel=\"\""]],
    "scenes": [[], ["sc:Work=\"\"", "name=\"Mine\"", "save=\"\"", "bind:Work=\"SUPER + K\"", "savebind:Work=\"\"", "del:Mine=\"\""]],
    "wsbehave": [[], ["wsx:3=\"\"", "w:3:mode=0", "addcls:3=\"spotify\"", "wsx:1=\"\"", "w:1:own=true", "w:1:gi=12", "noir=\"\"", "save=\"\""]],
    "monitors": [[], ["m:DP-1:managed=true", "m:DP-1:scale=1.5", "swap=\"\"", "lineup=\"\"", "canvas={\"name\": \"DP-1\", \"x\": 5000, \"y\": 10}", "hdr=2", "hdr_save=\"\"", "pname=\"Desk\"", "pdel:Laptop=\"\""]],
    "look": [[], ["en=true", "pal=0", "c1=\"#abcdefff\"", "grad=false", "app_save=\"\"", "b_managed=true", "b_vib=0.33", "blur_save=\"\"", "glass=1"]],
    "keybinds": [[], ["q=\"screen\"", "edit:k1=\"\"", "k_kind=1", "k_act=0", "k_cancel=\"\"", "bind:SUPER + Q|=\"\"", "k_keys=\"SUPER + T\"", "k_turnoff:0=\"\"", "k_save=\"\"", "undo:k2=\"\""],
                 ["addbind=\"\"", "k_cmd=\"foot\"", "k_keys=\"SUPER + RETURN\"", "k_save=\"\""]],
    "mouse": [[], ["sensitivity=0.4", "save=\"\"", "reset=\"\""]],
    "apps": [[]], "gaming": [["copy:0=\"\""]], "terminal": [["st:jetpack=\"\""]], "artcraft": [[]], "kdeapps": [[]],
    "power": [[], ["lock=false", "fade=2.5", "save=\"\""]], "vpn": [[]], "tweaks": [[], ["tw:vrr=false", "undo=\"\""]],
    "system": [[], ["manual=true", "os=2", "u_secs=5"]],
    "settings": [[], ["tcadd=\"\"", "tc_cmd=\"echo hi\"", "tcsave=\"\"", "tcedit:0=\"\"", "tccancel=\"\"", "tcdel:1=\"\"", "b_save=\"SUPER + B\"", "bsave=\"\""]],
    "noirglass": [[], ["bdef=\"\""]], "omarchyshell": [[]],
}

def diff(a, b):
    sa = json.dumps(a, indent=1, sort_keys=True, ensure_ascii=False).splitlines()
    sb = json.dumps(b, indent=1, sort_keys=True, ensure_ascii=False).splitlines()
    return "\n".join(list(difflib.unified_diff(sa, sb, "python", "rust", lineterm="", n=2))[:60])

bad = total = 0
only = sys.argv[1:] or None
for os_key in ("omarchy", "cachyos-hyprland", "cachyos-kde", "bazzite"):
    import importlib
    sys.path.insert(0, "/home/claude/hyprsidius/app")
    env = setup(os_key)
    keys = subprocess.run(["/usr/bin/python3.12", "-c", "import sys; sys.path.insert(0,'/home/claude/hyprsidius/app'); from qt import pages as P; print(' '.join(P.page_keys(sys.argv[1])))", os_key],
                          env=env, capture_output=True, text=True).stdout.split()
    for k in keys:
        if k == "processes" or (only and k not in only): continue
        for script in SCRIPTS.get(k, [[]]):
            env = setup(os_key)
            py = run(PYD + [k] + script, env)
            env = setup(os_key)
            rs = run([RUST, "--dump-page", k] + script, env)
            total += 1
            if py != rs:
                bad += 1
                n = next((i for i in range(min(len(py), len(rs))) if py[i] != rs[i]), min(len(py), len(rs)))
                print(f"== {os_key} {k} {script} step {n} (py {len(py)} lines, rust {len(rs)})")
                if n < len(py) and n < len(rs): print(diff(py[n], rs[n]))
print(f"{total - bad}/{total} identical")
