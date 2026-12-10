"""Power, VPN, Tweaks, System, Settings, Noir Glass (KDE) and Omarchy bar pages."""

from pathlib import Path

from qt.base import (Page, act, buttons, check, choice, colour, commit, confirm, entry, info, note, pick, res, sec,
                     spin, switch, tilde)

import osdetect as O


# ================================================================ Power
class Power(Page):
    key = "power"

    def sections(self):
        from core import idle_defaults, load_config, noctalia_state_overrides
        d = idle_defaults(load_config())
        lk, of, su = (self.v("lock", d["lock"]["enabled"]), self.v("off", d["screen_off"]["enabled"]),
                      self.v("sus", d["suspend"]["enabled"]))
        out = [sec("Lock and screen", [
            switch("lock", "Lock automatically", lk),
            spin("lock_m", "Lock after", self.v("lock_m", d["lock"]["minutes"]), 1, 480, 1, enabled=lk, unit="min"),
            switch("off", "Turn screens off automatically", of),
            spin("off_m", "Turn screens off after", self.v("off_m", d["screen_off"]["minutes"]), 1, 480, 1, enabled=of,
                 unit="min"),
            switch("sus", "Sleep automatically", su, "Locks first, then suspends"),
            spin("sus_m", "Sleep after", self.v("sus_m", d["suspend"]["minutes"]), 5, 720, 5, enabled=su, unit="min"),
            spin("fade", "Fade before acting", self.v("fade", d["fade"]), 0, 10, 0.5, 1,
                 "Seconds of dimming first; move the mouse to cancel", unit="s")],
            desc="When to lock and when to turn the screens off after you stop using the computer. Noctalia does the "
                 "locking; Hyprsidius writes its idle settings. Applies on Save.",
            actions=[act("save", "Save", style="primary")])]
        if noctalia_state_overrides():
            out.append(sec("Noctalia's Settings window has its own times", [
                note("ov", "Those win over the times above", "Use the button to clear them. A copy of Noctalia's file "
                                                             "is kept.", warn=True,
                     actions=[act("clear", "Use the times above", style="primary")])]))
        return out

    def on_save(self, *_):
        from core import idle_defaults, load_config, save_config, write_idle
        c = load_config()
        d = idle_defaults(c)
        c["idle"] = {"managed": True, "fade": round(float(self.v("fade", d["fade"])), 1),
                     "lock": {"enabled": bool(self.v("lock", d["lock"]["enabled"])),
                              "minutes": int(self.v("lock_m", d["lock"]["minutes"]))},
                     "screen_off": {"enabled": bool(self.v("off", d["screen_off"]["enabled"])),
                                    "minutes": int(self.v("off_m", d["screen_off"]["minutes"]))},
                     "suspend": {"enabled": bool(self.v("sus", d["suspend"]["enabled"])),
                                 "minutes": int(self.v("sus_m", d["suspend"]["minutes"]))}}
        save_config(c)
        self.d.clear()
        return res("Lock and screen times saved" if write_idle(load_config()) else "Couldn't write Noctalia's settings")

    def on_clear(self, *_):
        from core import clear_noctalia_state_idle
        return res("Cleared. The times above apply now." if clear_noctalia_state_idle()
                   else "Couldn't change Noctalia's file")


# ================================================================ VPN
class Vpn(Page):
    key = "vpn"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.busy = None

    def sections(self):
        import vpn as V
        inst, bund = V.installed_version(), V.bundled_version()
        if inst:
            sub = f"Version {inst} installed" + (f" · {bund} is ready to install" if V.update_available() else " · up to date")
        else:
            sub = f"Not installed · version {bund} is ready"
        rows = [info("st", "Installed" if inst else "Not installed", self.busy or sub, icon="network-vpn-symbolic",
                     busy=bool(self.busy))]
        if V.official_mullvad_running():
            rows.append(note("off", "The official Mullvad app is running", "mvpn and the official app can't both "
                             "control the network. Remove the official app first.", warn=True))
        if inst:
            bar = [("remove", "Remove", "danger", not self.busy),
                   ("install", f"Update to {bund}" if V.update_available() else "Reinstall", None, not self.busy),
                   ("open", "Open mvpn", "primary")]
        else:
            bar = [("install", "Install mvpn", "primary", not self.busy)]
        rows.append(buttons("b", bar))
        good = [info("g1", "One password prompt", "Installing, updating and removing each ask once. After that the app "
                                                  "starts its services itself, with no password."),
                info("g2", "Lockdown", "If lockdown is on, closing mvpn leaves you with no internet until you open it "
                                       "again. That's what lockdown is for."),
                info("g3", "If something goes wrong", f"The install log is {V.LOG}.")]
        return [sec("mvpn", rows, desc="Your Mullvad VPN app: log in with your Mullvad account, pick a server, split "
                                       "tunnel per app (Discord outside the VPN, for example), kill switch and "
                                       "lockdown. Closing it turns the VPN and its services off; opening it starts "
                                       "them again."),
                sec("Good to know", good)]

    def _run(self, work, label):
        if self.busy:
            return res(reload=False)
        self.busy = label

        def done(r):
            self.busy = None
            self.ctx.toast(r[1])
            self.ctx.dirty(self.key)
        self.ctx.bg(work, done)
        return res()

    def on_install(self, *_):
        import vpn as V
        return self._run(V.install, "Installing… enter your password when asked")

    def on_open(self, *_):
        import vpn as V
        return res("Opening mvpn" if V.open_app() else "mvpn isn't installed", reload=False)

    def on_remove(self, rid, v):
        if v != "yes":
            return confirm("remove", "Remove mvpn?", "Disconnects the VPN, turns lockdown off, removes this PC from "
                           "your Mullvad account and deletes mvpn.", ok="Remove", danger=True, value="yes")
        import vpn as V
        return self._run(V.uninstall, "Removing… enter your password when asked")


# ================================================================ Tweaks
def cursor_section():
    import cursor as C
    cur = O.current()
    on = C.in_use(cur)
    return sec("Cursor", [info("cur", "Omarchy cursor", "In use" if on else ("Installed, not in use" if C.installed()
                                                                              else "Not installed"),
                               icon="input-mouse-symbolic",
                               actions=[act("cursor", "Apply again" if on else "Use Omarchy cursor",
                                            style=None if on else "primary")])],
               desc="Omarchy's default cursor: Adwaita, size 24. Installs it if missing (official repos), sets it for "
                    "this setup and for GTK apps.")


class Tweaks(Page):
    key = "tweaks"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.folio_busy = False

    def sections(self):
        import tweaks as T
        from core import load_config
        cfg = load_config()
        det, sure, why = O.detect()
        cur = O.current(cfg)
        head = info("det", f"Detected: {O.LABELS[det]}", why + (" (best guess)" if sure != "sure" else ""),
                    icon="computer-symbolic")
        desc = ("Performance setup for your OS, run in one go: enter your password once and it does the rest in a "
                "terminal window, with a log and a summary.")
        if cur != O.OMARCHY:
            msg = ("Bazzite ships its own gaming tuning and updates as a whole image; changing it by hand isn't "
                   "supported. Nothing to add." if cur == O.BAZZITE else
                   "CachyOS already ships this tuning (repos, kernel, schedulers, zram). Nothing to add.")
            return [sec("Tweaks", [head, note("none", f"No tweaks for {O.LABELS[cur]}", msg)], desc=desc),
                    cursor_section()]
        out = [sec("Tweaks", [head], desc=desc)]
        if det != O.OMARCHY:
            out.append(sec("", [note("notomarchy", "This doesn't look like Omarchy",
                                     f"Hyprsidius detected {O.LABELS[det]}. These tweaks change pacman's repos and "
                                     "system services, made for Omarchy only.", warn=True),
                                switch("sure", "Run them anyway", self.v("sure", False))]))
        rows = [check(f"tw:{k}", t, self.v(f"tw:{k}", k in T.DEFAULT_ON), d) for k, t, d in T.TWEAKS]
        rows += [choice("sched", "Scheduler at boot", [l for _k, l in T.SCHED_MODES], self.v("sched", 0)),
                 note("lo", "Steam launch option", "After the tweaks, set each game's launch option to "
                      "game-performance %command% (Steam > game > Properties). It holds performance mode while the "
                      "game runs."),
                 buttons("tb", [("copylo", "Copy launch option"), ("run", "Run selected tweaks", "primary")])]
        out.append(sec("CachyOS performance stack", rows,
                       desc="From your cachyos-on-omarchy guide, without the kernel and boot steps. Takes a snapshot "
                            "first if snapper is set up. Steps already done are skipped."))
        import folio as F
        st, detail = F.state()
        if st != "missing":
            acts = []
            if st in ("needed", "built"):
                acts = [act("folio", "Checking…" if self.folio_busy else
                            ("Apply the fix" if st == "needed" else "Rebuild"),
                            style="primary" if st == "needed" else None, enabled=not self.folio_busy)]
            out.append(sec("Folio: mount drives from the sidebar", [
                info("folio_st", {"needed": "Needs the fix", "ok": "Not needed", "built": "Fix in place"}[st], detail,
                     icon="drive-harddisk-symbolic", actions=acts)],
                desc="Folio before 0.8.5 only shows drives that are already mounted. This builds the newest Folio "
                     "release and installs it over Omarchy's package. A newer Omarchy package replaces it on a "
                     "normal update."))
        out.append(sec("Undo", [switch("repos", "Also remove the CachyOS repos", self.v("repos", False),
                                       "Goes back to Arch builds of every package (a big download, like the first run)"),
                                buttons("ub", [("undo", "Undo tweaks", "danger")])],
                       desc="Turns the scheduler, zram, zswap, shader cache, VRR and ananicy changes back. Installed "
                            "packages stay. Takes a snapshot first."))
        out.append(cursor_section())
        return out

    def on_run(self, *_):
        import tweaks as T
        det, _s, _w = O.detect()
        if det != O.OMARCHY and not self.v("sure", False):
            return res("Turn on “Run them anyway” first", reload=False)
        sel = {k for k, _t, _d in T.TWEAKS if self.v(f"tw:{k}", k in T.DEFAULT_ON)}
        if not sel:
            return res("Nothing ticked", reload=False)
        term = T.run(sel, T.SCHED_MODES[int(self.v("sched", 0))][0])
        return res(f"Running in {term}. Enter your password there." if term
                   else "No terminal found. Install kitty or foot.", reload=False)

    def on_copylo(self, *_):
        return res("Copied: game-performance %command%", reload=False, copy="game-performance %command%")

    def on_folio(self, *_):
        import folio as F
        self.folio_busy = True

        def done(tag):
            self.folio_busy = False
            t = F.run(tag)
            self.ctx.toast(f"Building Folio {tag} in {t}. Enter your password there." if t else "No terminal found")
            self.ctx.dirty(self.key)
        self.ctx.bg(F.latest_tag, done)
        return res()

    def on_undo(self, rid, v):
        repos = bool(self.v("repos", False))
        if v != "yes":
            return confirm("undo", "Undo the tweaks?", "Runs in a terminal and asks for your password once." +
                           ("\nThe CachyOS repos are removed too and packages go back to Arch builds." if repos else ""),
                           ok="Undo tweaks", danger=True, value="yes")
        import tweaks as T
        t = T.run_undo(repos)
        return res(f"Undoing in {t}" if t else "No terminal found", reload=False)

    def on_cursor(self, *_):
        import cursor as C
        term = C.apply(O.current())
        self.ctx.job()
        return res(f"Setting the cursor in {term}" if term else "No terminal found", reload=False)


# ================================================================ System
class System(Page):
    key = "system"

    def sections(self):
        import newpc
        import usbreplug as U
        from core import VERSION, load_config
        cfg = load_config()
        os_key = O.current(cfg)
        out = [sec("Set up this PC",
                   [check(f"np:{k}", t, self.v(f"np:{k}", True), s) for k, t, s in newpc.steps_for(os_key)]
                   + [buttons("npb", [("setup", "Set up this PC", "primary")])],
                   desc=f"Everything Hyprsidius installs for {O.LABELS[os_key]}, in the right order, in one terminal "
                        "with one password prompt. Steps already done are skipped.")]
        keys = [k for k, _l in U.METHODS]
        m = cfg.get("usb_replug_method", "auto")
        rows = [spin("u_secs", "Seconds unplugged", cfg.get("usb_replug_seconds", 3), 1, 10, 1, unit="s"),
                choice("u_method", "How", [l for _k, l in U.METHODS], keys.index(m) if m in keys else 0),
                switch("u_audio", "Refresh the audio afterwards", cfg.get("usb_replug_audio", True),
                       "Restarts WirePlumber so the dongle starts fresh, then moves apps (Discord too) back to it. "
                       "Volume and default devices are kept")]
        if not U.uhubctl_installed():
            rows.append(note("uhub", "uhubctl isn't installed", "Without it Hyprsidius can't cut a port's power, which "
                             "is the closest thing to pulling the plug. Resetting the controllers is used instead",
                             actions=[act("uhubget", "Install")] if U.uhubctl_script() else None))
        rows += [info("now", "Replug now", "No password" if U.helper_current() else "Asks for your password",
                      actions=[act("replug", "Replug USB", style="primary")]),
                 switch("u_login", "Replug after every login", U.autostart_on(),
                        "Runs once, a few seconds after you log in. Sets up a small helper so it needs no password "
                        "(asks once now)."),
                 entry("u_key", "Keyboard shortcut", cfg.get("usb_replug_key", ""), "Empty for none", apply="Set",
                       keys=True)]
        out.append(sec("Replug USB", rows, desc="Disconnects every USB device for a few seconds and connects them "
                                                "again, like pulling the plugs. Fixes a USB audio dongle that comes up "
                                                "quiet after a shutdown. Your keyboard and mouse stop for those "
                                                "seconds. Ports with a USB drive on them are skipped."))
        det, sure, why = O.detect()
        manual = self.v("manual", bool(cfg.get("os_override")))
        cur = O.current(cfg)
        sel = int(self.v("os", O.ORDER.index(cur))) if manual else O.ORDER.index(det)
        chosen = O.ORDER[sel] if manual else ""
        rows = [info("det", f"Detected: {O.LABELS[det]}", why + (" (best guess)" if sure != "sure" else ""),
                     icon="computer-symbolic"),
                switch("manual", "Choose it myself", manual, "Only if detection is wrong. Pages for the wrong setup "
                       "can change things your system doesn't use, or break them."),
                choice("os", "Setup", [O.LABELS[k] for k in O.ORDER], sel, enabled=manual)]
        if chosen and chosen != det:
            rows.append(note("osw", "Not what was detected", "Hyprsidius restarts with the pages for this setup.",
                             warn=True))
        rows.append(buttons("osb", [("osapply", "Apply and restart", "primary",
                                     (chosen or "") != (cfg.get("os_override") or ""))]))
        out.append(sec("Your setup", rows, desc="Hyprsidius shows only the pages that fit your OS and desktop."))
        if cur in O.KDE:
            from core import XDG_CONFIG, tray_alive
            auto_tray = XDG_CONFIG / "autostart" / "hyprsidius-tray.desktop"
            out.append(sec("Hyprsidius", [
                switch("ktray", "Tray icon", bool(tray_alive()) or auto_tray.exists(),
                       "In the system tray, and started when you log in"),
                info("ver", f"Version {VERSION}", "Your settings are kept when you update",
                     actions=[act("updates", "Check for updates")])]))
        return out

    def _save(self, **kw):
        from core import load_config, save_config
        c = load_config()
        c.update(kw)
        save_config(c)
        return c

    def on_setup(self, *_):
        import newpc
        from core import load_config
        cfg = load_config()
        os_key = O.current(cfg)
        keys = {k for k, _t, _s in newpc.steps_for(os_key) if self.v(f"np:{k}", True)}
        if not keys:
            return res("Nothing ticked", reload=False)
        if O.overridden(cfg):
            return res(f"Pages are set to {O.LABELS[os_key]} by hand. Switch back to the detected setup first",
                       reload=False)
        t = newpc.run(os_key, keys)
        self.ctx.job()
        return res(f"Setting up in {t}. Enter your password there." if t else "No terminal found", reload=False)

    def on_u_secs(self, _rid, v):
        self._save(usb_replug_seconds=int(v))
        return res(reload=False)

    def on_u_method(self, _rid, v):
        import usbreplug as U
        self._save(usb_replug_method=[k for k, _l in U.METHODS][int(v)])
        return res(reload=False)

    def on_u_audio(self, _rid, v):
        self._save(usb_replug_audio=bool(v))
        return res(reload=False)

    def on_uhubget(self, *_):
        import usbreplug as U
        from core import run_in_terminal
        t = run_in_terminal(f"{U.uhubctl_script()}; echo; read -r -p 'Press Enter to close. ' _")
        self.ctx.job()
        return res(f"Installing in {t}" if t else "No terminal found", reload=False)

    def on_replug(self, *_):
        import usbreplug as U
        from core import load_config
        c = load_config()
        _ok, msg = U.replug(int(c.get("usb_replug_seconds", 3)), c.get("usb_replug_method", "auto"),
                            c.get("usb_replug_audio", True))
        return res(msg, reload=False)

    def on_u_login(self, _rid, v):
        import usbreplug as U
        from core import load_config
        on = bool(v)
        ok, msg = U.set_auto(on, int(load_config().get("usb_replug_seconds", 3)))
        c = self._save(usb_replug_login=on and ok)
        if O.current(c) in O.HYPRLAND:  # plain Hyprland doesn't run autostart entries; the rules file does it
            from core import RULES_FILE, sync_rules
            if RULES_FILE.exists():
                sync_rules(c)
        return res(msg)

    def on_u_key(self, _rid, v):
        import usbreplug as U
        k = " + ".join(p.strip().upper() for p in str(v).split("+") if p.strip())
        c = self._save(usb_replug_key=k)
        if O.current(c) in O.HYPRLAND:
            from core import RULES_FILE, sync_rules
            if RULES_FILE.exists():
                sync_rules(c)
                return res(f"Replug USB on {k}" if k else "Shortcut removed")
            return res("Saved. Turn on Hyprland integration in Settings for it to work")
        U.set_kde_shortcut(k or None)
        return res((f"Replug USB on {U.kde_key(k)}" if k else "Shortcut removed") + ". Active after your next login")

    def on_osapply(self, *_):
        from core import load_config
        cfg = load_config()
        manual = self.v("manual", bool(cfg.get("os_override")))
        self._save(os_override=O.ORDER[int(self.v("os", O.ORDER.index(O.current(cfg))))] if manual else "")
        return res(reload=False, relaunch=True)

    def on_ktray(self, _rid, v):
        from core import XDG_CONFIG, start_tray, stop_tray
        on = bool(v)
        self._save(tray=on)
        auto_tray = XDG_CONFIG / "autostart" / "hyprsidius-tray.desktop"
        if on:
            auto_tray.parent.mkdir(parents=True, exist_ok=True)
            auto_tray.write_text("[Desktop Entry]\nType=Application\nName=Hyprsidius tray\n"
                                 f"Exec={Path.home() / '.local/bin/hyprsidius'} --tray\nIcon=dev.ptdev.Hyprsidius\n"
                                 "NoDisplay=true\nX-GNOME-Autostart-enabled=true\n")
            start_tray()
        else:
            auto_tray.unlink(missing_ok=True)
            stop_tray()
        return res()

    def on_updates(self, *_):
        self.ctx.check_updates(False)
        return res(reload=False)


# ================================================================ Settings
class Settings(Page):
    key = "settings"
    live = 3  # the service and tray switches follow what's running

    def __init__(self, ctx):
        super().__init__(ctx)
        self.tray_cmd = None  # index being edited, or "new"

    def sections(self):
        from core import (BACKUP_DIR, CONFIG_FILE, LUA_CONF, TRAY_STYLES, VERSION, conf_file, has_autostart,
                          has_rules_include, load_config, pid_alive, tray_alive, tray_icon, tray_style)
        cfg = load_config()
        running = bool(pid_alive())
        styles = [k for k, _ in TRAY_STYLES]
        icons_dir = Path(__file__).resolve().parent.parent / "icons"

        def ticon(st):
            png = icons_dir / "tray" / f"{tray_icon(st)}-32.png"
            return str(png if png.exists() else icons_dir / f"{tray_icon(st)}.svg")
        tray_on = bool(tray_alive()) or bool(cfg["tray"])
        out = [sec("Service", [
            switch("svc", "Background service", running, "Running · applies layouts when apps float, move workspace "
                   "or open" if running else "Stopped · applies layouts when apps float, move workspace or open"),
            switch("auto", "Start with Hyprland", has_autostart(), f"Adds a startup line to {tilde(conf_file())}"),
            switch("native", "Hyprland integration", has_rules_include(),
                   "Needed for instant placement, shortcuts, borders and monitor settings. Adds one line to "
                   "~/.config/hypr/hyprland.lua" if LUA_CONF.exists() else "Needs a Lua config (Hyprland 0.55+)",
                   enabled=LUA_CONF.exists()),
            switch("float", "Open Hyprsidius as a floating window", cfg.get("float_self", True),
                   "Centred and floating above your other windows, like Noctalia's settings"),
            switch("tray", "Tray icon", tray_on),
            dict(choice("tstyle", "Tray icon style", [l for _, l in TRAY_STYLES],
                        styles.index(tray_style(cfg.get("tray_style"))), enabled=tray_on),
                 icons=[ticon(s) for s in styles], icon=ticon(tray_style(cfg.get("tray_style"))))])]
        out.append(self.tray_commands(cfg))
        b = cfg["binds"]
        out.append(sec("Shortcuts", [
            entry("b_save", "Save focused window layout", self.v("b_save", b["save_active"]), "None", keys=True),
            entry("b_apply", "Restore focused window layout", self.v("b_apply", b["apply_active"]), "None", keys=True),
            entry("b_scene", "Save current workspace as a scene", self.v("b_scene", b["scene_save"]), "None",
                  keys=True)],
            desc="Press Record and a combination, or type one like SUPER + ALT + S. Leave a field empty to turn that "
                 "shortcut off.", actions=[act("bsave", "Save", style="primary")]))
        out.append(sec("Back up and restore", [buttons("bk", [("import", "Import…"), ("export", "Export…", "primary")])],
                       desc="Export everything Hyprsidius manages (window rules, scenes, monitors, workspaces, "
                            "keybinds, looks, power, mouse) plus your default apps to one file, then import it on "
                            "another setup. Importing keeps a backup of what it replaces."))
        n = len(list(BACKUP_DIR.glob("sizes-*.json"))) if BACKUP_DIR.exists() else 0
        out.append(sec("About", [
            info("about", "Hyprsidius", f"Version {VERSION} · github.com/asidius/hyprsidius",
                 icon="dev.ptdev.Hyprsidius", actions=[act("updates", "Check for updates")]),
            info("file", "Settings file", tilde(CONFIG_FILE)),
            info("backups", "Settings backups", f"{n} kept in {tilde(BACKUP_DIR)}, made before every upgrade")]))
        return out

    def tray_commands(self, cfg):
        cmds = cfg.get("tray_commands", [])
        rows = []
        for i, c in enumerate(cmds):
            if self.tray_cmd == i:
                rows += self.tray_editor(c, i)
                continue
            rows.append(info(f"tc:{i}", c.get("name") or c["command"],
                             c["command"] + ("  · in a terminal" if c.get("terminal", True) else ""), mono=True,
                             actions=[act(f"tcedit:{i}", icon="document-edit-symbolic", tip="Edit"),
                                      act(f"tcdel:{i}", icon="user-trash-symbolic", tip="Remove")]))
        if self.tray_cmd == "new":
            rows += self.tray_editor({"name": "", "command": "", "terminal": True}, "new")
        if not rows:
            rows.append(info("tcnone", "No commands yet"))
        return sec("Tray menu commands", rows, desc="Your own commands at the top of the tray icon's right-click "
                                                    "menu. Commands that use sudo or print output should run in a "
                                                    "terminal.", actions=[act("tcadd", "Add", style="primary")])

    def tray_editor(self, c, i):
        return [dict(r, indent=1) for r in (
            entry("tc_name", "Menu label", self.v("tc_name", c.get("name", ""))),
            entry("tc_cmd", "Command", self.v("tc_cmd", c.get("command", ""))),
            switch("tc_term", "Run in a terminal", self.v("tc_term", c.get("terminal", True)),
                   "Needed for sudo password prompts"),
            buttons("tcb", [("tccancel", "Cancel"), ("tcsave", "Save", "primary")]))]

    # ---- switches
    def on_svc(self, _rid, v):
        from core import start_daemon, stop_daemon
        start_daemon() if v else stop_daemon()
        self.ctx.later(700, lambda: self.ctx.dirty(self.key))
        return res(reload=False)

    def on_auto(self, _rid, v):
        from core import conf_file, set_autostart
        try:
            set_autostart(bool(v))
            return res("Starts with Hyprland" if v else "Won't start with Hyprland")
        except OSError as e:
            return res(f"Could not edit {conf_file().name}: {e.strerror}")

    def on_native(self, _rid, v):
        from core import load_config, save_config, set_rules_include
        try:
            set_rules_include(bool(v))
            c = load_config()
            c["integration_off"] = not v
            save_config(c)
            return res("Hyprland integration on" if v else "Hyprland integration off")
        except OSError as e:
            return res(f"Could not edit hyprland.lua: {e.strerror}")

    def on_float(self, _rid, v):
        from core import LUA_CONF, has_rules_include, load_config, save_config, sync_rules
        c = load_config()
        c["float_self"] = bool(v)
        save_config(c)
        if LUA_CONF.exists() and has_rules_include():
            sync_rules(c)
        return res("Applies the next time Hyprsidius opens")

    def on_tray(self, _rid, v):
        from core import load_config, save_config, start_tray, stop_tray, tray_available
        if v and not tray_available():
            return res("Your bar isn't showing a tray. Add Noctalia's Tray widget to the bar, then try again.")
        c = load_config()
        c["tray"] = bool(v)
        save_config(c)
        start_tray() if v else stop_tray()
        return res()

    def on_tstyle(self, _rid, v):
        from core import TRAY_STYLES, load_config, save_config
        c = load_config()
        c["tray_style"] = TRAY_STYLES[int(v)][0]
        save_config(c)  # the tray picks this up within a couple of seconds
        return res()

    # ---- tray commands
    def _tc_reset(self):
        self.tray_cmd = None
        for k in ("tc_name", "tc_cmd", "tc_term"):
            self.d.pop(k, None)

    def on_tcadd(self, *_):
        self._tc_reset()
        self.tray_cmd = "new"
        return res()

    def on_tcedit(self, rid, _v):
        self._tc_reset()
        self.tray_cmd = int(rid.split(":")[1])
        return res()

    def on_tccancel(self, *_):
        self._tc_reset()
        return res()

    def on_tcsave(self, *_):
        from core import load_config, save_config
        c = load_config()
        i = self.tray_cmd
        cur = c["tray_commands"][i] if isinstance(i, int) else {"name": "", "command": "", "terminal": True}
        item = {"name": str(self.v("tc_name", cur.get("name", ""))).strip(),
                "command": str(self.v("tc_cmd", cur.get("command", ""))).strip(),
                "terminal": bool(self.v("tc_term", cur.get("terminal", True)))}
        if not item["command"]:
            return res("Enter a command", reload=False)
        if isinstance(i, int):
            c["tray_commands"][i] = item
        else:
            c["tray_commands"].append(item)
        save_config(c)
        self._tc_reset()
        return res("Saved to the tray menu")

    def on_tcdel(self, rid, _v):
        from core import load_config, save_config
        c = load_config()
        del c["tray_commands"][int(rid.split(":")[1])]
        save_config(c)
        self._tc_reset()
        return res("Removed from the tray menu")

    # ---- shortcuts, backup, updates
    def on_bsave(self, *_):
        from core import load_config
        c = load_config()
        b = c["binds"]
        c["binds"] = {"save_active": str(self.v("b_save", b["save_active"])).strip(),
                      "apply_active": str(self.v("b_apply", b["apply_active"])).strip(),
                      "scene_save": str(self.v("b_scene", b["scene_save"])).strip()}
        for k in ("b_save", "b_apply", "b_scene"):
            self.d.pop(k, None)
        return res(commit(c, "Shortcuts saved"))

    def on_b_save(self, rid, v):
        self.d[rid] = v
        return res(reload=False)

    on_b_apply = on_b_scene = on_tc_name = on_tc_cmd = on_b_save

    def on_export(self, rid, v):
        if not isinstance(v, str) or not v:
            import datetime
            return pick("export", "Export Hyprsidius settings", ["Hyprsidius settings (*.json)"], save=True,
                        name=f"hyprsidius-settings-{datetime.date.today()}.json")
        from core import export_bundle
        try:
            export_bundle(v)
            return res(f"Exported to {Path(v).name}", reload=False)
        except OSError as e:
            return res(f"Couldn't export: {e.strerror}", reload=False)

    def on_import(self, rid, v):
        if not isinstance(v, str) or not v:
            return pick("import", "Import Hyprsidius settings", ["Hyprsidius settings (*.json)"])
        from core import import_bundle, load_config
        try:
            s = import_bundle(v)
        except (OSError, ValueError) as e:
            return res(f"Couldn't import: {getattr(e, 'strerror', None) or e}", reload=False)
        commit(load_config())
        msg = (f"Imported {s['rules']} window rules, {s['scenes']} scenes, {s['keybinds']} keybinds and "
               f"{s['defaults']} default apps")
        if s["skipped_apps"]:
            msg += f" · not installed here: {', '.join(x.removesuffix('.desktop') for x in s['skipped_apps'][:4])}"
        self.ctx.dirty(None)
        return res(msg)

    def on_updates(self, *_):
        self.ctx.check_updates(False)
        return res(reload=False)


# ================================================================ Noir Glass (KDE)
class NoirGlass(Page):
    key = "noirglass"

    def sections(self):
        import kde as K
        from core import load_config
        cur = O.current()
        ed = "Bazzite" if cur == O.BAZZITE else "CachyOS KDE"
        inst = K.noirglass_installed()
        ver = K.theme_version(K.theme_dir(cur))
        imported = K.USER_THEMES in K.theme_dir(cur).parents
        rows = [info("st", "Installed" if inst else "Not installed", "Log out and back in after installing or removing it",
                     icon="color-select-symbolic|preferences-desktop-appearance-symbolic")]
        if cur == O.BAZZITE:
            rows.append(note("bz", "Bazzite takes two runs", "System packages are layered with rpm-ostree. Install, "
                             "reboot, then press Install again: the second run switches the blur and corner effects on."))
        rows += [switch("panels", "Set up the panels", self.v("panels", True),
                        "Top bar and floating dock. Off keeps your panels and widgets"),
                 switch("lock", "Noir Glass lock screen", self.v("lock", True),
                        "Smooth blurred lock screen. Off keeps KDE's own"),
                 switch("login", "Theme the login screen", self.v("login", True), "Asks for your password in the terminal"),
                 switch("pkgs", "Install the packages it needs", self.v("pkgs", True),
                        "Kvantum, kitty, the KWin effects, fonts, cursor" + (" (rpm-ostree + Homebrew)" if cur == O.BAZZITE
                                                                            else " (pacman + AUR)")),
                 info("ver", "Theme version", f"{ver}, loaded from your zip" if imported else
                      f"{ver}, bundled with Hyprsidius. Load a newer zip when you have one",
                      actions=[act("zip", "Load zip…")] + [act("bundled", "Use bundled")] * imported),
                 buttons("b", ([("remove", "Remove")] if inst else []) +
                         [("install", "Reinstall" if inst else "Install", "primary")])]
        out = [sec(f"Noir Glass {ver} · {ed} edition", rows,
                   desc="Monochrome frosted-glass rice for KDE Plasma 6: colours, Kvantum style, frosted titlebars, "
                        "Better Blur DX, rounded corners with outlines, panels, lock and login screen, kitty, fish, "
                        "Starship, fastfetch.")]
        b = {**K.borders_current(), **{k[3:]: v for k, v in self.d.items() if k.startswith("bd_")}}
        out.append(sec("Window borders", [
            colour("bd_active_color", "Focused window colour", b["active_color"], alpha=False),
            spin("bd_active_width", "Focused window thickness", b["active_width"], 0, 8, 1, unit="px"),
            spin("bd_active_alpha", "Focused window opacity", b["active_alpha"], 0, 255, 1,
                 subtitle="0 hidden, 255 solid"),
            colour("bd_inactive_color", "Other windows colour", b["inactive_color"], alpha=False),
            spin("bd_inactive_width", "Other windows thickness", b["inactive_width"], 0, 8, 1, unit="px"),
            spin("bd_inactive_alpha", "Other windows opacity", b["inactive_alpha"], 0, 255, 1),
            spin("bd_radius", "Corner radius", b["radius"], 0, 30, 1, unit="px"),
            switch("follow", "Colours follow the wallpaper",
                   bool(load_config().get("kde_borders", {}).get("follow_wallpaper")),
                   "Takes the outline colours from your desktop wallpaper, and again every time you change it"),
            buttons("bb", [("bdef", "Noir Glass defaults"), ("bwall", "Use wallpaper colours"),
                           ("bapply", "Apply", "primary")])],
            desc="The outline drawn by the Rounded Corners effect that Noir Glass uses."))
        return out

    def _values(self):
        import kde as K
        from core import load_config
        b = {**K.borders_current(), **{k[3:]: v for k, v in self.d.items() if k.startswith("bd_")}}
        out = {k: (str(b[k])[:7] if k.endswith("color") else int(b[k])) for k in
               ("active_color", "active_alpha", "active_width", "inactive_color", "inactive_alpha", "inactive_width",
                "radius")}
        out["follow_wallpaper"] = bool(load_config().get("kde_borders", {}).get("follow_wallpaper"))
        return out

    def on_install(self, *_):
        import kde as K
        t = K.install_noirglass(O.current(), self.v("panels", True), self.v("lock", True), self.v("login", True),
                                self.v("pkgs", True))
        self.ctx.job()
        return res(f"Installing in {t}" if t else "No terminal found", reload=False)

    def on_remove(self, *_):
        import kde as K
        t = K.uninstall_noirglass(O.current())
        self.ctx.job()
        return res(f"Removing in {t}" if t else "No terminal found", reload=False)

    def on_zip(self, rid, v):
        if not isinstance(v, str) or not v:
            return pick("zip", "Choose a Noir Glass zip", ["Zip files (*.zip)"])
        import kde as K
        _ok, msg = K.import_zip(v, O.current())
        return res(msg)

    def on_bundled(self, *_):
        import kde as K
        K.drop_import(O.current())
        return res("Back to the bundled version")

    def on_bapply(self, *_):
        import kde as K
        _ok, msg = K.apply_borders(self._values())
        for k in [k for k in self.d if k.startswith("bd_")]:
            self.d.pop(k)
        return res(msg)

    def on_bwall(self, *_):
        import kde as K
        v = K.borders_from_wallpaper(self._values())
        if not v:
            return res("Couldn't read the wallpaper's colours", reload=False)
        self.d["bd_active_color"], self.d["bd_inactive_color"] = v["active_color"], v["inactive_color"]
        return res("Colours taken from the wallpaper. Press Apply to use them")

    def on_bdef(self, *_):
        import kde as K
        for k, v in K.BORDER_DEFAULTS.items():
            if k != "follow_wallpaper":
                self.d["bd_" + k] = v
        return res()

    def on_follow(self, _rid, v):
        import kde as K
        _ok, msg = K.set_follow_wallpaper(bool(v))
        for k in ("bd_active_color", "bd_inactive_color"):
            self.d.pop(k, None)
        return res(msg)


# ================================================================ Omarchy bar (CachyOS Hyprland)
class OmarchyShell(Page):
    key = "omarchyshell"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.busy = False

    def sections(self):
        import omarchyshell as S
        inst, on = S.installed(), S.active()
        noct = S.noctalia_packages()
        tag = S.installed_tag()
        names = S.themes()
        cur = S.theme_name()
        self._names = names
        st = ("In use" if on and S.shell_running() else ("Switched on, not running" if on else
                                                         ("Downloaded, not in use" if inst else "Not installed")))
        if on:
            bar = [("off", "Back to Noctalia" if noct else "Turn off"), ("install", "Update", None, not self.busy)]
        else:
            bar = [("switch", "Install and switch" if not inst else "Switch to Omarchy's bar", "primary", not self.busy)]
        if inst:
            bar.append(("uninstall", "Remove", "danger"))
        out = [sec("Omarchy's bar and launcher", [
            info("st", st, (f"Omarchy {tag}" if tag else "") + (f" · theme {cur}" if cur else ""),
                 icon="view-app-grid-symbolic", busy=self.busy),
            choice("theme", "Theme", names or ["None"], self.v("theme", names.index(cur) if cur in names else 0),
                   "Colours for the bar and menus; your wallpaper stays"),
            buttons("b", bar)],
            desc="Omarchy's shell in place of Noctalia: the bar, app launcher, Omarchy menu, notifications, OSD, "
                 "lock screen and background. Downloaded from Omarchy's GitHub releases; Quickshell from Omarchy's "
                 "package repo. Switching back to Noctalia puts everything as it was.")]
        out.append(sec("Keys", [info(f"k{i}", desc, key, mono=True) for i, (key, desc, _c) in enumerate(S.BINDS)],
                       desc="Your own keybinds in Hyprsidius still win over these."))
        lines = S.noctalia_start_lines()
        acts = [act("noctrm", "Uninstall Noctalia", style="danger")] if noct and on else None
        rows = [info("noct", "Installed" if noct else "Not installed",
                     ", ".join(noct) + (" · running" if S.noctalia_running() else "")
                     + (f" · {len(lines)} start line(s) in your Hyprland config" if lines else ""),
                     badge="Switch first" if noct and not on else None, actions=acts)]
        if on:
            rows.append(note("idle", "Lock and screen-off times", "Omarchy's shell locks the screen now; the Power "
                             "page's times are Noctalia's and don't apply while this is on."))
        out.append(sec("Noctalia", rows))
        return out

    def _pick(self):
        import omarchyshell as S
        names = self._names
        cur = S.theme_name()
        return names[int(self.v("theme", names.index(cur) if cur in names else 0))] if names else ""

    def on_theme(self, rid, v):
        import omarchyshell as S
        self.d[rid] = v
        if S.active() and self._pick() != S.theme_name():
            return res("Theme set" if S.set_theme(self._pick()) else "Couldn't set that theme")
        return res()

    def on_install(self, *_):
        import omarchyshell as S
        theme = self._pick()
        self.busy = True

        def done(t):
            self.busy = False
            ok = S.install(t, theme)
            self.ctx.job()
            self.ctx.toast(f"Installing Omarchy {t}'s shell in a terminal" if ok else "No terminal found")
            self.ctx.dirty(self.key)
        self.ctx.bg(S.latest_tag, done)
        return res("Checking Omarchy's latest release…")

    def on_switch(self, rid, v):
        if v != "yes":
            return confirm("switch", "Switch to Omarchy's bar?",
                           "Noctalia's start lines in your Hyprland config are commented out (marked, and a copy of "
                           "each file is kept) and Noctalia stops. Omarchy's shell keys take over SUPER+SPACE, "
                           "SUPER+ESCAPE, SUPER+K and others.", ok="Switch", value="yes")
        return self.on_install()

    def on_off(self, *_):
        import omarchyshell as S
        return res(S.switch_off()[1])

    def on_uninstall(self, rid, v):
        if v != "yes":
            return confirm("uninstall", "Remove Omarchy's shell?", "Switches back to Noctalia (if installed) and "
                           "deletes the downloaded Omarchy files. Quickshell and the [omarchy] repo line in "
                           "pacman.conf stay.", ok="Remove", danger=True, value="yes")
        import omarchyshell as S
        return res(S.uninstall()[1])

    def on_noctrm(self, rid, v):
        import omarchyshell as S
        if v != "yes":
            return confirm("noctrm", "Uninstall Noctalia?", "Removes " + ", ".join(S.noctalia_packages()) +
                           " with pacman. Its config files in ~/.config/noctalia stay. You can't switch back to it "
                           "afterwards without reinstalling.", ok="Uninstall", danger=True, value="yes")
        ok = S.remove_noctalia()
        self.ctx.job()
        return res("Removing in a terminal" if ok else "No terminal found", reload=False)
