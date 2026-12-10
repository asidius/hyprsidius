"""What's running: open apps (from Hyprland), background processes, memory, and stopping them. No UI here:
used by both the GTK and the Qt Programs page."""

import os
import signal
from pathlib import Path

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


def _pss(pid):
    """A process's fair share of memory: its own, plus its share of libraries and graphics buffers it uses
    together with other programs (a library ten programs load counts a tenth here). Falls back to RSS."""
    try:
        for ln in open(f"/proc/{pid}/smaps_rollup"):
            if ln.startswith("Pss:"):
                return int(ln.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return _rss(pid)


def mem_parts(pid="self"):
    """Where one process's memory goes, in bytes: {own, libraries, graphics, total} (resident)."""
    parts = {"own": 0, "libraries": 0, "graphics": 0}
    kind = "own"
    try:
        for ln in open(f"/proc/{pid}/smaps"):
            f = ln.split()
            if not f:
                continue
            if "-" in f[0] and len(f) >= 5 and not f[0].endswith(":"):   # a mapping's header line
                path = f[5] if len(f) > 5 else ""
                kind = ("graphics" if path.startswith("/dev/dri") or "drm" in path or "i915" in path
                        or "amdgpu" in path else "libraries" if path.startswith("/") and ".so" in path
                        else "own")
            elif f[0] == "Rss:":
                parts[kind] += int(f[1]) * 1024
    except OSError:
        pass
    parts["total"] = sum(parts.values())
    return parts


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


_SID = {}


def _tree():
    """{ppid: [child pids]} for all processes, read once per refresh (and each one's session, in _SID)."""
    kids = {}
    _SID.clear()
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            st = (d / "stat").read_text()
            f = st[st.rindex(")") + 2:].split()
            ppid, sid = int(f[1]), int(f[3])
        except (OSError, ValueError, IndexError):
            continue
        kids.setdefault(ppid, []).append(int(d.name))
        _SID[int(d.name)] = sid
    return kids


def _tree_rss(pid, kids):
    """Memory of a program with all its helper processes (browsers and Electron apps run many). Programs it
    started in a session of their own (a terminal it opened, Hyprsidius's service and tray) are their own
    programs, not helpers, so they aren't counted."""
    total, todo, seen = 0, [pid], set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        if p != pid and _SID.get(p) == p and _SID.get(pid) != p:
            continue  # started its own session: a separate program
        total += _pss(p)
        todo += kids.get(p, [])
    return total


def mem_total():
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            k, v = ln.split(":", 1)
            if k == "MemTotal":
                total = int(v.split()[0]) * 1024
            elif k == "MemAvailable":
                avail = int(v.split()[0]) * 1024
        return total, total - avail
    except (OSError, ValueError, UnboundLocalError):
        return 0, 0


_APPINFO = {}
_DESKTOP = {}


def _desktop_files():
    """{file stem lower: (Name, Icon, StartupWMClass lower)} from the launcher entries on this PC."""
    if _DESKTOP:
        return _DESKTOP
    dirs = [Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "applications"]
    dirs += [Path(d) / "applications" for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")]
    dirs += [Path("/var/lib/flatpak/exports/share/applications"),
             Path.home() / ".local/share/flatpak/exports/share/applications"]
    for d in reversed(dirs):  # earlier directories win
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            name = icon = wm = None
            try:
                in_entry = False
                for ln in f.read_text(errors="replace").splitlines():
                    if ln.startswith("["):
                        in_entry = ln.strip() == "[Desktop Entry]"
                        continue
                    if not in_entry or "=" not in ln:
                        continue
                    k, v = ln.split("=", 1)
                    if k == "Name" and name is None:
                        name = v.strip()
                    elif k == "Icon" and icon is None:
                        icon = v.strip()
                    elif k == "StartupWMClass":
                        wm = v.strip().lower()
            except OSError:
                continue
            if name:
                _DESKTOP[f.stem.lower()] = (name, icon, wm)
    return _DESKTOP


def app_info(cls):
    """(friendly name, icon name or path) for a window class, from the app's launcher entry."""
    if cls in _APPINFO:
        return _APPINFO[cls]
    files = _desktop_files()
    low = cls.lower()
    hit = files.get(low) or files.get(low.split(".")[-1]) \
        or next((v for v in files.values() if v[2] == low), None) \
        or next((v for k, v in files.items() if k.endswith("." + low) or k.split(".")[-1] == low), None)
    _APPINFO[cls] = (hit[0], hit[1]) if hit else (cls, None)
    return _APPINFO[cls]


def open_apps():
    """[{pid, name, cls, titles, workspace, rss}] from Hyprland's window list, one entry per process."""
    from core import get_clients
    kids = _tree()
    apps = {}
    for c in get_clients() or []:
        pid = c.get("pid") or 0
        if pid <= 0:
            continue
        cls = c.get("class") or _comm(pid) or "?"
        a = apps.setdefault(pid, {"pid": pid, "cls": cls, "name": app_info(cls)[0], "titles": [],
                                  "workspace": (c.get("workspace") or {}).get("name", ""),
                                  "rss": _tree_rss(pid, kids)})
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




_LAUNCHERS = []


def launchers():
    """Apps shown in launchers: [{name, exec, icon, wm, stem}] sorted by name. Read once per run."""
    if _LAUNCHERS:
        return _LAUNCHERS
    import re
    dirs = [Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "applications"]
    dirs += [Path(d) / "applications" for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")]
    dirs += [Path("/var/lib/flatpak/exports/share/applications"),
             Path.home() / ".local/share/flatpak/exports/share/applications"]
    seen = {}
    for d in dirs:  # earlier directories win
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            if f.name in seen:
                continue
            e, in_entry = {}, False
            try:
                for ln in f.read_text(errors="replace").splitlines():
                    if ln.startswith("["):
                        in_entry = ln.strip() == "[Desktop Entry]"
                        continue
                    if in_entry and "=" in ln:
                        k, v = ln.split("=", 1)
                        e.setdefault(k.strip(), v.strip())
            except OSError:
                continue
            seen[f.name] = None
            if (e.get("Type", "Application") != "Application" or e.get("NoDisplay", "").lower() == "true"
                    or e.get("Hidden", "").lower() == "true" or not e.get("Exec") or not e.get("Name")):
                continue
            seen[f.name] = {"name": e["Name"], "exec": re.sub(r"\s+%[fFuUdDnNickvm]", "", e["Exec"]).strip(),
                            "icon": e.get("Icon", ""), "wm": e.get("StartupWMClass", ""),
                            "stem": f.name.removesuffix(".desktop"), "mime": e.get("MimeType", "")}
    _LAUNCHERS.extend(sorted((v for v in seen.values() if v), key=lambda a: a["name"].lower()))
    return _LAUNCHERS
