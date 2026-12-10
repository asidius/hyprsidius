"""Pages for the Qt front end, described as data. A page gives sections of rows; QML draws each row by its type.

Row types: info (value), switch (value), spin (value, min, max, step, unit), choice (options, index),
button (label, style), buttons (items: [{id, label, style}]), stat (value, unit, ratio, note), process (app row).
Actions come back through act(row_id, value) and return (toast or None, reload the page?)."""

import os

import osdetect

PAGES_HYPR = ["windows", "scenes", "wsbehave", "monitors", "look", "omarchyshell", "keybinds", "mouse", "apps",
              "gaming", "terminal", "artcraft", "power", "processes", "vpn", "tweaks", "system", "settings"]
PAGES_KDE = ["noirglass", "kdeapps", "gaming", "terminal", "artcraft", "vpn", "tweaks", "system"]
TITLES = {"windows": "Windows", "scenes": "Scenes", "wsbehave": "Workspaces", "monitors": "Monitors",
          "look": "Look", "omarchyshell": "Omarchy bar", "keybinds": "Keybinds", "mouse": "Mouse and focus",
          "apps": "Apps", "kdeapps": "Apps", "gaming": "Gaming", "terminal": "Terminal", "artcraft": "ArtCraft",
          "power": "Power", "processes": "Programs", "vpn": "VPN", "tweaks": "Tweaks", "system": "System",
          "settings": "Settings", "noirglass": "Noir Glass"}


def page_keys(os_key):
    if os_key in osdetect.HYPRLAND:
        keys = [k for k in PAGES_HYPR if k != "omarchyshell" or os_key == osdetect.CACHY_HYPR]
    else:
        keys = [k for k in PAGES_KDE if k != "vpn" or os_key == osdetect.CACHY_KDE]
    return keys


class Page:
    key = ""

    def __init__(self, ctx):
        self.ctx = ctx  # the bridge: toast(), os, cfg

    def sections(self):
        return []

    def act(self, row_id, value):
        return None, False

    def search_rows(self):
        """What the settings search looks through; pages that read live data return only their settings."""
        return self.sections()

    live = 0  # seconds between automatic refreshes while shown (0: never)


class NotMovedYet(Page):
    """Pages still drawn by the classic window."""

    def sections(self):
        return [{"title": "", "rows": [
            {"id": "classic", "type": "notice", "title": "This page is still in the classic window",
             "subtitle": "Pages move over to the new look one by one. Until then this one opens in the classic "
                         "Hyprsidius window, with everything it had.",
             "label": "Open in the classic window"}]}]

    def act(self, row_id, value):
        if row_id == "classic":
            import subprocess
            import sys
            main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
            subprocess.Popen([sys.executable, main, "--gtk", "--page", self.key], start_new_session=True)
            return "Opening the classic window", False
        return None, False


class Programs(Page):
    key = "processes"
    live = 3

    def __init__(self, ctx):
        super().__init__(ctx)
        self.bg = False

    def sections(self):
        from procinfo import background, human, mem_total, open_apps
        total, used = mem_total()
        apps = open_apps()
        rows = [{"id": "mem", "type": "stat", "title": "Memory in use",
                 "value": f"{used / 1024 ** 3:.1f}", "unit": f"/ {total / 1024 ** 3:.0f} GB" if total else "",
                 "ratio": used / total if total else 0,
                 "note": f"{used / total:.0%} in use · ✕ asks a program to quit, the red button stops it at once"
                         if total else ""},
                {"id": "bg", "type": "switch", "title": "Show background programs",
                 "subtitle": "Your processes without a window, biggest first", "value": self.bg}]
        secs = [{"title": "", "rows": rows}]

        def prow(a, is_app):
            sub = (a["titles"][0] + (f"  +{len(a['titles']) - 1}" if len(a["titles"]) > 1 else "")) \
                if is_app else a["cmd"]
            icon = ""
            if is_app:
                from procinfo import app_info
                icon = app_info(a["cls"])[1] or ""
            return {"id": f"p{a['pid']}", "type": "process", "title": a["name"], "subtitle": sub[:300],
                    "icon": icon or ("application-x-executable" if is_app else "system-run"),
                    "pills": ([f"Workspace {a['workspace']}"] if is_app and a.get("workspace") else []),
                    "pid": a["pid"], "mem": human(a["rss"]), "ratio": min(1.0, a["rss"] / max(total, 1) * 4),
                    "self": a["pid"] == os.getpid(),
                    "search": " ".join([a["name"], a.get("cls", ""), *a.get("titles", []), a.get("cmd", "")])}
        secs.append({"title": f"Open apps · {len(apps)}", "rows": [prow(a, True) for a in apps] or
                     [{"id": "none", "type": "info", "title": "Nothing open"}]})
        if self.bg:
            bg = background({a["pid"] for a in apps})
            secs.append({"title": f"Background · {len(bg)}", "rows": [prow(a, False) for a in bg]})
        return secs

    def search_rows(self):  # no process scan for a keystroke
        return [{"title": "", "rows": [{"id": "bg", "type": "switch", "title": "Show background programs",
                                        "subtitle": "Your processes without a window, biggest first"}]}]

    def act(self, row_id, value):
        from procinfo import kill
        if row_id == "bg":
            self.bg = bool(value)
            return None, True
        if row_id.startswith("p") and row_id[1:].split(":")[0].isdigit():
            pid = int(row_id[1:].split(":")[0])
            ok, msg = kill(pid, value == "force")
            return msg, True
        return None, False


REGISTRY = {"processes": Programs}


def make(key, ctx):
    cls = REGISTRY.get(key)
    p = cls(ctx) if cls else NotMovedYet(ctx)
    p.key = key
    return p
