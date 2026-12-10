"""Which pages each setup gets, and the registry of page classes. Rows and results: see qt/base.py."""

import os

import osdetect
from qt.base import Page, res, sec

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
                 "note": f"{used / total:.0%} in use · apps count their fair share of shared memory · "
                         "✕ asks to quit, red stops it at once"
                         if total else ""},
                {"id": "bg", "type": "switch", "title": "Show background programs",
                 "subtitle": "Your processes without a window, biggest first", "value": self.bg}]
        secs = [sec("", rows)]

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
        secs.append(sec(f"Open apps · {len(apps)}", [prow(a, True) for a in apps] or
                        [{"id": "none", "type": "info", "title": "Nothing open"}]))
        if self.bg:
            bg = background({a["pid"] for a in apps})
            secs.append(sec(f"Background · {len(bg)}", [prow(a, False) for a in bg]))
        return secs

    def search_rows(self):  # no process scan for a keystroke
        return [sec("", [{"id": "bg", "type": "switch", "title": "Show background programs",
                          "subtitle": "Your processes without a window, biggest first"}])]

    def act(self, row_id, value):
        from procinfo import kill
        if row_id == "bg":
            self.bg = bool(value)
            return res()
        if row_id.startswith("p") and row_id[1:].split(":")[0].isdigit():
            pid = int(row_id[1:].split(":")[0])
            _ok, msg = kill(pid, value == "force")
            return res(msg)
        return res(reload=False)

    def left(self):
        super().left()
        self.bg = False


def _registry():
    from qt.p_apps import Apps, ArtCraft, Gaming, KdeApps, Terminal
    from qt.p_desktop import Look, Monitors, Workspaces
    from qt.p_input import Keybinds, Mouse
    from qt.p_system import NoirGlass, OmarchyShell, Power, Settings, System, Tweaks, Vpn
    from qt.p_windows import Scenes, Windows
    return {"windows": Windows, "scenes": Scenes, "wsbehave": Workspaces, "monitors": Monitors, "look": Look,
            "omarchyshell": OmarchyShell, "keybinds": Keybinds, "mouse": Mouse, "apps": Apps, "kdeapps": KdeApps,
            "gaming": Gaming, "terminal": Terminal, "artcraft": ArtCraft, "power": Power, "processes": Programs,
            "vpn": Vpn, "tweaks": Tweaks, "system": System, "settings": Settings, "noirglass": NoirGlass}


REGISTRY = {}


def make(key, ctx):
    if not REGISTRY:
        REGISTRY.update(_registry())
    p = REGISTRY[key](ctx)
    p.key = key
    return p
