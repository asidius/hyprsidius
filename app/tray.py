"""Tray icon (GTK3 + Ayatana AppIndicator; runs as its own process)."""

import os
import signal
import sys

from core import (CONFIG_FILE, TRAY_PID_FILE, active_profile, load_config, pid_alive, save_config,
                  spawn, start_daemon, stop_daemon, tray_alive)


def run_tray():
    if tray_alive():
        return
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AI
    from gi.repository import GLib, Gtk

    TRAY_PID_FILE.write_text(str(os.getpid()))
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *_: (Gtk.main_quit(), False)[1])

    from core import APP_DIR
    def icon_name(cfg):
        return {"dark": "hyprsidius-tray-dark", "colour": "hyprsidius"}.get(cfg.get("tray_style"),
                                                                           "hyprsidius-tray-light")
    ind = AI.Indicator.new_with_path("hyprsidius", icon_name(load_config()),
                                     AI.IndicatorCategory.APPLICATION_STATUS, str(APP_DIR / "icons"))
    ind.set_title("Hyprsidius")
    ind.set_status(AI.IndicatorStatus.ACTIVE)
    seen = {"key": None}

    def item(menu, label, cb=None, check=None):
        if check is None:
            mi = Gtk.MenuItem(label=label)
        else:
            mi = Gtk.CheckMenuItem(label=label)
            mi.set_active(check)
        if cb:
            mi.connect("activate", lambda *_: cb())
        menu.append(mi)
        return mi

    def submenu(menu, label):
        mi = Gtk.MenuItem(label=label)
        sub = Gtk.Menu()
        mi.set_submenu(sub)
        menu.append(mi)
        return sub

    def set_override(name):
        cfg = load_config()
        cfg["profile_override"] = name
        save_config(cfg)
        spawn("--profile", name or "auto")

    def toggle_service():
        stop_daemon() if pid_alive() else start_daemon()
        GLib.timeout_add(700, lambda: build(force=True) or False)

    def hide():
        cfg = load_config()
        cfg["tray"] = False
        save_config(cfg)
        Gtk.main_quit()

    def build(force=False):
        cfg = load_config()
        running = bool(pid_alive())
        key = (CONFIG_FILE.stat().st_mtime if CONFIG_FILE.exists() else 0, running)
        if key == seen["key"] and not force:
            return True
        seen["key"] = key
        ind.set_icon_full(icon_name(cfg), "Hyprsidius")
        menu = Gtk.Menu()
        item(menu, "Open Hyprsidius", lambda: spawn())
        menu.append(Gtk.SeparatorMenuItem())
        item(menu, "Save focused window layout", lambda: spawn("--save-active"))
        item(menu, "Restore focused window layout", lambda: spawn("--apply-active"))
        sub = submenu(menu, "Scenes")
        for name in sorted(cfg["scenes"]):
            item(sub, f"Restore “{name}”", lambda n=name: spawn("--scene-restore", n))
        if cfg["scenes"]:
            sub.append(Gtk.SeparatorMenuItem())
        item(sub, "Save current workspace", lambda: spawn("--scene-save-current"))
        sub = submenu(menu, f"Profile: {active_profile(cfg) or 'none'}")
        item(sub, "Automatic", lambda: set_override(""), check=not cfg["profile_override"])
        for name in sorted(cfg["profiles"]):
            item(sub, name, lambda n=name: set_override(n), check=cfg["profile_override"] == name)
        menu.append(Gtk.SeparatorMenuItem())
        item(menu, "Background service", toggle_service, check=running)
        item(menu, "Hide tray icon", hide)
        menu.show_all()
        ind.set_menu(menu)
        return True

    build()
    GLib.timeout_add_seconds(2, build)
    try:
        Gtk.main()
    finally:
        try:
            if TRAY_PID_FILE.read_text() == str(os.getpid()):
                TRAY_PID_FILE.unlink()
        except OSError:
            pass
