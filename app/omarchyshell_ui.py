"""Omarchy bar page (CachyOS Hyprland): install Omarchy's shell, switch between it and Noctalia, remove either."""

import threading

from gi.repository import Adw, GLib, Gtk

import omarchyshell as S

esc = GLib.markup_escape_text


def _btn(label, cb, style=None):
    b = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
    if style:
        b.add_css_class(style)
    b.connect("clicked", lambda *_: cb())
    return b


def _ask(win, heading, body, label, cb, destructive=False):
    d = Adw.AlertDialog(heading=heading, body=body)
    d.add_response("cancel", "Cancel")
    d.add_response("go", label)
    d.set_response_appearance("go", Adw.ResponseAppearance.DESTRUCTIVE if destructive
                              else Adw.ResponseAppearance.SUGGESTED)
    d.choose(win, None, lambda dlg, res: dlg.choose_finish(res) == "go" and cb())


def build_omarchy_shell(win):
    page = Adw.PreferencesPage()
    inst, on = S.installed(), S.active()
    noct = S.noctalia_packages()
    g = Adw.PreferencesGroup(title="Omarchy's bar and launcher",
                             description="Omarchy's shell in place of Noctalia: the bar, app launcher, Omarchy menu, "
                                         "notifications, OSD, lock screen and background. Downloaded from Omarchy's "
                                         "GitHub releases; Quickshell from Omarchy's package repo. Switching back "
                                         "to Noctalia puts everything as it was.")
    page.add(g)
    tag = S.installed_tag()
    st = Adw.ActionRow(title="In use" if on and S.shell_running() else ("Switched on, not running" if on else
                                                                         ("Downloaded, not in use" if inst else "Not installed")),
                       subtitle=esc((f"Omarchy {tag}" if tag else "") + (f" · theme {S.theme_name()}" if S.theme_name() else "")))
    st.add_prefix(Gtk.Image.new_from_icon_name("view-app-grid-symbolic"))
    g.add(st)

    names = S.themes()
    cur = S.theme_name()
    theme = Adw.ComboRow(title="Theme", subtitle="Colours for the bar and menus; your wallpaper stays",
                         model=Gtk.StringList.new(names))
    if cur in names:
        theme.set_selected(names.index(cur))
    g.add(theme)

    def pick():
        return names[theme.get_selected()]

    def on_theme(*_):
        if on and pick() != cur:
            win.toast("Theme set" if S.set_theme(pick()) else "Couldn't set that theme")
    theme.connect("notify::selected", on_theme)

    def do_install():
        win.toast("Checking Omarchy's latest release…")

        def work():
            t = S.latest_tag()
            GLib.idle_add(lambda: (win.toast(f"Installing Omarchy {t}'s shell in a terminal" if S.install(t, pick())
                                             else "No terminal found"), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def do_switch_on():
        _ask(win, "Switch to Omarchy's bar?",
             "Noctalia's start lines in your Hyprland config are commented out (marked, and a copy of each file is "
             "kept) and Noctalia stops. Omarchy's shell keys take over SUPER+SPACE, SUPER+ESCAPE, SUPER+K and others.",
             "Switch", do_install)

    def do_switch_off():
        ok, msg = S.switch_off()
        win.toast(msg)
        win.rebuild("omarchyshell")

    def do_uninstall():
        _ask(win, "Remove Omarchy's shell?", "Switches back to Noctalia (if installed) and deletes the downloaded "
             "Omarchy files. Quickshell and the [omarchy] repo line in pacman.conf stay.", "Remove",
             lambda: (win.toast(S.uninstall()[1]), win.rebuild("omarchyshell")), True)

    btns = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=8)
    if on:
        btns.append(_btn("Back to Noctalia" if noct else "Turn off", do_switch_off))
        btns.append(_btn("Update", do_install))
    else:
        btns.append(_btn("Install and switch" if not inst else "Switch to Omarchy's bar", do_switch_on, "suggested-action"))
    if inst:
        btns.append(_btn("Remove", do_uninstall, "destructive-action"))
    g2 = Adw.PreferencesGroup()
    g2.add(btns)
    page.add(g2)

    keys = Adw.PreferencesGroup(title="Keys", description="Your own keybinds in Hyprsidius still win over these.")
    page.add(keys)
    for key, desc, _cmd in S.BINDS:
        r = Adw.ActionRow(title=esc(desc), subtitle=esc(key))
        keys.add(r)

    ng = Adw.PreferencesGroup(title="Noctalia")
    page.add(ng)
    lines = S.noctalia_start_lines()
    r = Adw.ActionRow(title="Installed" if noct else "Not installed",
                      subtitle=esc(", ".join(noct) + (" · running" if S.noctalia_running() else "")
                                   + (f" · {len(lines)} start line(s) in your Hyprland config" if lines else "")),
                      subtitle_lines=0)
    if noct and on:
        r.add_suffix(_btn("Uninstall Noctalia", lambda: _ask(
            win, "Uninstall Noctalia?", "Removes " + ", ".join(noct) + " with pacman. Its config files in "
            "~/.config/noctalia stay. You can't switch back to it afterwards without reinstalling.",
            "Uninstall", lambda: win.toast("Removing in a terminal" if S.remove_noctalia() else "No terminal found"),
            True)))
    elif noct:
        r.add_suffix(Gtk.Label(label="Switch first", css_classes=["dim-label"]))
    ng.add(r)
    if on:
        n = Adw.ActionRow(title="Lock and screen-off times",
                          subtitle="Omarchy's shell locks the screen now; the Power page's times are Noctalia's and "
                                   "don't apply while this is on.", subtitle_lines=0)
        n.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        ng.add(n)
    return page
