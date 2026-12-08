"""Tray icon, spoken directly over D-Bus (StatusNotifierItem + DBusMenu): no extra libraries needed."""

import os
import signal
import sys

from core import (APP_DIR, CONFIG_FILE, TRAY_PID_FILE, active_profile, load_config, pid_alive, save_config,
                  spawn, start_daemon, stop_daemon, tray_alive, tray_icon)

ITEM_XML = """<node><interface name="org.kde.StatusNotifierItem">
<property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
<property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
<property name="WindowId" type="i" access="read"/><property name="IconName" type="s" access="read"/>
<property name="IconThemePath" type="s" access="read"/><property name="IconPixmap" type="a(iiay)" access="read"/>
<property name="OverlayIconName" type="s" access="read"/><property name="AttentionIconName" type="s" access="read"/>
<property name="ToolTip" type="(sa(iiay)ss)" access="read"/><property name="ItemIsMenu" type="b" access="read"/>
<property name="Menu" type="o" access="read"/>
<method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
<signal name="NewIcon"/><signal name="NewTitle"/><signal name="NewStatus"><arg type="s"/></signal>
<signal name="NewToolTip"/>
</interface></node>"""

MENU_XML = """<node><interface name="com.canonical.dbusmenu">
<property name="Version" type="u" access="read"/><property name="TextDirection" type="s" access="read"/>
<property name="Status" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
<arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
<method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/>
<arg type="a(ia{sv})" direction="out"/></method>
<method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/>
<arg type="u" direction="in"/></method>
<method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/>
<arg type="ai" direction="out"/></method>
<signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
<signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
</interface></node>"""


def watcher_present():
    """True if the bar runs a tray (a StatusNotifierWatcher is on the session bus)."""
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        r = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "NameHasOwner", GLib.Variant("(s)", ("org.kde.StatusNotifierWatcher",)),
                          GLib.VariantType("(b)"), 0, 2000, None)
        return bool(r.unpack()[0])
    except Exception:
        return False


def _pixmaps(icon_file):
    """The icon as ARGB pixmaps, for bars that don't read icon files."""
    out = []
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        for size in (22, 32, 48):
            png = icon_file.parent / "tray" / f"{icon_file.stem}-{size}.png"
            src = png if png.exists() else icon_file
            pb = GdkPixbuf.Pixbuf.new_from_file_at_size(str(src), size, size)
            if not pb.get_has_alpha():
                pb = pb.add_alpha(False, 0, 0, 0)
            w, h, rs = pb.get_width(), pb.get_height(), pb.get_rowstride()
            px = pb.get_pixels()
            argb = bytearray()
            for y in range(h):
                row = px[y * rs:y * rs + w * 4]
                for x in range(0, w * 4, 4):
                    r, g, b, a = row[x], row[x + 1], row[x + 2], row[x + 3]
                    argb += bytes((a, r, g, b))
            out.append((w, h, bytes(argb)))
    except Exception:
        pass
    return out


def run_tray():
    if tray_alive():
        return
    from gi.repository import Gio, GLib

    TRAY_PID_FILE.write_text(str(os.getpid()))
    loop = GLib.MainLoop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *_: (loop.quit(), False)[1])

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    icons_dir = APP_DIR / "icons"
    st = {"rev": 1, "items": {}, "layout": None, "key": None, "icon": None, "pix": [], "menu_icons": {}}

    # ---- menu model
    def set_override(name):
        c = load_config()
        c["profile_override"] = name
        save_config(c)
        spawn("--profile", name or "auto")

    def toggle_service():
        stop_daemon() if pid_alive() else start_daemon()
        GLib.timeout_add(800, lambda: (rebuild(True), False)[1])

    def hide():
        c = load_config()
        c["tray"] = False
        save_config(c)
        loop.quit()

    def build_menu():
        cfg = load_config()
        items = {}
        nid = [0]

        def icon(name):
            if name not in st["menu_icons"]:
                f = icons_dir / ("tray/hyprsidius-32.png" if name == "app" else f"menu/{name}.png")
                try:
                    st["menu_icons"][name] = f.read_bytes()
                except OSError:
                    st["menu_icons"][name] = None
            return st["menu_icons"][name]

        def it(label=None, cb=None, check=None, children=None, sep=False, ico=None):
            nid[0] += 1
            props = {}
            if sep:
                props["type"] = GLib.Variant("s", "separator")
            else:
                props["label"] = GLib.Variant("s", label)
                props["enabled"] = GLib.Variant("b", True)
                data = icon(ico) if ico else None
                if data:
                    props["icon-data"] = GLib.Variant("ay", data)
            if check is not None:
                props["toggle-type"] = GLib.Variant("s", "checkmark")
                props["toggle-state"] = GLib.Variant("i", 1 if check else 0)
            if children is not None:
                props["children-display"] = GLib.Variant("s", "submenu")
            items[nid[0]] = {"props": props, "cb": cb, "children": children or []}
            return nid[0]

        scenes = [it(f"Restore “{n}”", lambda n=n: spawn("--scene-restore", n), ico="play") for n in sorted(cfg["scenes"])]
        if scenes:
            scenes.append(it(sep=True))
        scenes.append(it("Save current workspace", lambda: spawn("--scene-save-current"), ico="save"))
        profs = [it("Automatic", lambda: set_override(""), check=not cfg["profile_override"])]
        profs += [it(n, lambda n=n: set_override(n), check=cfg["profile_override"] == n) for n in sorted(cfg["profiles"])]
        from core import run_tray_command
        cmds = [it(c["name"] or c["command"], lambda c=c: run_tray_command(c),
                   ico="terminal" if c.get("terminal", True) else "run")
                for c in cfg.get("tray_commands", []) if c.get("command")]
        if cmds:
            cmds.append(it(sep=True))
        top = [it("Open Hyprsidius", lambda: spawn(), ico="app"), it(sep=True), *cmds,
               it("Save focused window layout", lambda: spawn("--save-active"), ico="save"),
               it("Restore focused window layout", lambda: spawn("--apply-active"), ico="restore"),
               it("Scenes", children=scenes, ico="scenes"),
               it(f"Profile: {active_profile(cfg) or 'none'}", children=profs, ico="display"),
               it(sep=True),
               it("Background service", toggle_service, check=bool(pid_alive())),
               it("Hide tray icon", hide, ico="hide")]
        items[0] = {"props": {"children-display": GLib.Variant("s", "submenu")}, "cb": None, "children": top}
        st["items"] = items

    def layout_of(i, depth=-1):
        node = st["items"][i]
        kids = [] if depth == 0 else [GLib.Variant("(ia{sv}av)", layout_of(c, depth - 1)) for c in node["children"]]
        return (i, node["props"], kids)

    # ---- D-Bus handlers
    def item_get(_c, _s, _p, _i, prop):
        ttip = GLib.Variant("(sa(iiay)ss)", ("hyprsidius", [], "Hyprsidius", "Window layouts, scenes and more"))
        vals = {
            "Category": GLib.Variant("s", "ApplicationStatus"), "Id": GLib.Variant("s", f"hyprsidius-tray-{st['icon']}"),
            "Title": GLib.Variant("s", "Hyprsidius"), "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("i", 0), "IconName": GLib.Variant("s", st["icon"]),
            "IconThemePath": GLib.Variant("s", str(icons_dir)),
            "IconPixmap": GLib.Variant("a(iiay)", st["pix"]),
            "OverlayIconName": GLib.Variant("s", ""), "AttentionIconName": GLib.Variant("s", ""),
            "ToolTip": ttip, "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/MenuBar"),
        }
        return vals.get(prop)

    def item_call(_c, _s, _p, _i, method, params, inv):
        if method in ("Activate", "SecondaryActivate"):
            spawn()
        inv.return_value(None)

    def menu_get(_c, _s, _p, _i, prop):
        return {"Version": GLib.Variant("u", 3), "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "normal"), "IconThemePath": GLib.Variant("as", [])}.get(prop)

    def menu_call(_c, _s, _p, _i, method, params, inv):
        a = params.unpack()
        if method == "GetLayout":
            parent, depth = a[0], a[1]
            if parent not in st["items"]:
                parent = 0
            inv.return_value(GLib.Variant("(u(ia{sv}av))", (st["rev"], layout_of(parent, depth))))
        elif method == "GetGroupProperties":
            ids = a[0] or list(st["items"])
            inv.return_value(GLib.Variant("(a(ia{sv}))", ([(i, st["items"][i]["props"]) for i in ids
                                                          if i in st["items"]],)))
        elif method == "GetProperty":
            v = st["items"].get(a[0], {}).get("props", {}).get(a[1])
            inv.return_value(GLib.Variant("(v)", (v or GLib.Variant("s", ""),)))
        elif method == "Event":
            if a[1] == "clicked":
                cb = st["items"].get(a[0], {}).get("cb")
                if cb:
                    GLib.idle_add(lambda: (cb(), False)[1])
            inv.return_value(None)
        elif method == "EventGroup":
            for i, ev, _d, _t in a[0]:
                cb = st["items"].get(i, {}).get("cb")
                if ev == "clicked" and cb:
                    GLib.idle_add(lambda cb=cb: (cb(), False)[1])
            inv.return_value(GLib.Variant("(ai)", ([],)))
        elif method == "AboutToShow":
            inv.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            inv.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            inv.return_value(None)

    item_node = Gio.DBusNodeInfo.new_for_xml(ITEM_XML)
    menu_node = Gio.DBusNodeInfo.new_for_xml(MENU_XML)
    bus.register_object("/StatusNotifierItem", item_node.interfaces[0], item_call, item_get, None)
    bus.register_object("/MenuBar", menu_node.interfaces[0], menu_call, menu_get, None)
    name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
    own = {"id": None, "n": 1}

    def register(*_):
        try:
            bus.call_sync("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher",
                          "RegisterStatusNotifierItem", GLib.Variant("(s)", (name,)), None, 0, 3000, None)
        except Exception:
            pass  # no tray in the bar yet; registered again when one appears

    def rebuild(force=False):
        cfg = load_config()
        key = (CONFIG_FILE.stat().st_mtime if CONFIG_FILE.exists() else 0, bool(pid_alive()))
        if key == st["key"] and not force:
            return True
        st["key"] = key
        icon = tray_icon(cfg.get("tray_style"))
        if icon != st["icon"]:
            first = st["icon"] is None
            st["icon"] = icon
            st["pix"] = _pixmaps(icons_dir / f"{icon}.svg")
            bus.emit_signal(None, "/StatusNotifierItem", "org.kde.StatusNotifierItem", "NewIcon", None)
            if not first and own["id"] is not None:
                # some bars (Omarchy's Quickshell) keep the first icon and ignore NewIcon: show up as a new
                # tray item under a new name, so the bar reads the icon fresh
                GLib.timeout_add(300, lambda: (reown(), False)[1])
        build_menu()
        st["rev"] += 1
        bus.emit_signal(None, "/MenuBar", "com.canonical.dbusmenu", "LayoutUpdated",
                        GLib.Variant("(ui)", (st["rev"], 0)))
        return True

    def reown():
        nonlocal name
        old = own["id"]
        own["n"] += 1
        name = f"org.kde.StatusNotifierItem-{os.getpid()}-{own['n']}"
        own["id"] = Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)
        if old is not None:
            Gio.bus_unown_name(old)
        GLib.timeout_add(200, lambda: (register(), False)[1])

    rebuild(True)
    own["id"] = Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)
    Gio.bus_watch_name_on_connection(bus, "org.kde.StatusNotifierWatcher", Gio.BusNameWatcherFlags.NONE,
                                     lambda *a: register(), None)
    GLib.timeout_add_seconds(2, rebuild)
    try:
        loop.run()
    finally:
        try:
            if TRAY_PID_FILE.read_text() == str(os.getpid()):
                TRAY_PID_FILE.unlink()
        except OSError:
            pass
