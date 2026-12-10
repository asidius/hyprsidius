#!/usr/bin/env python3
"""Hyprsidius (hyprsidius) - per-app floating layouts, scenes, profiles,
borders and monitor settings for Hyprland.

  hyprsidius                        open the app
  hyprsidius --daemon               background service
  hyprsidius --tray                 tray icon
  hyprsidius --save-active          save the focused window's size and position
  hyprsidius --apply-active         restore the focused window's saved layout
  hyprsidius --scene-save NAME [WS] save floating windows on a workspace as a scene
  hyprsidius --scene-save-current   save the current workspace as a scene
  hyprsidius --scene-restore NAME   restore a scene
  hyprsidius --profile NAME|auto    force a layout profile, or go back to automatic
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main(argv):
    if not argv:
        from gui import run_gui
        return run_gui()
    cmd, args = argv[0], argv[1:]
    if cmd == "--qt":  # the new look (preview while pages move over)
        from qt.app import run
        return run([sys.argv[0]])
    if cmd == "--gtk":  # the classic window, optionally on one page: --gtk --page <key>
        import gui
        if len(args) >= 2 and args[0] == "--page":
            gui.START_PAGE = args[1]
        return gui.run_gui()
    if cmd == "--daemon":
        from daemon import run_daemon
        return run_daemon()
    if cmd == "--kde-borders-sync":  # run by the systemd path unit when the KDE wallpaper changes
        import kde
        import terminal
        from core import load_config
        cfg = load_config()
        ok, msg = kde.sync_from_wallpaper() if cfg.get("kde_borders", {}).get("follow_wallpaper") else (True, "")
        if cfg.get("term_colours"):
            ok2, msg2 = terminal.sync_colours()
            ok, msg = ok and ok2, f"{msg} {msg2}".strip()
        print(msg)
        return 0 if ok else 1
    if cmd == "--term-colours-sync":
        ok, msg = __import__("terminal").sync_colours()
        print(msg)
        return 0 if ok else 1
    if cmd == "--myterm-fixup":  # after "My terminal setup" copies its files
        __import__("myterm").fixup()
        return 0
    if cmd == "--mangohud-conf":
        ok, msg = __import__("core").write_mangohud_conf()
        print(msg)
        return 0 if ok else 1
    if cmd == "--usb-replug-login":  # autostart: wait a moment, then replug once
        import time
        import usbreplug
        time.sleep(int(args[0]) if args else 6)
        import core
        usbreplug.replug(int(core.load_config().get("usb_replug_seconds", 3)))
        return 0
    if cmd == "--usb-replug":
        import core
        import usbreplug
        ok, msg = usbreplug.replug(int(args[0]) if args else int(core.load_config().get("usb_replug_seconds", 3)))
        print(msg)
        return 0 if ok else 1
    if cmd == "--tray":
        from tray import run_tray
        return run_tray()
    if cmd == "--post-install":
        return post_install()
    if cmd == "--place-workspaces":
        import time
        import core
        if "--login" in args:
            time.sleep(1)  # let monitors and the bar settle
        core.place_workspaces(login="--login" in args)
        if "--login" in args:  # apps started at login can land on a stray workspace; sweep for a while
            for _ in range(60):
                time.sleep(1)
                core.tidy_workspaces()
        return
    if cmd == "--x11-primary":
        import time
        import core
        time.sleep(2)  # XWayland starts on demand; give it a moment at login
        return core.set_x11_primary()
    if cmd == "--tray-on":
        import core
        if not core.tray_available():
            return print("!! The tray still can't start. Send this to Claude.")
        cfg = core.load_config()
        cfg["tray"] = True
        core.save_config(cfg)
        core.start_tray()
        return print(":: Tray icon is on")
    if cmd == "--ensure-terminal-list":
        import core
        ok = core.ensure_terminal_list()
        print(":: Terminal for apps that open one: " + ((core.XDG_CONFIG / "xdg-terminals.list").read_text().split()[0]
                                                        if ok else "none found"))
        return 0 if ok else 1
    if cmd == "--post-app":
        import core
        core.sync_rules(core.load_config())  # add or drop app startup lines
        return None
    if cmd == "--post-theme":
        import core
        if core.LUA_CONF.exists() and core.has_rules_include():
            core.set_rules_include(True)  # keep Hyprsidius last so its borders and rules still win
        core.fix_noctalia_legacy()
        fix_theme_gtk4()
        fix_theme_gtk4_blur()
        return print("Hyprsidius settings re-applied on top of the theme")
    import actions
    if cmd == "--omarchy-shell-on":  # the install script's last step
        ok, msg = __import__("omarchyshell").switch_on(args[0] if args else None)
        print(msg)
        return 0 if ok else 1
    if cmd == "--rules":  # rewrite Hyprsidius's rules file from the saved settings and reload if it changed
        from core import load_config, active_profile, write_rules, reload_hyprland
        c = load_config()
        if write_rules(c, active_profile(c)):
            reload_hyprland()
        return 0
    if cmd == "--save-active":
        return actions.save_active()
    if cmd == "--apply-active":
        return actions.apply_active()
    if cmd == "--scene-save" and args:
        n = actions.scene_save(args[0], args[1] if len(args) > 1 else None)
        return print(f"Saved {n} windows")
    if cmd == "--scene-save-current":
        return actions.scene_save_current()
    if cmd == "--scene-restore" and args:
        return actions.scene_restore(args[0])
    if cmd == "--profile" and args:
        return actions.set_profile(args[0])
    print(__doc__)
    return 1


def post_install():
    """Point startup lines and generated rules at this install (and carry over the old
    Float Sizes / hypr-floatsize setup), then restart the service."""
    import os
    import signal
    import time
    import core
    was_running = bool(core.pid_alive()) or bool(core.pid_alive(core.OLD_PID_FILE))
    had_tray = bool(core.pid_alive(core.OLD_TRAY_PID_FILE, b"--tray")) or bool(core.tray_alive())
    for pf, mk in ((core.OLD_PID_FILE, b"--daemon"), (core.PID_FILE, b"--daemon"),
                   (core.OLD_TRAY_PID_FILE, b"--tray"), (core.TRAY_PID_FILE, b"--tray")):
        pid = core.pid_alive(pf, mk)
        if pid:
            os.kill(pid, signal.SIGTERM)
    core.load_config()  # copies settings from the old name if needed
    core.backup_config(f"before-{core.VERSION}")  # a copy of your settings from before this upgrade
    cfg = core.load_config()  # migrates the format if this version changed it (old copy kept in backups/)
    core.save_config(cfg)
    if core.has_autostart():
        core.set_autostart(True)
    if core.LUA_CONF.exists() and (core.has_rules_include() or core.has_rules_include(old=True)):
        core.set_rules_include(True)  # swaps the old require line for the new one
        core.OLD_RULES_FILE.unlink(missing_ok=True)
    if core.RULES_FILE.exists():
        core.sync_rules(cfg)  # rewrite the generated config so fixes in this version take effect now
    time.sleep(0.5)
    if (was_running or core.has_autostart()) and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        core.start_daemon()  # starts the tray too if it's turned on
    elif had_tray:
        core.start_tray()
    fix_theme_gtk4()
    fix_theme_gtk4_blur()
    fixed = core.fix_noctalia_legacy()
    if fixed:
        print("Updated old Noctalia settings in:", ", ".join(fixed))
    print("Hyprsidius", core.VERSION, "installed")


def fix_theme_gtk4():
    """Noir Glass's GTK 4 file predates libadwaita's CSS variables; add them so libadwaita apps go glassy too.
    Only touches the file the theme installed, and keeps a copy first."""
    import shutil
    from pathlib import Path
    import core
    f = core.XDG_CONFIG / "gtk-4.0" / "gtk.css"
    src = core.THEMES_DIR / "noirglass-hyprland" / "apps" / "gtk" / "gtk4.css"
    try:
        text = f.read_text()
    except OSError:
        return
    if "Noir Glass translucency" not in text or "--window-bg-color" in text or not src.exists():
        return
    block = src.read_text().split("/* libadwaita 1.6+", 1)
    if len(block) < 2:
        return
    shutil.copy2(f, f.with_name("gtk.css.pre-hyprsidius"))
    f.write_text(text.rstrip("\n") + "\n\n/* libadwaita 1.6+" + block[1])


GTK4_BLUR = """
/* GTK 4.24+ tells the compositor where to blur. Without a backdrop blur here it says "nowhere",
   and Hyprland skips blur for every GTK 4 app (gThumb, Nautilus, ...). */
window.background, window.dialog { backdrop-filter: blur(20px); }
"""


def fix_theme_gtk4_blur():
    """Ask GTK 4 apps for blur behind their windows (Noir Glass's GTK 4 file only)."""
    import core
    f = core.XDG_CONFIG / "gtk-4.0" / "gtk.css"
    try:
        text = f.read_text()
    except OSError:
        return
    if "Noir Glass translucency" in text and "backdrop-filter" not in text:
        f.write_text(text.rstrip("\n") + "\n" + GTK4_BLUR)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
