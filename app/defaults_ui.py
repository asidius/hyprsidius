"""Default apps: which app opens links, folders, images and so on (freedesktop mimeapps.list)."""

import os
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

from core import XDG_CONFIG

esc = GLib.markup_escape_text

CATEGORIES = [
    ("browser", "Web browser", "web-browser", ["x-scheme-handler/http", "x-scheme-handler/https", "text/html"]),
    ("files", "File manager", "system-file-manager", ["inode/directory"]),
    ("terminal", "Terminal", "utilities-terminal", None),
    ("text", "Text editor", "accessories-text-editor", ["text/plain"]),
    ("images", "Images", "image-x-generic",
     ["image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp", "image/svg+xml"]),
    ("video", "Videos", "video-x-generic", ["video/mp4", "video/x-matroska", "video/webm", "video/quicktime"]),
    ("music", "Music", "audio-x-generic", ["audio/mpeg", "audio/flac", "audio/ogg", "audio/x-wav", "audio/mp4"]),
    ("pdf", "PDFs", "x-office-document", ["application/pdf"]),
    ("email", "Email", "mail-send", ["x-scheme-handler/mailto"]),
    ("archives", "Archives", "package-x-generic",
     ["application/zip", "application/x-tar", "application/x-7z-compressed", "application/vnd.rar",
      "application/x-compressed-tar"]),
]
TERMINALS_LIST = XDG_CONFIG / "xdg-terminals.list"


def _visible(app):
    return app.should_show() or isinstance(app, Gio.DesktopAppInfo)


def candidates(mimes):
    seen, out = set(), []
    if mimes is None:  # terminals
        for app in Gio.AppInfo.get_all():
            cats = (app.get_categories() or "") if isinstance(app, Gio.DesktopAppInfo) else ""
            if "TerminalEmulator" in cats.split(";") and app.get_id() not in seen:
                seen.add(app.get_id())
                out.append(app)
        return out
    for m in mimes:
        for app in Gio.AppInfo.get_all_for_type(m):
            if app.get_id() and app.get_id() not in seen and _visible(app):
                seen.add(app.get_id())
                out.append(app)
    return out


def _label(app):
    """Display name, plus the app's id when the name hides it (gThumb 4 calls itself "Thumbnails")."""
    name = app.get_display_name() or app.get_name() or app.get_id()
    stem = (app.get_id() or "").removesuffix(".desktop").split(".")[-1]
    return name if stem.lower() in name.lower().replace(" ", "") else f"{name} ({stem})"


def current_terminal():
    try:
        for line in TERMINALS_LIST.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line.lstrip("+")
    except OSError:
        pass
    return None


def current(mimes):
    """(app id, mixed) for a category: the default of its first type, and whether the others differ."""
    if mimes is None:
        return current_terminal(), ""
    ids = []
    for m in mimes:
        d = Gio.AppInfo.get_default_for_type(m, False)
        ids.append(d.get_id() if d else None)
    first = next((i for i in ids if i), None)
    if len({i for i in ids if i}) > 1:
        return first, "different"
    if first is not None and None in ids:
        return first, "unset"
    return first, ""


def set_default(app, mimes):
    if mimes is None:  # terminal: xdg-terminal-exec reads this list; keep any others below it
        others = []
        try:
            others = [l for l in TERMINALS_LIST.read_text().splitlines()
                      if l.strip() and l.strip().lstrip("+") != app.get_id()]
        except OSError:
            pass
        TERMINALS_LIST.write_text("\n".join([app.get_id()] + others) + "\n")
        return
    for m in mimes:
        try:
            app.set_as_default_for_type(m)
        except GLib.Error:
            pass
    _sync_desktop_lists(app.get_id(), mimes)


def _sync_desktop_lists(app_id, mimes):
    """Desktop-specific lists (hyprland-mimeapps.list and the like) win over mimeapps.list, so a stale
    entry there silently overrides the new default. Update any that exist."""
    import configparser
    desks = [d.strip().lower() for d in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") if d.strip()]
    for d in desks:
        f = XDG_CONFIG / f"{d}-mimeapps.list"
        if not f.exists():
            continue
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        cp.optionxform = str
        try:
            cp.read(f)
        except configparser.Error:
            continue
        if not cp.has_section("Default Applications"):
            cp.add_section("Default Applications")
        for m in mimes:
            cp["Default Applications"][m] = app_id + ";"
        with open(f, "w") as fh:
            cp.write(fh, space_around_delimiters=False)


def build_page(win, page=None):
    page = page or Adw.PreferencesPage()
    g = Adw.PreferencesGroup(
        title="Default apps",
        description="Which app opens links, folders and files. Each list shows the apps installed that can "
                    "open that kind of file. Applies on Save.")
    picks = []
    for key, label, icon, mimes in CATEGORIES:
        apps = candidates(mimes)
        cur, mixed = current(mimes)
        names = [_label(a) for a in apps]
        ids = [a.get_id() for a in apps]
        extra = []
        if apps and not cur:
            extra = ["Not set: choose an app"]
        elif apps and mixed:
            extra = ["Mixed: choose one app for all"]
        elif cur and cur not in ids:
            extra = [f"{cur.removesuffix('.desktop')} (not found)"]
        sub = None
        if not apps:
            sub = "No installed app can open these"
        elif mixed == "different":
            sub = "Different apps open some of these file types; saving sets this one for all of them"
        elif mixed == "unset":
            sub = "Some of these file types have no default yet; saving sets this one for all of them"
        row = Adw.ComboRow(title=label, model=Gtk.StringList.new(extra + names if (extra or names) else ["None"]))
        if sub:
            row.set_subtitle(sub)
        row.add_prefix(Gtk.Image.new_from_icon_name(icon))
        sel = (ids.index(cur) + len(extra)) if (cur in ids and not extra) else 0
        row.set_selected(sel)
        row.set_sensitive(bool(apps))
        picks.append((row, apps, len(extra), sel, mimes, label))
        g.add(row)

    def save():
        changed = []
        for row, apps, off, start, mimes, label in picks:
            i = row.get_selected()
            if not apps or i == start or i < off:
                continue
            app = apps[i - off]
            set_default(app, mimes)
            now, _ = current(mimes)
            changed.append(f"{label}: {_label(app)}" + ("" if now == app.get_id() else " (another setting overrides it)"))
        win.toast("Saved " + "; ".join(changed) if changed else "Nothing changed")
        GLib.idle_add(lambda: (win.rebuild("defaults"), False)[1])
    g.set_header_suffix(Gtk.Button(label="Save", css_classes=["suggested-action"], valign=Gtk.Align.CENTER))
    g.get_header_suffix().connect("clicked", lambda *_: save())
    page.add(g)
    note = Adw.PreferencesGroup(
        description="Stored in ~/.config/mimeapps.list (and ~/.config/xdg-terminals.list for the terminal), "
                    "the same files other desktops use. Hyprland keybinds that start a specific app, like "
                    "Super+W, are changed on the Keybinds page.")
    page.add(note)
    return page
