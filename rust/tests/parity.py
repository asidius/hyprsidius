"""Rust vs Python: the same settings must give byte-identical Hyprland Lua."""
import json, os, random, shutil, subprocess, sys, copy
ROOT = "/tmp/audit/rs/env"
shutil.rmtree(ROOT, ignore_errors=True)
H = ROOT + "/home"; RT = ROOT + "/run"
for d in (H + "/.config/hypr", H + "/.local/bin", RT): os.makedirs(d, exist_ok=True)
open(H + "/.config/hypr/hyprland.lua", "w").write("-- test\nrequire(\"hyprsidius-rules\")\n")
open(H + "/.local/bin/hyprsidius", "w").write("#!/bin/sh\n"); os.chmod(H + "/.local/bin/hyprsidius", 0o755)
# a config file with rules that send apps to workspaces, and a floating workspace
os.makedirs(H + "/.config/hypr/noirglass", exist_ok=True)
open(H + "/.config/hypr/apps.lua", "w").write('''
hl.window_rule({ name = "x", match = { class = "^(steam)$" }, workspace = "gaming silent" })
hl.window_rule({ match = { class = "(?i)^(discord|vesktop)$", title = "Disc.*" }, workspace = "3" })
hl.window_rule({ match = { workspace = "name:float" }, float = true })
hl.window_rule({ match = { class = "^(spotify)$" }, workspace = "name:music", float = true })
''')
open(H + "/.config/hypr/noirglass/theme.lua", "w").write('hl.rule({ match = { title = "^(Picture-in-Picture)$" }, workspace = "5" })\n')
env = dict(os.environ, HOME=H, XDG_CONFIG_HOME=H + "/.config", XDG_RUNTIME_DIR=RT, XDG_STATE_HOME=H + "/.local/state",
           HYPRLAND_INSTANCE_SIGNATURE="fake", PATH="/tmp/audit/bin:/usr/bin:/bin")
sys.path.insert(0, "/tmp/audit/rs")
import fakehypr
fakehypr.serve(RT, {"monitors": [{"id": 0, "name": "DP-1"}, {"id": 1, "name": "HDMI-A-1"}], "clients": [],
                    "workspaces": [], "binds": [], "configerrors": [], "workspacerules": []})
RUST = "/home/claude/hyprsidius/rust/target/debug/hyprsidius"
PY = ["/usr/bin/python3.12", "-c", "import sys; sys.path.insert(0,'/home/claude/hyprsidius/app'); import core; "
      "p = sys.argv[1] if len(sys.argv) > 1 else None; sys.stdout.write(core.build_lua(core.load_config(), p))"]
rnd = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
def pick(*a): return rnd.choice(a)
def rule(i):
    r = {"id": f"r{i:07d}", "class": pick("kitty", "steam", "org.gnome.Nautilus", "a b+c", 'q"uote'), "enabled": pick(True, True, False),
         "profile": pick("", "", "Docked", "Laptop"), "title": pick("", "", "Settings", "x.y*"), "workspace": pick("", "", "3", 5, "gaming"),
         "mode": pick("", "", "float", "tile", "fullscreen", "maximize"), "on_open": pick(True, False),
         "size": pick(True, False), "size_unit": pick("px", "%", "bogus"), "width": pick(1200, 50.5, "800", 33.333333),
         "height": pick(800, 70, 12.25), "position": pick("center", "saved", "none", "weird"), "anchor": pick(*["top-left", "top-right", "bottom-left", "bottom-right"]),
         "pos_unit": pick("px", "%"), "x": pick(0, 10, -20.5, 5.0), "y": pick(0, 30, 12.5), "pin": pick(True, False),
         "opacity": pick(1.0, 0.9, "0.85", 1), "no_anim": pick(True, False), "border": pick(True, False), "border_size": pick(2, 3),
         "border_color": pick("rgba(33ccffee)", "rgba(ff0000ff)")}
    if rnd.random() < 0.2: r.pop("position"); r["center"] = pick(True, False)
    return r
def cfg():
    c = {"version": 3, "rules": [rule(i) for i in range(rnd.randint(0, 7))],
         "profiles": {"Docked": {"monitors": ["DP-1", "HDMI-A-1"]}, "Laptop": {"monitors": ["eDP-1"]}},
         "profile_override": pick("", "", "Laptop"),
         "monitors": {"DP-1": {"managed": pick(True, False), "mode": pick("2560x1440@165.00", "preferred", "highrr"), "full_range": pick(True, False),
                               "refresh": pick(60, 165), "position": pick("0x0", "", "auto-right"), "scale": pick(1, 1.25, 1.5, 2.0),
                               "transform": pick(0, 1), "vrr": pick(0, 1, 2), "bitdepth": pick(8, 10), "disabled": pick(False, False, True)},
                      "HDMI-A-1": {"managed": True, "mode": "1920x1080@60.00", "full_range": True, "refresh": 60}},
         "binds": {"save_active": pick("SUPER + ALT + S", ""), "scene_save": pick("", "SUPER + ALT + W")},
         "scenes": {"Work": {"workspace": "1", "windows": [], "bind": pick("", "SUPER + 1")}, "Games x": {"workspace": "gaming", "windows": [], "bind": "SUPER + G"}},
         "float_self": pick(True, False), "programs": {}}
    if rnd.random() < .5: c["app_scale"] = {"managed": pick(True, False), "value": pick(1, 2, "2")}
    if rnd.random() < .3: c["cursor_adwaita"] = True
    if rnd.random() < .6: c["primary_monitor"] = pick("DP-1", "HDMI-A-1"); c["primary_ws1"] = pick(True, False)
    if rnd.random() < .6:
        c["workspaces"] = {"managed": pick(True, False), "block": True, "map": rnd.choice([
            {"1": "DP-1", "gaming": "DP-1", "2": "HDMI-A-1", "3": "HDMI-A-1", "10": "DP-1"},
            {"2": "DP-1", "1": "HDMI-A-1", "music": "HDMI-A-1"}, {}])}
    if rnd.random() < .3: c["usb_replug_key"] = pick("SUPER + U", "  ")
    if rnd.random() < .3: c["hdr"] = {"managed": True, "auto": pick(0, 1, 2)}
    if rnd.random() < .5: c["mouse"] = {"managed": pick(True, False), "follow_mouse": pick(0, 1, 2), "sensitivity": pick(0, -0.5, 0.25),
                                       "accel_profile": pick(0, 1, 2), "no_warps": pick(True, False), "inactive_timeout": pick(0, 5)}
    if rnd.random() < .5: c["blur"] = {"managed": pick(True, False), "enabled": pick(True, False), "size": pick(6, 8), "passes": 3,
                                      "brightness": pick(0.75, 1, 1.25), "vibrancy": pick(0, 0.2)}
    if rnd.random() < .6: c["appearance"] = {"enabled": True, "border_size": pick(1, 2), "active": pick(["rgba(33ccffee)", "rgba(00ff99ee)"], ["rgba(ffffffff)"]),
                                            "gradient": pick(True, False), "angle": pick(45, 90), "inactive": "rgba(595959aa)", "rounding": pick(0, 10),
                                            "gaps_in": 5, "gaps_out": pick(10, 20)}
    if rnd.random() < .6: c["ws_behaviour"] = {pick("1", "3", "gaming", "10"): {"managed": pick(True, False), "float": pick(True, False), "tile": pick(True, False),
                                                    "layout": pick("", "master", "bogus"), "custom_gaps": pick(True, False), "gaps_in": 3, "gaps_out": 9,
                                                    "float_size": pick(True, False), "float_w": pick(60, 5, 150), "float_h": 70}}
    if rnd.random() < .6: c["app_homes"] = [{"class": pick("^(steam)$", "(?i)^(discord|vesktop)$", "(?i)^(kitty)$"), "title": pick("", "Disc.*"),
                                             "workspace": pick("2", "music", "gaming"), "silent": pick(True, False), "removed": pick(False, False, True)}]
    if rnd.random() < .6: c["keybinds"] = [
        {"id": "k1", "keys": pick("SUPER + T", "super+shift+t", ""), "replaces": pick("", "SUPER + Q", "SUPER+RETURN"), "kind": pick("command", "original", "off"),
         "command": pick("kitty", " firefox --new ", ""), "dispatcher": pick("killactive", "workspace", "movetoworkspace", "movefocus", "exec", "hl.dsp.window.close()"),
         "arg": pick("", "3", "l", "gaming"), "label": ""},
        {"id": "k2", "keys": "SUPER + mouse:272", "replaces": "", "kind": "original", "command": "", "dispatcher": "togglefloating", "arg": "", "label": ""}]
    return c
fails = 0
N = int(sys.argv[2]) if len(sys.argv) > 2 else 200
for i in range(N):
    c = cfg()
    open(H + "/.config/hyprsidius/sizes.json" if os.path.isdir(H + "/.config/hyprsidius") else (os.makedirs(H + "/.config/hyprsidius") or H + "/.config/hyprsidius/sizes.json"), "w").write(json.dumps(c))
    prof = pick(None, None, "Docked", "")
    extra = [prof] if prof is not None else []
    a = subprocess.run(PY + extra, env=env, capture_output=True, text=True)
    b = subprocess.run([RUST, "--dump-lua"] + extra, env=env, capture_output=True, text=True)
    if a.returncode or b.returncode or a.stdout != b.stdout:
        fails += 1
        if fails <= 2:
            print("CASE", i, "py rc", a.returncode, a.stderr[-500:], "rs rc", b.returncode, b.stderr[-300:])
            import difflib
            print("".join(list(difflib.unified_diff(a.stdout.splitlines(1), b.stdout.splitlines(1), "python", "rust"))[:40]))
            json.dump(c, open(f"/tmp/audit/rs/fail{i}.json", "w"), indent=1)
print(f"{N - fails}/{N} identical; last output {len(b.stdout)} bytes, {b.stdout.count(chr(10))} lines")
