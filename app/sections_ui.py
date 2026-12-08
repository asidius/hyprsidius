"""Pages that depend on the setup: Tweaks, System (all), Noir Glass and Apps (KDE)."""

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

import osdetect as O

esc = GLib.markup_escape_text


def _btn(label, cb, style=None, icon=None):
    b = Gtk.Button(valign=Gtk.Align.CENTER)
    if icon and not label:
        b.set_icon_name(icon)
    else:
        b.set_label(label)
    if style:
        b.add_css_class(style)
    b.connect("clicked", lambda *_: cb())
    return b


def _switch(title, active, subtitle=None):
    r = Adw.SwitchRow(title=title, active=active)
    if subtitle:
        r.set_subtitle(esc(subtitle))
    return r


def _bar(*buttons):
    row = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=10, margin_bottom=4, margin_start=12, margin_end=12)
    for b in buttons:
        row.append(b)
    return row


def _note(group, title, subtitle, icon="dialog-information-symbolic"):
    r = Adw.ActionRow(title=esc(title), subtitle=esc(subtitle), subtitle_lines=0)
    r.add_prefix(Gtk.Image.new_from_icon_name(icon))
    group.add(r)
    return r


# ---------------------------------------------------------------- Tweaks
def _cursor_group(win, cur):
    import cursor as C
    g = Adw.PreferencesGroup(title="Cursor",
                             description="Omarchy's default cursor: Adwaita, size 24. Installs it if missing "
                                         "(official repos), sets it for this setup and for GTK apps.")
    on = C.in_use(cur)
    r = Adw.ActionRow(title="Omarchy cursor", subtitle="In use" if on else ("Installed, not in use" if C.installed()
                                                                            else "Not installed"))
    r.add_prefix(Gtk.Image.new_from_icon_name("input-mouse-symbolic"))

    def go():
        term = C.apply(cur)
        win.toast(f"Setting the cursor in {term}" if term else "No terminal found")
    r.add_suffix(_btn("Apply again" if on else "Use Omarchy cursor", go, None if on else "suggested-action"))
    g.add(r)
    return g


def build_tweaks(win):
    import tweaks as T
    from core import load_config
    page = Adw.PreferencesPage()
    cfg = load_config()
    det, sure, why = O.detect()
    cur = O.current(cfg)
    g = Adw.PreferencesGroup(title="Tweaks",
                             description="Performance setup for your OS, run in one go: enter your password once "
                                         "and it does the rest in a terminal window, with a log and a summary.")
    page.add(g)
    st = Adw.ActionRow(title=f"Detected: {O.LABELS[det]}", subtitle=esc(why + (" (best guess)" if sure != "sure" else "")))
    st.add_prefix(Gtk.Image.new_from_icon_name("computer-symbolic"))
    g.add(st)

    if cur != O.OMARCHY:
        msg = {O.CACHY_HYPR: "CachyOS already ships this tuning (repos, kernel, schedulers, zram). Nothing to add.",
               O.CACHY_KDE: "CachyOS already ships this tuning (repos, kernel, schedulers, zram). Nothing to add.",
               O.BAZZITE: "Bazzite ships its own gaming tuning and updates as a whole image; "
                          "changing it by hand isn't supported. Nothing to add."}[cur]
        _note(g, f"No tweaks for {O.LABELS[cur]}", msg)
        page.add(_cursor_group(win, cur))
        return page

    if det != O.OMARCHY:  # set by hand: make them confirm
        warn = Adw.PreferencesGroup()
        _note(warn, "This doesn't look like Omarchy",
              f"Hyprsidius detected {O.LABELS[det]}. These tweaks change pacman's repos and system services, "
              "made for Omarchy only.", "dialog-warning-symbolic")
        sure_row = _switch("Run them anyway", False)
        warn.add(sure_row)
        page.add(warn)
    else:
        sure_row = None

    pick = Adw.PreferencesGroup(title="CachyOS performance stack",
                                description="From your cachyos-on-omarchy guide, without the kernel and boot steps. "
                                            "Takes a snapshot first if snapper is set up. Steps already done are skipped.")
    page.add(pick)
    rows = {}
    for key, title, desc in T.TWEAKS:
        r = Adw.ActionRow(title=esc(title), subtitle=esc(desc), subtitle_lines=0)
        c = Gtk.CheckButton(active=key in T.DEFAULT_ON, valign=Gtk.Align.CENTER)
        r.add_prefix(c)
        r.set_activatable_widget(c)
        rows[key] = c
        pick.add(r)
    sched = Adw.ComboRow(title="Scheduler at boot", model=Gtk.StringList.new([l for _k, l in T.SCHED_MODES]))
    pick.add(sched)
    _note(pick, "Steam launch option", "After the tweaks, set each game's launch option to "
          "game-performance %command% (Steam > game > Properties). It holds performance mode while the game runs.")

    def run():
        if sure_row is not None and not sure_row.get_active():
            return win.toast("Turn on “Run them anyway” first")
        sel = {k for k, c in rows.items() if c.get_active()}
        if not sel:
            return win.toast("Nothing ticked")
        term = T.run(sel, T.SCHED_MODES[sched.get_selected()][0])
        win.toast(f"Running in {term}. Enter your password there." if term else "No terminal found. Install kitty or foot.")

    def copy():
        Gdk.Display.get_default().get_clipboard().set("game-performance %command%")
        win.toast("Copied: game-performance %command%")
    g2 = Adw.PreferencesGroup()
    g2.add(_bar(_btn("Copy launch option", copy), _btn("Run selected tweaks", run, "suggested-action")))
    page.add(g2)

    # Folio drive mounting (Omarchy's file manager)
    import folio as F
    st, detail = F.state()
    if st != "missing":
        fg = Adw.PreferencesGroup(title="Folio: mount drives from the sidebar",
                                  description="Folio before 0.8.5 only shows drives that are already mounted. "
                                              "This builds the newest Folio release and installs it over Omarchy's "
                                              "package. A newer Omarchy package replaces it on a normal update.")
        page.add(fg)
        fr = Adw.ActionRow(title={"needed": "Needs the fix", "ok": "Not needed", "built": "Fix in place"}[st],
                           subtitle=esc(detail), subtitle_lines=0)
        fr.add_prefix(Gtk.Image.new_from_icon_name("drive-harddisk-symbolic"))
        fg.add(fr)

        def build_folio(btn):
            import threading
            btn.set_sensitive(False)
            btn.set_label("Checking…")

            def work():
                tag = F.latest_tag()
                GLib.idle_add(lambda: (start(tag, btn), False)[1])
            threading.Thread(target=work, daemon=True).start()

        def start(tag, btn):
            t = F.run(tag)
            btn.set_sensitive(True)
            btn.set_label("Build again")
            win.toast(f"Building Folio {tag} in {t}. Enter your password there." if t else "No terminal found")
        if st in ("needed", "built"):
            b = Gtk.Button(label="Apply the fix" if st == "needed" else "Rebuild", valign=Gtk.Align.CENTER)
            if st == "needed":
                b.add_css_class("suggested-action")
            b.connect("clicked", build_folio)
            fr.add_suffix(b)

    ug = Adw.PreferencesGroup(title="Undo",
                              description="Turns the scheduler, zram, zswap, shader cache, VRR and ananicy changes "
                                          "back. Installed packages stay. Takes a snapshot first.")
    page.add(ug)
    repos = _switch("Also remove the CachyOS repos", False,
                    "Goes back to Arch builds of every package (a big download, like the first run)")
    ug.add(repos)

    def undo():
        d = Adw.AlertDialog(heading="Undo the tweaks?",
                            body="Runs in a terminal and asks for your password once." +
                                 ("\nThe CachyOS repos are removed too and packages go back to Arch builds."
                                  if repos.get_active() else ""))
        d.add_response("cancel", "Cancel")
        d.add_response("undo", "Undo tweaks")
        d.set_response_appearance("undo", Adw.ResponseAppearance.DESTRUCTIVE)

        def done(dlg, res):
            if dlg.choose_finish(res) == "undo":
                t = T.run_undo(repos.get_active())
                win.toast(f"Undoing in {t}" if t else "No terminal found")
        d.choose(win, None, done)
    ug.add(_bar(_btn("Undo tweaks", undo, "destructive-action")))
    return page


# ---------------------------------------------------------------- System (every OS)
def build_system(win):
    import usbreplug as U
    from core import VERSION, load_config, save_config
    page = Adw.PreferencesPage()
    cfg = load_config()
    os_key = O.current(cfg)

    # set up this PC
    import newpc
    ng = Adw.PreferencesGroup(title="Set up this PC",
                              description=f"Everything Hyprsidius installs for {O.LABELS[os_key]}, in the right "
                                          "order, in one terminal with one password prompt. Steps already done are skipped.")
    page.add(ng)
    nchecks = {}
    for key, title, summary in newpc.steps_for(os_key):
        r = Adw.ActionRow(title=esc(title), subtitle=esc(summary))
        c = Gtk.CheckButton(active=True, valign=Gtk.Align.CENTER)
        r.add_prefix(c)
        r.set_activatable_widget(c)
        nchecks[key] = c
        ng.add(r)

    def setup_pc():
        keys = {k for k, c in nchecks.items() if c.get_active()}
        if not keys:
            return win.toast("Nothing ticked")
        if O.overridden(cfg):
            return win.toast(f"Pages are set to {O.LABELS[os_key]} by hand. Switch back to the detected setup first")
        t = newpc.run(os_key, keys)
        win._job = True
        win.toast(f"Setting up in {t}. Enter your password there." if t else "No terminal found")
    ng.add(_bar(_btn("Set up this PC", setup_pc, "suggested-action")))

    # USB replug
    g = Adw.PreferencesGroup(title="Replug USB",
                             description="Disconnects every USB device for a few seconds and connects them again, "
                                         "like pulling the plugs. Fixes a USB audio dongle that comes up quiet after "
                                         "a shutdown. Your keyboard and mouse stop for those seconds. "
                                         "Ports with a USB drive on them are skipped.")
    page.add(g)
    secs = Adw.SpinRow.new_with_range(1, 10, 1)
    secs.set_title("Seconds unplugged")
    secs.set_value(float(cfg.get("usb_replug_seconds", 3)))
    g.add(secs)

    def now():
        c = load_config()
        c["usb_replug_seconds"] = int(secs.get_value())
        save_config(c)
        ok, msg = U.replug(int(secs.get_value()), keys[method.get_selected()], audio.get_active())
        win.toast(msg)
    method = Adw.ComboRow(title="How", model=Gtk.StringList.new([l for _k, l in U.METHODS]))
    keys = [k for k, _l in U.METHODS]
    method.set_selected(keys.index(cfg.get("usb_replug_method", "auto")) if cfg.get("usb_replug_method", "auto") in keys else 0)
    g.add(method)
    audio = _switch("Refresh the audio afterwards", cfg.get("usb_replug_audio", True),
                    "Restarts WirePlumber so the dongle starts fresh, then moves apps (Discord too) back to it. Volume and default devices are kept")
    g.add(audio)

    def save_opts(*_):
        c = load_config()
        c["usb_replug_method"] = keys[method.get_selected()]
        c["usb_replug_audio"] = audio.get_active()
        c["usb_replug_seconds"] = int(secs.get_value())
        save_config(c)
    for w, sig in ((method, "notify::selected"), (audio, "notify::active"), (secs, "notify::value")):
        w.connect(sig, save_opts)
    if not U.uhubctl_installed():
        ur = Adw.ActionRow(title="uhubctl isn't installed",
                           subtitle="Without it Hyprsidius can't cut a port's power, which is the closest thing to "
                                    "pulling the plug. Resetting the controllers is used instead", subtitle_lines=0)
        ur.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        cmd = U.uhubctl_script()

        def get_uhub():
            from core import run_in_terminal
            t = run_in_terminal(f"{cmd}; echo; read -r -p 'Press Enter to close. ' _")
            win.toast(f"Installing in {t}" if t else "No terminal found")
        if cmd:
            ur.add_suffix(_btn("Install", get_uhub))
        g.add(ur)
    run_row = Adw.ActionRow(title="Replug now",
                            subtitle="No password" if U.helper_current() else "Asks for your password")
    run_row.add_suffix(_btn("Replug USB", now, "suggested-action"))
    g.add(run_row)
    auto = _switch("Replug after every login", U.autostart_on(),
                   "Runs once, a few seconds after you log in. Sets up a small helper so it needs no password "
                   "(asks once now).")
    state = {"busy": False}

    def on_auto(*_):
        if state["busy"]:
            return
        ok, msg = U.set_auto(auto.get_active(), int(secs.get_value()))
        c = load_config()
        c["usb_replug_login"] = auto.get_active() and ok
        save_config(c)
        if O.current(c) in O.HYPRLAND:  # plain Hyprland doesn't run autostart entries; the rules file does it
            from core import RULES_FILE, sync_rules
            if RULES_FILE.exists():
                sync_rules(c)
        win.toast(msg)
        if not ok:
            state["busy"] = True
            auto.set_active(False)
            state["busy"] = False
        run_row.set_subtitle("No password" if U.helper_current() else "Asks for your password")
    auto.connect("notify::active", on_auto)
    g.add(auto)

    key_row = Adw.EntryRow(title="Keyboard shortcut (empty for none)", show_apply_button=True)
    key_row.set_text(cfg.get("usb_replug_key", ""))

    def set_key(*_):
        k = " + ".join(p.strip().upper() if len(p.strip()) == 1 else p.strip().upper()
                       for p in key_row.get_text().split("+") if p.strip())
        key_row.set_text(k)
        c = load_config()
        c["usb_replug_key"] = k
        save_config(c)
        if os_key in O.HYPRLAND:
            from core import RULES_FILE, sync_rules
            if RULES_FILE.exists():
                sync_rules(c)
                return win.toast(f"Replug USB on {k}" if k else "Shortcut removed")
            return win.toast("Saved. Turn on Hyprland integration in Settings for it to work")
        U.set_kde_shortcut(k or None)
        win.toast((f"Replug USB on {U.kde_key(k)}" if k else "Shortcut removed") + ". Active after your next login")
    key_row.connect("apply", set_key)
    g.add(key_row)

    # which OS
    det, sure, why = O.detect()
    og = Adw.PreferencesGroup(title="Your setup",
                              description="Hyprsidius shows only the pages that fit your OS and desktop.")
    page.add(og)
    st = Adw.ActionRow(title=f"Detected: {O.LABELS[det]}", subtitle=esc(why + (" (best guess)" if sure != "sure" else "")))
    st.add_prefix(Gtk.Image.new_from_icon_name("computer-symbolic"))
    og.add(st)
    manual = _switch("Choose it myself", bool(cfg.get("os_override")),
                     "Only if detection is wrong. Pages for the wrong setup can change things your system doesn't "
                     "use, or break them.")
    og.add(manual)
    pick = Adw.ComboRow(title="Setup", model=Gtk.StringList.new([O.LABELS[k] for k in O.ORDER]))
    cur = O.current(cfg)
    pick.set_selected(O.ORDER.index(cur))
    pick.set_sensitive(manual.get_active())
    og.add(pick)
    warn = Adw.ActionRow(title="Not what was detected", subtitle="Hyprsidius restarts with the pages for this setup.")
    warn.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
    og.add(warn)

    def chosen():
        return O.ORDER[pick.get_selected()] if manual.get_active() else ""

    def refresh(*_):
        pick.set_sensitive(manual.get_active())
        if not manual.get_active():
            pick.set_selected(O.ORDER.index(det))
        warn.set_visible(bool(chosen()) and chosen() != det)
        apply_btn.set_sensitive((chosen() or "") != (cfg.get("os_override") or ""))

    def apply():
        from core import relaunch
        c = load_config()
        c["os_override"] = chosen()
        save_config(c)
        relaunch()
        win.get_application().quit()
    apply_btn = _btn("Apply and restart", apply, "suggested-action")
    og.add(_bar(apply_btn))
    manual.connect("notify::active", refresh)
    pick.connect("notify::selected", refresh)
    refresh()

    # updates and tray (KDE has no Settings page)
    if O.current(cfg) in O.KDE:
        from core import XDG_CONFIG, start_tray, stop_tray, tray_alive
        ug = Adw.PreferencesGroup(title="Hyprsidius")
        page.add(ug)
        auto_tray = XDG_CONFIG / "autostart" / "hyprsidius-tray.desktop"
        tray = _switch("Tray icon", bool(tray_alive()) or auto_tray.exists(),
                       "In the system tray, and started when you log in")

        def on_tray(*_):
            from pathlib import Path as P
            c = load_config()
            c["tray"] = tray.get_active()
            save_config(c)
            if tray.get_active():
                auto_tray.parent.mkdir(parents=True, exist_ok=True)
                auto_tray.write_text("[Desktop Entry]\nType=Application\nName=Hyprsidius tray\n"
                                     f"Exec={P.home() / '.local/bin/hyprsidius'} --tray\nIcon=dev.ptdev.Hyprsidius\n"
                                     "NoDisplay=true\nX-GNOME-Autostart-enabled=true\n")
                start_tray()
            else:
                auto_tray.unlink(missing_ok=True)
                stop_tray()
        tray.connect("notify::active", on_tray)
        ug.add(tray)
        r = Adw.ActionRow(title=f"Version {VERSION}", subtitle="Your settings are kept when you update")
        r.add_suffix(_btn("Check for updates", lambda: win.check_updates()))
        ug.add(r)
    return page


# ---------------------------------------------------------------- Noir Glass (KDE)
def _color_button(hexs):
    b = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), valign=Gtk.Align.CENTER)
    c = Gdk.RGBA()
    c.parse(hexs)
    b.set_rgba(c)
    return b


def _hex_of(btn):
    c = btn.get_rgba()
    return "#%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255))


def build_noirglass(win):
    import kde as K
    from core import load_config
    page = Adw.PreferencesPage()
    cur = O.current()
    ed = "Bazzite" if cur == O.BAZZITE else "CachyOS KDE"
    inst = K.noirglass_installed()
    ver = K.theme_version(K.theme_dir(cur))
    g = Adw.PreferencesGroup(title=f"Noir Glass {ver} · {ed} edition",
                             description="Monochrome frosted-glass rice for KDE Plasma 6: colours, Kvantum style, "
                                         "frosted titlebars, Better Blur DX, rounded corners with outlines, panels, "
                                         "lock and login screen, kitty, fish, Starship, fastfetch.")
    page.add(g)
    g.add(Adw.ActionRow(title="Installed" if inst else "Not installed",
                        subtitle="Log out and back in after installing or removing it"))
    if cur == O.BAZZITE:
        _note(g, "Bazzite takes two runs",
              "System packages are layered with rpm-ostree. Install, reboot, then press Install again: the second "
              "run switches the blur and corner effects on.")
    panels = _switch("Set up the panels", True, "Top bar and floating dock. Off keeps your panels and widgets")
    lock = _switch("Noir Glass lock screen", True, "Smooth blurred lock screen. Off keeps KDE's own")
    login = _switch("Theme the login screen", True, "Asks for your password in the terminal")
    pkgs = _switch("Install the packages it needs", True,
                   "Kvantum, kitty, the KWin effects, fonts, cursor" + (" (rpm-ostree + Homebrew)" if cur == O.BAZZITE
                                                                       else " (pacman + AUR)"))
    for r in (panels, lock, login, pkgs):
        g.add(r)

    def install():
        t = K.install_noirglass(cur, panels.get_active(), lock.get_active(), login.get_active(), pkgs.get_active())
        win._job = True
        win.toast(f"Installing in {t}" if t else "No terminal found")

    def remove():
        t = K.uninstall_noirglass(cur)
        win.toast(f"Removing in {t}" if t else "No terminal found")
    def load_zip():
        dlg = Gtk.FileDialog(title="Choose a Noir Glass zip")
        f = Gtk.FileFilter(name="Zip files")
        f.add_pattern("*.zip")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(f)
        dlg.set_filters(store)

        def done(d, res):
            try:
                file = d.open_finish(res)
            except GLib.Error:
                return
            ok, msg = K.import_zip(file.get_path(), cur)
            win.toast(msg)
            if ok:
                win.rebuild("noirglass")
        dlg.open(win, None, done)

    def bundled():
        K.drop_import(cur)
        win.toast("Back to the bundled version")
        win.rebuild("noirglass")
    imported = K.USER_THEMES in K.theme_dir(cur).parents
    zr = Adw.ActionRow(title="Theme version", subtitle=esc(
        f"{ver}, loaded from your zip" if imported else f"{ver}, bundled with Hyprsidius. Load a newer zip when you have one"))
    zr.add_suffix(_btn("Load zip…", load_zip))
    if imported:
        zr.add_suffix(_btn("Use bundled", bundled))
    g.add(zr)
    bar = [_btn("Remove", remove)] if inst else []
    g.add(_bar(*bar, _btn("Reinstall" if inst else "Install", install, "suggested-action")))

    # borders
    b = K.borders_current()
    bg = Adw.PreferencesGroup(title="Window borders",
                              description="The outline drawn by the Rounded Corners effect that Noir Glass uses.")
    page.add(bg)
    ac = _color_button(b["active_color"])
    ic = _color_button(b["inactive_color"])

    def spin(title, lo, hi, val, sub=None):
        s = Adw.SpinRow.new_with_range(lo, hi, 1)
        s.set_title(title)
        if sub:
            s.set_subtitle(sub)
        s.set_value(float(val))
        return s

    r = Adw.ActionRow(title="Focused window colour")
    r.add_suffix(ac)
    bg.add(r)
    aw = spin("Focused window thickness", 0, 8, b["active_width"], "Pixels")
    aa = spin("Focused window opacity", 0, 255, b["active_alpha"], "0 hidden, 255 solid")
    r2 = Adw.ActionRow(title="Other windows colour")
    r2.add_suffix(ic)
    iw = spin("Other windows thickness", 0, 8, b["inactive_width"], "Pixels")
    ia = spin("Other windows opacity", 0, 255, b["inactive_alpha"])
    rad = spin("Corner radius", 0, 30, b["radius"], "Pixels")
    for w in (aw, aa, r2, iw, ia, rad):
        bg.add(w)
    follow = _switch("Colours follow the wallpaper", bool(load_config().get("kde_borders", {}).get("follow_wallpaper")),
                     "Takes the outline colours from your desktop wallpaper, and again every time you change it")
    bg.add(follow)

    def values():
        return {"active_color": _hex_of(ac), "active_alpha": int(aa.get_value()), "active_width": int(aw.get_value()),
                "inactive_color": _hex_of(ic), "inactive_alpha": int(ia.get_value()),
                "inactive_width": int(iw.get_value()), "radius": int(rad.get_value()),
                "follow_wallpaper": follow.get_active()}

    def show(v):
        for btn, key in ((ac, "active_color"), (ic, "inactive_color")):
            c = Gdk.RGBA()
            c.parse(v[key])
            btn.set_rgba(c)

    def apply():
        ok, msg = K.apply_borders(values())
        win.toast(msg)

    def from_wp():
        v = K.borders_from_wallpaper(values())
        if not v:
            return win.toast("Couldn't read the wallpaper's colours")
        show(v)
        win.toast("Colours taken from the wallpaper. Press Apply to use them")

    def defaults():
        v = dict(K.BORDER_DEFAULTS)
        show(v)
        for w, k in ((aw, "active_width"), (aa, "active_alpha"), (iw, "inactive_width"), (ia, "inactive_alpha"),
                     (rad, "radius")):
            w.set_value(float(v[k]))

    def on_follow(*_):
        ok, msg = K.set_follow_wallpaper(follow.get_active())
        win.toast(msg)
        if ok and follow.get_active():
            show(K.borders_current())
    follow.connect("notify::active", on_follow)
    bg.add(_bar(_btn("Noir Glass defaults", defaults), _btn("Use wallpaper colours", from_wp),
                _btn("Apply", apply, "suggested-action")))
    return page


# ---------------------------------------------------------------- Apps (KDE)
def build_kde_apps(win):
    import kde as K
    page = Adw.PreferencesPage()
    cur = O.current()
    how = ("Flathub for Discord and Spotify, Homebrew for Starship and fastfetch, rpm-ostree for kitty and Helium "
           "(those two need a reboot)" if cur == O.BAZZITE else "Official repos first, the AUR only for Helium")
    g = Adw.PreferencesGroup(title="Your apps", description=how)
    page.add(g)
    picks = {}
    for a in K.KDE_APPS:
        aid, name, summary, _b, _f = a
        have = K.app_installed(a)
        blocked = aid == "luciole" and cur == O.BAZZITE
        r = Adw.ActionRow(title=name, subtitle=esc(("Installed · " if have else "") + summary))
        c = Gtk.CheckButton(active=not have and not blocked, valign=Gtk.Align.CENTER, sensitive=not blocked)
        r.add_prefix(c)
        r.set_activatable_widget(c)
        picks[aid] = c
        g.add(r)

    def go():
        ids = [k for k, c in picks.items() if c.get_active()]
        if not ids:
            return win.toast("Nothing ticked")
        t = K.install_apps(ids, cur)
        win._job = True
        win.toast(f"Installing in {t}" if t else "No terminal found")
    g.add(_bar(_btn("Install selected", go, "suggested-action")))
    return page


# ---------------------------------------------------------------- VPN (mvpn)
def build_vpn(win):
    import threading
    import vpn as V
    page = Adw.PreferencesPage()
    inst, bund = V.installed_version(), V.bundled_version()
    g = Adw.PreferencesGroup(title="mvpn",
                             description="Your Mullvad VPN app: log in with your Mullvad account, pick a server, "
                                         "split tunnel per app (Discord outside the VPN, for example), kill switch "
                                         "and lockdown. Closing it turns the VPN and its services off; opening it "
                                         "starts them again.")
    page.add(g)
    if inst:
        sub = f"Version {inst} installed" + (f" · {bund} is ready to install" if V.update_available() else " · up to date")
    else:
        sub = f"Not installed · version {bund} is ready"
    status = Adw.ActionRow(title="Installed" if inst else "Not installed", subtitle=esc(sub))
    status.add_prefix(Gtk.Image.new_from_icon_name("network-vpn-symbolic"))
    g.add(status)
    if V.official_mullvad_running():
        _note(g, "The official Mullvad app is running",
              "mvpn and the official app can't both control the network. Remove the official app first.",
              "dialog-warning-symbolic")
    busy = {"on": False}
    spinner = Adw.Spinner(visible=False) if hasattr(Adw, "Spinner") else Gtk.Spinner(visible=False)

    def run_bg(work, label):
        if busy["on"]:
            return
        busy["on"] = True
        spinner.set_visible(True)
        if isinstance(spinner, Gtk.Spinner):
            spinner.start()
        status.set_subtitle(label)

        def done(ok, msg):
            busy["on"] = False
            win.toast(msg)
            win.rebuild("vpn")
        threading.Thread(target=lambda: GLib.idle_add(lambda r=work(): (done(*r), False)[1]), daemon=True).start()

    def do_install():
        run_bg(V.install, "Installing… enter your password when asked")

    def do_open():
        win.toast("Opening mvpn" if V.open_app() else "mvpn isn't installed")

    def do_remove():
        d = Adw.AlertDialog(heading="Remove mvpn?",
                            body="Disconnects the VPN, turns lockdown off, removes this PC from your Mullvad account "
                                 "and deletes mvpn.")
        d.add_response("cancel", "Cancel")
        d.add_response("remove", "Remove")
        d.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        d.choose(win, None, lambda dlg, res: dlg.choose_finish(res) == "remove"
                 and run_bg(V.uninstall, "Removing… enter your password when asked"))

    btns = [spinner]
    if inst:
        btns += [_btn("Remove", do_remove)]
        if V.update_available():
            btns += [_btn(f"Update to {bund}", do_install)]
        else:
            btns += [_btn("Reinstall", do_install)]
        btns += [_btn("Open mvpn", do_open, "suggested-action")]
    else:
        btns += [_btn("Install mvpn", do_install, "suggested-action")]
    g.add(_bar(*btns))

    info = Adw.PreferencesGroup(title="Good to know")
    page.add(info)
    for t, s in (("One password prompt", "Installing, updating and removing each ask once. After that the app "
                                          "starts its services itself, with no password."),
                 ("Lockdown", "If lockdown is on, closing mvpn leaves you with no internet until you open it again. "
                              "That's what lockdown is for."),
                 ("If something goes wrong", f"The install log is {V.LOG}.")):
        info.add(Adw.ActionRow(title=t, subtitle=esc(s), subtitle_lines=0))
    return page
