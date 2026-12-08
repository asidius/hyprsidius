"""Background resizer: listens to Hyprland events and applies rules."""

import os
import signal
import socket
import sys
import threading
import time

from core import (CONFIG_FILE, PID_FILE, RUNTIME, active_profile, already_applied, apply_rule,
                  find_client, has_rules_include, hypr_json, load_config, load_state, match_rule,
                  pid_alive, place_workspaces, reload_hyprland, set_state, set_x11_primary, start_tray,
                  write_rules)


def run_daemon():
    if pid_alive():
        print("hyprsidius daemon already running")
        return
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig:
        sys.exit("Not running under Hyprland")

    PID_FILE.write_text(str(os.getpid()))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    state = {"cfg": load_config(), "mtime": None, "recent": {}, "profile": None, "mon_timer": None}
    lock = threading.Lock()

    def cfg():
        try:
            m = CONFIG_FILE.stat().st_mtime
        except OSError:
            m = 0
        if m != state["mtime"]:
            state["mtime"], state["cfg"] = m, load_config()
            state["profile"] = active_profile(state["cfg"])
        return state["cfg"]

    def check_profile():
        """Monitor plugged or unplugged: switch layout profile if needed."""
        c = load_config()
        state["cfg"] = c
        p = active_profile(c)
        state["profile"] = p
        set_x11_primary(c.get("primary_monitor"))
        if state.get("started"):
            place_workspaces(c)  # a monitor came or went: put workspaces back where they belong
        if load_state().get("active_profile") != p:
            set_state(active_profile=p)
            if has_rules_include():
                write_rules(c, p)
                reload_hyprland()

    def on_monitor_change():
        if state["mon_timer"]:
            state["mon_timer"].cancel()
        state["mon_timer"] = threading.Timer(1.0, check_profile)  # wait for the setup to settle
        state["mon_timer"].start()

    floated = {}  # windows Hyprsidius floated because of their workspace: addr -> workspace

    def on_move(addr, wsname):
        """Float windows moved onto a float workspace; tile them again when they leave it."""
        from wsbehave import float_workspaces, set_floating
        conf = cfg()
        fws = float_workspaces(conf)
        c = find_client(addr)
        if not c:
            return
        if wsname in fws and not c.get("floating"):
            set_floating(addr, True)
            floated[addr] = wsname
            time.sleep(0.05)
        elif wsname not in fws and addr in floated and c.get("floating"):
            src = floated.pop(addr)
            if conf["ws_behaviour"].get(src, {}).get("tile_back", True):
                set_floating(addr, False)
                return
        handle(addr, False)

    def handle(addr, opened, retry=True):
        with lock:
            now = time.monotonic()
            if now - state["recent"].get(addr, 0) < 0.3:
                return
            c = find_client(addr)
            if not c:
                return
            conf = cfg()
            rule = match_rule(conf, c, opened, state["profile"])
            if not c.get("floating") and not (opened and rule and rule.get("mode") in ("float", "tile",
                                                                                    "fullscreen", "maximize")):
                if opened and retry:  # a float rule may land a moment later
                    threading.Timer(0.15, handle, (addr, opened, False)).start()
                elif opened:
                    log(f"open {c.get('class')}: tiled, no float rule matched")
                return
            if not rule:
                if opened and retry:  # titles are often set just after opening
                    threading.Timer(0.25, handle, (addr, opened, False)).start()
                elif opened:
                    log(f"open {c.get('class')} '{c.get('title', '')[:40]}': no rule matched")
                return
            if opened and rule.get("size"):
                # Chromium/Electron apps (Helium, Discord, ...) open at their own remembered size and only
                # obey the rule's size on the next resize, so check again once they've drawn and fix it.
                log(f"open {c.get('class')} '{c.get('title', '')[:40]}' size {c['size']} rule {rule.get('id')}")
                for delay, nudge in ((0.4, True), (1.2, True), (2.5, False)):
                    threading.Timer(delay, recheck, (addr, rule, nudge)).start()
            if opened and already_applied(c, rule):  # native rule already placed it
                return
            state["recent"][addr] = now
        apply_rule(addr, rule, client=c)

    def recheck(addr, rule, nudge=False):
        c = find_client(addr)
        if not c or not c.get("floating") or c.get("fullscreen"):
            return
        if not already_applied(c, rule):
            log(f"recheck {c.get('class')}: was {c['size']}, fixing")
            apply_rule(addr, rule, client=c)
        elif nudge:
            # Hyprland can report the right size while Chromium still draws at its own remembered size;
            # a 1px resize and back makes the app redraw at the size it was given
            from core import dispatch_many, normalize
            w, h = c["size"]
            lw = f'window = "address:{addr}"'
            pairs = [(f"resizewindowpixel exact {w - 1} {h},address:{addr}",
                      f"hl.dsp.window.resize({{ x = {w - 1}, y = {h}, relative = false, {lw} }})"),
                     (f"resizewindowpixel exact {w} {h},address:{addr}",
                      f"hl.dsp.window.resize({{ x = {w}, y = {h}, relative = false, {lw} }})")]
            if normalize(rule)["position"] == "center":
                pairs.append(("centerwindow 1", f"hl.dsp.window.center({{ {lw} }})"))
            dispatch_many(pairs)
            log(f"nudge {c.get('class')} at {w}x{h}")

    def log(msg):
        # the log lives in RAM ($XDG_RUNTIME_DIR): keep it under 256 KB by dropping the older half
        f = RUNTIME / "hyprsidius-daemon.log"
        try:
            if f.exists() and f.stat().st_size > 256 * 1024:
                data = f.read_bytes()
                f.write_bytes(data[len(data) // 2:].split(b"\n", 1)[-1])
            with open(f, "a") as fh:
                fh.write(time.strftime("%H:%M:%S ") + msg + "\n")
        except OSError:
            pass

    def watch_wallpaper():
        """Borders that follow the wallpaper: when the wallpaper changes, rebuild and reload."""
        from core import wallpaper_signature
        last = [None]
        while True:
            time.sleep(4)
            try:
                a = cfg()["appearance"]
                terms = bool(cfg().get("term_colours"))
                if not (terms or (a.get("enabled") and a.get("palette") == "wallpaper")):
                    last[0] = None
                    continue
                sig = wallpaper_signature(cfg())
                if last[0] is not None and sig != last[0] and terms:
                    import terminal
                    log("wallpaper changed: terminal colours " + terminal.sync_colours()[1])
                if last[0] is not None and sig != last[0] and a.get("enabled") and a.get("palette") == "wallpaper" and has_rules_include():
                    write_rules(cfg(), state["profile"])
                    reload_hyprland()
                    log(f"wallpaper changed: borders updated from {sig[0] if sig else 'none'}")
                last[0] = sig
            except Exception as e:  # never let the watcher stop the service
                log(f"wallpaper watcher: {e}")
    threading.Thread(target=watch_wallpaper, daemon=True).start()

    def lock_workspace(name):
        """'Only allow my workspaces' is on: something opened a workspace that isn't assigned. Send its windows
        and your view back at once; Hyprland removes the empty workspace itself."""
        from core import tidy_workspaces
        for delay in (0.15, 0.6):  # again shortly after, for windows that arrive a moment later
            time.sleep(delay)
            try:
                n = tidy_workspaces(cfg(), back=state.get("last_ws"))
                log(f"workspace lock: '{name}' is not one of yours; moved {n} window(s) back")
            except Exception as e:
                log(f"workspace lock: {e}")

    def watch_include():
        """Hyprsidius must load last. If an update of your setup rewrote hyprland.lua, put it back."""
        from core import guard_include
        while True:
            time.sleep(20)
            try:
                if guard_include():
                    log("hyprland.lua changed: moved the Hyprsidius rules back to the end")
                    time.sleep(40)
            except Exception as e:
                log(f"include watcher: {e}")
    threading.Thread(target=watch_include, daemon=True).start()

    def sweep_workspaces():
        """Belt and braces: every few seconds, send anything on an unassigned workspace home."""
        from core import tidy_workspaces
        while True:
            time.sleep(1)
            try:
                w = cfg().get("workspaces", {})
                if w.get("managed") and w.get("block", True):
                    n = tidy_workspaces(cfg(), back=state.get("last_ws"))
                    if n:
                        log(f"workspace lock: swept {n} window(s) off unassigned workspaces")
            except Exception as e:
                log(f"workspace sweep: {e}")
    threading.Thread(target=sweep_workspaces, daemon=True).start()

    cfg()
    check_profile()
    state["started"] = True
    if state["cfg"]["tray"]:
        start_tray()

    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(str(RUNTIME / "hypr" / sig / ".socket2.sock"))
        with s, s.makefile("r", errors="replace") as f:
            recent = []
            for line in f:
                recent = (recent + [line.rstrip("\n")[:90]])[-8:]
                ev, _, data = line.rstrip("\n").partition(">>")
                if ev == "closewindow":  # forget closed windows so these maps don't grow all day
                    a = data.strip()
                    for k in (a, "0x" + a, a.removeprefix("0x")):
                        state["recent"].pop(k, None)
                        floated.pop(k, None)
                if len(state["recent"]) > 256:
                    keep = sorted(state["recent"].items(), key=lambda kv: kv[1])[-128:]
                    state["recent"].clear()
                    state["recent"].update(keep)
                if ev.startswith("monitoradded") or ev.startswith("monitorremoved"):
                    on_monitor_change()
                    continue
                parts = data.split(",")
                if ev == "workspacev2":
                    if parts[-1] in (cfg().get("workspaces", {}).get("map") or {}):
                        state["last_ws"] = parts[-1]
                    continue
                if ev == "createworkspacev2":
                    w = cfg().get("workspaces", {})
                    name = parts[-1]
                    if (w.get("managed") and w.get("block", True) and name not in (w.get("map") or {})
                            and not name.startswith("special")):
                        log(f"workspace '{name}' created right after: " + " | ".join(recent[:-1][-6:]))
                        threading.Thread(target=lock_workspace, args=(name,), daemon=True).start()
                    continue
                if ev == "openwindow":
                    opened = True
                elif ev == "movewindowv2":
                    threading.Thread(target=on_move, args=("0x" + parts[0], parts[-1]), daemon=True).start()
                    continue
                elif ev == "changefloatingmode" and parts[-1] == "1":
                    opened = False
                else:
                    continue
                threading.Thread(target=handle, args=("0x" + parts[0], opened), daemon=True).start()
    finally:
        try:
            if PID_FILE.read_text() == str(os.getpid()):
                PID_FILE.unlink()
        except OSError:
            pass
