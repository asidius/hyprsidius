"""Pages that depend on the setup: Tweaks, System (all), Noir Glass and Apps (KDE)."""

from gi.repository import Adw, Gdk, GLib, Gtk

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
    return page


# ---------------------------------------------------------------- System (every OS)
def build_system(win):
    import usbreplug as U
    from core import VERSION, load_config, save_config
    page = Adw.PreferencesPage()
    cfg = load_config()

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
        ok, msg = U.replug(int(secs.get_value()))
        win.toast(msg)
    run_row = Adw.ActionRow(title="Replug now",
                            subtitle="No password" if U.helper_installed() else "Asks for your password")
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
        run_row.set_subtitle("No password" if U.helper_installed() else "Asks for your password")
    auto.connect("notify::active", on_auto)
    g.add(auto)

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

    # updates (KDE has no Settings page)
    if O.current(cfg) in O.KDE:
        ug = Adw.PreferencesGroup(title="Hyprsidius")
        page.add(ug)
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
    g = Adw.PreferencesGroup(title=f"Noir Glass 1.6.6 · {ed} edition",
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
