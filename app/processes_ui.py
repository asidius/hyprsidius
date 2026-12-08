"""Programs page (Hyprland setups): what's running, with Close and Force quit. Only loads while the page is
open, and lets go of the list when you leave it."""

import os
import signal
from pathlib import Path

from gi.repository import Adw, GLib, Gtk

esc = GLib.markup_escape_text
PAGE = os.sysconf("SC_PAGE_SIZE")
# never offered: killing these takes the desktop (or Hyprsidius) down with them
PROTECTED = {"Hyprland", "hyprland", "Xwayland", "systemd", "dbus-daemon", "dbus-broker", "dbus-broker-lau",
             "pipewire", "pipewire-pulse", "wireplumber", "quickshell", "qs", "uwsm", "hyprpolkitagent",
             "xdg-desktop-portal", "xdg-desktop-portal-hyprland", "xdg-desktop-portal-gtk", "gnome-keyring-daemon",
             "polkit-gnome-authentication-agent-1", "sddm", "login", "sh", "bash", "fish", "zsh", "(sd-pam)",
             "at-spi-bus-launcher", "at-spi2-registryd", "gvfsd", "kwalletd6", "elephant", "walker", "hypridle",
             "swayosd-server", "mako", "waybar", "noctalia", "noctalia-shell"}


def _rss(pid):
    try:
        return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * PAGE
    except (OSError, ValueError, IndexError):
        return 0


def _comm(pid):
    try:
        return Path(f"/proc/{pid}/comm").read_text().strip()
    except OSError:
        return ""


def _cmdline(pid):
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        return ""


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def open_apps():
    """[{pid, name, titles, workspace, rss}] from Hyprland's window list, one entry per process."""
    from core import get_clients
    apps = {}
    for c in get_clients() or []:
        pid = c.get("pid") or 0
        if pid <= 0:
            continue
        a = apps.setdefault(pid, {"pid": pid, "name": c.get("class") or _comm(pid) or "?", "titles": [],
                                  "workspace": (c.get("workspace") or {}).get("name", ""), "rss": _rss(pid)})
        if c.get("title"):
            a["titles"].append(c["title"])
    return sorted(apps.values(), key=lambda a: -a["rss"])


def background(skip):
    """Your other processes (not kernel, not system services), biggest first."""
    me, own = os.getuid(), os.getpid()
    out = []
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        pid = int(d.name)
        if pid in skip or pid == own or pid == os.getppid():
            continue
        try:
            if d.stat().st_uid != me:
                continue
        except OSError:
            continue
        name = _comm(pid)
        cmd = _cmdline(pid)
        if not name or not cmd or name in PROTECTED or "hyprsidius" in cmd:
            continue
        out.append({"pid": pid, "name": name, "cmd": cmd, "rss": _rss(pid)})
    return sorted(out, key=lambda a: -a["rss"])[:60]


def kill(pid, force):
    """Returns (ok, message). Only your own processes, never the protected ones."""
    name = _comm(pid)
    if not name:
        return False, "It already quit"
    if name in PROTECTED:
        return False, f"{name} keeps your desktop running; not stopped"
    try:
        if Path(f"/proc/{pid}").stat().st_uid != os.getuid():
            return False, "That isn't your program"
        os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
    except ProcessLookupError:
        return False, "It already quit"
    except PermissionError:
        return False, "Not allowed to stop it"
    return True, f"{'Force quit' if force else 'Asked to close'}: {name}"


def build(win, active):
    """active: the page is on screen. Off screen it's an empty placeholder, so nothing is read or kept."""
    page = Adw.PreferencesPage()
    if not active:
        return page
    state = {"bg": bool(getattr(win, "_proc_bg", False)), "q": getattr(win, "_proc_q", "")}

    top = Adw.PreferencesGroup(title="Running programs",
                               description="Close asks a program to quit. Force quit stops it at once "
                                           "(unsaved work is lost). Parts of the desktop itself aren't listed.")
    page.add(top)
    search = Gtk.SearchEntry(placeholder_text="Filter by name", text=state["q"], hexpand=True)
    refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Refresh")
    bar = Gtk.Box(spacing=8, margin_bottom=8)
    bar.append(search)
    bar.append(refresh)
    top.add(bar)
    bgsw = Adw.SwitchRow(title="Show background programs", active=state["bg"],
                         subtitle="Your processes without a window, biggest first")
    top.add(bgsw)

    def reload(*_):
        win._proc_bg = bgsw.get_active()
        win._proc_q = search.get_text()
        win.rebuild("processes")
    refresh.connect("clicked", reload)
    bgsw.connect("notify::active", reload)
    search.connect("activate", reload)
    search.connect("stop-search", lambda *_: (search.set_text(""), reload()))

    def confirm_kill(pid, name, force):
        if not force:
            ok, msg = kill(pid, False)
            win.toast(msg)
            GLib.timeout_add(800, lambda: (win.rebuild("processes"), False)[1])
            return
        d = Adw.AlertDialog(heading=f"Force quit {name}?", body="It stops at once. Anything unsaved in it is lost.")
        d.add_response("cancel", "Cancel")
        d.add_response("kill", "Force quit")
        d.set_response_appearance("kill", Adw.ResponseAppearance.DESTRUCTIVE)

        def done(dlg, res):
            if dlg.choose_finish(res) == "kill":
                ok, msg = kill(pid, True)
                win.toast(msg)
                GLib.timeout_add(500, lambda: (win.rebuild("processes"), False)[1])
        d.choose(win, None, done)

    def row(a, sub):
        r = Adw.ActionRow(title=esc(a["name"]), subtitle=esc(sub), subtitle_lines=2)
        size = Gtk.Label(label=human(a["rss"]), valign=Gtk.Align.CENTER)
        size.add_css_class("dim-label")
        r.add_suffix(size)
        for label, force, style in (("Close", False, None), ("Force quit", True, "destructive-action")):
            b = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            if style:
                b.add_css_class(style)
            b.connect("clicked", lambda *_, p=a["pid"], n=a["name"], f=force: confirm_kill(p, n, f))
            r.add_suffix(b)
        return r

    q = state["q"].lower()
    match = lambda a: not q or q in a["name"].lower() or any(q in t.lower() for t in a.get("titles", [])) \
        or q in a.get("cmd", "").lower()
    apps = [a for a in open_apps() if match(a)]
    g = Adw.PreferencesGroup(title=f"Open apps ({len(apps)})")
    page.add(g)
    if not apps:
        g.add(Adw.ActionRow(title="Nothing open" if not q else "No match"))
    for a in apps:
        title = a["titles"][0] if a["titles"] else ""
        extra = f" (+{len(a['titles']) - 1} more)" if len(a["titles"]) > 1 else ""
        g.add(row(a, f"{title}{extra}\nWorkspace {a['workspace']} · PID {a['pid']}"))
    if state["bg"]:
        bg = [a for a in background({a["pid"] for a in apps}) if match(a)]
        g2 = Adw.PreferencesGroup(title=f"Background ({len(bg)})")
        page.add(g2)
        for a in bg:
            g2.add(row(a, f"{a['cmd'][:120]}\nPID {a['pid']}"))
    return page
