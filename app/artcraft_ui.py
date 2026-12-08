"""ArtCraft page: install the launcher and apps from getartcraft.com/linux."""

from gi.repository import Adw, Gio, GLib, Gtk

import artcraft as A

esc = GLib.markup_escape_text


def build_artcraft(win):
    page = Adw.PreferencesPage()
    have = A.installed_ids()
    g = Adw.PreferencesGroup(title="ArtCraft",
                             description="Open-source creative apps (image, vector, video, PDF and more). The "
                                         "launcher installs and updates the rest. Installed from ArtCraft's own "
                                         "Flatpak repository, for your user only.")
    page.add(g)
    for fid, name, why in A.APPS:
        r = Adw.ActionRow(title=esc(name), subtitle=esc(why + (" · installed" if fid in have else "")))
        b = Gtk.Button(label="Reinstall" if fid in have else "Install", valign=Gtk.Align.CENTER)
        if fid not in have:
            b.add_css_class("suggested-action")
        b.connect("clicked", lambda _b, f=fid: win.toast("Installing in a terminal" if A.install([f])
                                                         else "No terminal found"))
        r.add_suffix(b)
        g.add(r)
    g2 = Adw.PreferencesGroup()
    page.add(g2)
    if have & {a[0] for a in A.APPS}:
        r = Adw.ActionRow(title="Update ArtCraft apps")
        b = Gtk.Button(label="Update", valign=Gtk.Align.CENTER)
        b.connect("clicked", lambda *_: A.update())
        r.add_suffix(b)
        g2.add(r)
    r = Adw.ActionRow(title="ArtCraft on Linux", subtitle=A.URL)
    b = Gtk.Button(label="Open", valign=Gtk.Align.CENTER)
    b.connect("clicked", lambda *_: Gio.AppInfo.launch_default_for_uri(A.URL, None))
    r.add_suffix(b)
    g2.add(r)
    return page
