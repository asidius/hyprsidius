"""Shortcut actions, scenes and profiles (used by the CLI, tray and app)."""

import os
import shlex
import socket
import time
from pathlib import Path

from core import (RUNTIME, active_profile, apply_rule, capture, dispatch_many, get_clients,
                  hypr_json, load_config, lua_q, match_rule, normalize, notify, rule_matches,
                  save_config, sync_rules)


def _active_window():
    c = hypr_json("activewindow")
    return c if isinstance(c, dict) and c.get("class") else None


# ---------------------------------------------------------------- focused window
def save_active():
    cfg = load_config()
    c = _active_window()
    if not c:
        return notify("No focused window")
    if not c.get("floating"):
        return notify("Float the window first", "Only floating windows can be saved.")
    profile = active_profile(cfg)
    r = next((r for r in cfg["rules"] if rule_matches(r, c, profile)), None)
    if r is None:
        r = normalize({"class": c["class"], "on_open": True, "position": "saved"})
        cfg["rules"].append(r)
    r.update(capture(c, r))
    r["size"] = True
    r["position"] = "saved"
    save_config(cfg)
    sync_rules(cfg)
    unit = "%" if r["size_unit"] == "%" else ""
    notify(f"Saved {c['class']}", f"{r['width']}{unit} × {r['height']}{unit}")


def apply_active():
    cfg = load_config()
    c = _active_window()
    if not c:
        return notify("No focused window")
    r = match_rule(cfg, c)
    if not r:
        return notify(f"No saved layout for {c['class']}")
    apply_rule(c["address"], r, make_float=True, client=c)


# ---------------------------------------------------------------- scenes
def _proc_cmd(pid):
    try:
        parts = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        parts = [p.decode(errors="replace") for p in parts if p]
        return " ".join(shlex.quote(p) for p in parts)
    except (OSError, TypeError):
        return ""


def workspace_name(ws):
    return ws.get("name") or str(ws.get("id"))


def scene_save(name, workspace=None):
    cfg = load_config()
    if workspace is None:
        workspace = workspace_name(hypr_json("activeworkspace") or {})
    workspace = str(workspace)
    wins = [c for c in get_clients() if c.get("floating")
            and workspace in (str((c.get("workspace") or {}).get("id")), (c.get("workspace") or {}).get("name"))]
    entries = []
    for c in wins:
        entries.append({"class": c["class"], "title": c.get("title", ""),
                        "cmd": _proc_cmd(c.get("pid")), **capture(c)})
    old = cfg["scenes"].get(name, {})
    cfg["scenes"][name] = {"workspace": workspace, "windows": entries, "bind": old.get("bind", "")}
    save_config(cfg)
    return len(entries)


def scene_save_current():
    ws = workspace_name(hypr_json("activeworkspace") or {})
    n = scene_save(f"Workspace {ws}", ws)
    notify(f"Saved scene “Workspace {ws}”", f"{n} floating window{'s' if n != 1 else ''}")


def _scene_rule(e):
    return normalize({"size": True, "width": e["width"], "height": e["height"], "position": "saved",
                      "x": e["x"], "y": e["y"], "monitor": e.get("monitor")})


def scene_restore(name, wait=30):
    cfg = load_config()
    s = cfg["scenes"].get(name)
    if not s:
        return notify(f"No scene called {name}")
    ws = s["workspace"]
    clients = get_clients()
    used, pending = set(), []
    for e in s["windows"]:
        cands = [c for c in clients if c["class"] == e["class"] and c["address"] not in used]
        c = next((c for c in cands if c.get("title") == e.get("title")), cands[0] if cands else None)
        if c:
            used.add(c["address"])
            t = f"address:{c['address']}"
            if workspace_name(c.get("workspace") or {}) != ws:
                dispatch_many([(f"movetoworkspacesilent {ws},{t}",
                                f'hl.dsp.window.move({{ workspace = {lua_q(ws)}, window = "{t}" }})')])
            apply_rule(c["address"], _scene_rule(e), make_float=True)
        elif e.get("cmd"):
            dispatch_many([(f"exec [workspace {ws} silent] {e['cmd']}",
                            f"hl.dsp.exec_cmd({lua_q(e['cmd'])}, {{ workspace = {lua_q(ws + ' silent')} }})")])
            pending.append(e)
    dispatch_many([(f"workspace {ws}", f"hl.dsp.focus({{ workspace = {lua_q(ws)} }})")])
    if pending:
        _place_when_open(pending, wait)


def _place_when_open(pending, wait):
    """Wait for launched apps to open, then place them."""
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig:
        return
    end = time.monotonic() + wait
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(str(RUNTIME / "hypr" / sig / ".socket2.sock"))
        s.settimeout(1)
        buf = b""
        while pending and time.monotonic() < end:
            try:
                d = s.recv(65536)
            except socket.timeout:
                continue
            if not d:
                break
            buf += d
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                ev, _, data = line.decode(errors="replace").partition(">>")
                if ev != "openwindow":
                    continue
                parts = data.split(",", 3)
                if len(parts) < 3:
                    continue
                e = next((e for e in pending if e["class"] == parts[2]), None)
                if e:
                    pending.remove(e)
                    time.sleep(0.3)  # let app rules settle, then the scene wins
                    apply_rule("0x" + parts[0], _scene_rule(e), make_float=True)
        s.close()
    except OSError:
        pass


# ---------------------------------------------------------------- profiles
def set_profile(name):
    cfg = load_config()
    cfg["profile_override"] = "" if name in ("", "auto") else name
    save_config(cfg)
    sync_rules(cfg)
    notify("Layout profile", active_profile(cfg) or "No matching profile")
